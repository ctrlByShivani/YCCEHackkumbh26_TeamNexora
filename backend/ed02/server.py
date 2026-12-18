"""ED-02 voice engine server: serves the web client and one full-duplex WebSocket per learner.

Run from backend/:   .venv\\Scripts\\python.exe -m ed02            (http://127.0.0.1:8765)
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import aiohttp
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import LANGUAGES, PKG_DIR, SETTINGS
from .session import Session
from .vad import SileroModel

log = logging.getLogger('ed02.server')
WEB = PKG_DIR / 'web'
state: dict = {}


def run_logger(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)

    def write(rec: dict):
        rec = {'ts': time.time(), **rec}
        with path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + '\n')
    return write


def providers_summary() -> dict:
    chain = SETTINGS.llm_endpoints()
    return {
        'stt': {'chain': SETTINGS.stt_chain(), 'primary': SETTINGS.stt_choice(),
                'fallback': f'faster-whisper {SETTINGS.whisper_model} (local, free)', 'local_ready': state.get('whisper_ready', False),
                'device': state.get('whisper_device')},
        'llm': {'chain': [f'{e.name} {e.models[0]}' for e in chain]},
        'tts': {'primary': SETTINGS.tts_choice(), 'fallback': 'edge neural (free) -> browser speech (offline)'},
    }


def _preload_whisper():
    try:
        from .local_stt import device, load_model
        load_model(SETTINGS)
        state['whisper_ready'] = True
        state['whisper_device'] = device()
    except Exception as e:  # noqa: BLE001
        log.warning('local STT preload failed: %r', e)
        state['whisper_error'] = repr(e)[:200]


@asynccontextmanager
async def lifespan(app: FastAPI):
    SileroModel()(__import__('numpy').zeros(512, 'float32'))   # load + JIT the VAD graph once
    connector = aiohttp.TCPConnector(limit=64, keepalive_timeout=60, ttl_dns_cache=600)
    state['http'] = aiohttp.ClientSession(connector=connector)
    state['sessions'] = 0
    # the free local STT is loaded in the background so a fallback (or ED02_STT=whisper) is instant
    asyncio.get_running_loop().run_in_executor(None, _preload_whisper)
    yield
    await state['http'].close()


app = FastAPI(title='Anuvad ED-02 voice engine', lifespan=lifespan)
app.mount('/static', StaticFiles(directory=WEB), name='static')


@app.get('/')
async def index():
    return FileResponse(WEB / 'index.html', headers={'Cache-Control': 'no-store'})


@app.get('/health')
async def health():
    return JSONResponse({'status': 'ok', 'configured': bool(SETTINGS.api_key) or bool(SETTINGS.llm_endpoints()),
                         'sessions': state.get('sessions', 0), 'languages': LANGUAGES,
                         'stt': SETTINGS.stt_model, 'llm': SETTINGS.llm_model, 'tts': SETTINGS.tts_model,
                         'providers': providers_summary(), 'whisper_error': state.get('whisper_error')})


@app.websocket('/ws')
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    if not SETTINGS.llm_endpoints():
        await ws.send_text(json.dumps({'type': 'error', 'message': 'No LLM configured: set SARVAM_API_KEY, GROQ_API_KEY, '
                                       'GEMINI_API_KEY or ED02_LOCAL_LLM_URL in backend/.env'}))
        await ws.close()
        return
    stamp = time.strftime('%Y%m%d-%H%M%S')
    session = Session(ws, state['http'], SETTINGS, run_logger(SETTINGS.runs_dir / f'session-{stamp}.jsonl'))
    state['sessions'] += 1
    try:
        await session.run()
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        log.exception('session failed')
        with contextlib.suppress(Exception):
            await ws.send_text(json.dumps({'type': 'error', 'message': f'{type(e).__name__}: {e}'[:300]}))
    finally:
        state['sessions'] -= 1
        await session.close()

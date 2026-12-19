"""Measure raw provider latencies (LLM first token, TTS first audio, STT finalisation).

Run:  .venv\\Scripts\\python.exe -m ed02.probe_latency  (from backend/)
Used to pick the fastest model/settings before wiring the engine.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import statistics
import sys
import time
from pathlib import Path

import aiohttp
import numpy as np
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
KEY = os.environ['SARVAM_API_KEY']
H = {'api-subscription-key': KEY}

Q = [
    ('hi-IN', 'Dijkstra algorithm में priority queue क्यों use करते हैं?'),
    ('mr-IN', 'Kirchhoff चा current law थोडक्यात सांग.'),
    ('en-IN', 'What is an eigenvalue in simple words?'),
    ('hi-IN', 'Binary search की Big-O complexity क्या है?'),
]
SYS = ('You are a voice STEM tutor. Reply in the language of the question in at most two short spoken '
       'sentences. Keep English technical terms in Latin script. No markdown.')


def pct(v, p):
    v = sorted(v)
    return v[max(0, int(np.ceil(len(v) * p)) - 1)] if v else None


async def llm_first_token(s: aiohttp.ClientSession, model: str, q: str, url: str, effort: str | None):
    body = {'model': model, 'stream': True, 'temperature': 0.2, 'max_tokens': 120,
            'messages': [{'role': 'system', 'content': SYS}, {'role': 'user', 'content': q}]}
    if effort:
        body['reasoning_effort'] = effort
    t0 = time.perf_counter()
    first = None
    text = ''
    async with s.post(url, json=body, headers=H) as r:
        if r.status != 200:
            return None, f'HTTP {r.status}: {(await r.text())[:200]}'
        async for raw in r.content:
            line = raw.decode().strip()
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if data == '[DONE]':
                break
            try:
                delta = json.loads(data)['choices'][0]['delta'].get('content')
            except (KeyError, IndexError, json.JSONDecodeError):
                continue
            if delta:
                if first is None:
                    first = (time.perf_counter() - t0) * 1000
                text += delta
    return first, text


async def bench_llm(s):
    configs = [
        ('sarvam-105b', 'https://api.sarvam.ai/v2/chat/completions', 'none'),
        ('gemma4', 'https://api.sarvam.ai/v2/chat/completions', 'none'),
        ('glm5.2', 'https://api.sarvam.ai/v2/chat/completions', 'none'),
        ('sarvam-105b-conversations', 'https://api.sarvam.ai/v1/chat/completions', None),
    ]
    out = {}
    for model, url, effort in configs:
        times, sample = [], ''
        for i in range(8):
            lang, q = Q[i % len(Q)]
            try:
                ft, text = await llm_first_token(s, model, q, url, effort)
            except Exception as e:  # noqa: BLE001
                ft, text = None, repr(e)
            if ft is None:
                sample = text
                break
            times.append(ft)
            sample = text
        out[model] = {'n': len(times), 'p50': pct(times, .5), 'p95': pct(times, .95), 'sample': sample[:160]}
        print('LLM', model, json.dumps(out[model], ensure_ascii=False), flush=True)
    return out


async def tts_first_audio(s, lang: str, text: str, speaker: str):
    url = 'wss://api.sarvam.ai/text-to-speech/ws/v2?model=bulbul:v4-flash&send_completion_event=true'
    ws = await s.ws_connect(url, headers=H)
    cfg = {'type': 'config', 'data': {'target_language_code': lang, 'speaker': speaker, 'pace': 1.1,
           'model': 'bulbul:v4-flash', 'speech_sample_rate': 16000, 'output_audio_codec': 'linear16',
           'min_buffer_size': 30, 'max_chunk_length': 150}}
    await ws.send_str(json.dumps(cfg))
    await asyncio.sleep(0.05)  # emulate a pre-warmed socket
    t0 = time.perf_counter()
    await ws.send_str(json.dumps({'type': 'text', 'data': {'text': text}}))
    await ws.send_str(json.dumps({'type': 'flush'}))
    first, total = None, 0
    pcm = bytearray()
    async for msg in ws:
        if msg.type != aiohttp.WSMsgType.TEXT:
            break
        d = json.loads(msg.data)
        if d.get('type') == 'audio':
            b = base64.b64decode(d['data']['audio'])
            if first is None:
                first = (time.perf_counter() - t0) * 1000
            pcm += b
        elif d.get('type') == 'event' and d.get('data', {}).get('event_type') == 'final':
            break
        elif d.get('type') == 'error':
            await ws.close()
            return None, d
    await ws.close()
    return first, bytes(pcm)


async def bench_tts(s, speaker):
    times = []
    for i in range(6):
        lang, q = Q[i % len(Q)]
        ft, pcm = await tts_first_audio(s, lang, 'ठीक है, समझते हैं।' if lang != 'en-IN' else 'Sure, let us see.', speaker)
        if ft is None:
            print('TTS error', pcm)
            return None
        times.append(ft)
    r = {'p50': pct(times, .5), 'p95': pct(times, .95), 'all': [round(t) for t in times]}
    print('TTS', speaker, r, flush=True)
    return r


async def synth(s, lang, text, speaker):
    ft, pcm = await tts_first_audio(s, lang, text, speaker)
    return np.frombuffer(pcm, dtype='<i2')


async def stt_final_after_end(s, pcm: np.ndarray, lang: str, keyterms: list[str] | None):
    from urllib.parse import urlencode
    params = {'language_code': lang, 'stream_type': 'fast', 'endpointing': 'manual', 'encoding': 'linear16',
              'sample_rate': '16000', 'model': 'saaras:v4', 'mode': 'codemix', 'return_timestamps': 'false'}
    if keyterms:
        params['keyterms'] = json.dumps(keyterms)
    ws = await s.ws_connect('wss://api.sarvam.ai/speech-to-text-realtime/ws?' + urlencode(params), headers=H)
    events = []
    done = asyncio.Event()
    t_end = None
    final = {}

    async def rx():
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            d = json.loads(msg.data)
            events.append((time.perf_counter(), d.get('event'), d.get('text')))
            if d.get('event') == 'transcript.final':
                final['t'] = time.perf_counter()
                final['text'] = d.get('text')
                done.set()
            if d.get('event') == 'error':
                final['err'] = d
                done.set()
    task = asyncio.create_task(rx())
    await ws.send_str(json.dumps({'event': 'speech_start'}))
    chunk = 800  # 50 ms
    for i in range(0, len(pcm), chunk):
        await ws.send_bytes(pcm[i:i + chunk].tobytes())
        await asyncio.sleep(0.05)
    t_end = time.perf_counter()
    await ws.send_str(json.dumps({'event': 'speech_end'}))
    try:
        await asyncio.wait_for(done.wait(), 6)
    except TimeoutError:
        pass
    await ws.close()
    task.cancel()
    partials = [e for e in events if e[1] == 'transcript.partial']
    return {'final_ms': (final['t'] - t_end) * 1000 if 't' in final else None, 'text': final.get('text'),
            'err': final.get('err'), 'partials': len(partials),
            'first_event': [e[1] for e in events][:6]}


async def main():
    sys.stdout.reconfigure(encoding='utf-8')
    what = sys.argv[1:] or ['llm', 'tts', 'stt']
    async with aiohttp.ClientSession() as s:
        if 'llm' in what:
            await bench_llm(s)
        if 'tts' in what:
            for spk in ('shubh_enhi_companion', 'ritu_hi_edtech', 'ritu_mr_narration'):
                await bench_tts(s, spk)
        if 'stt' in what:
            pcm = await synth(s, 'hi-IN', 'Dijkstra algorithm में priority queue क्यों use करते हैं?', 'shubh_enhi_companion')
            pcm = np.concatenate([np.zeros(3200, np.int16), pcm, np.zeros(1600, np.int16)])
            for kt in (None, ['Dijkstra', 'priority queue']):
                for _ in range(3):
                    print('STT', kt is not None, await stt_final_after_end(s, pcm, 'hi-IN', kt), flush=True)


if __name__ == '__main__':
    asyncio.run(main())

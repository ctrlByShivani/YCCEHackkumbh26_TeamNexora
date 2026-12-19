"""Standalone read-only real-time monitor for Anuvad AI.

Does NOT modify any existing backend code.
- Polls /health on local backend ports (default 8001 and 8000) and measures HTTP ping RTT.
- Uses LiveKitAPI from backend/.env (server-side only; secrets never leave this process)
  to discover active `anuvad-*` classroom rooms.
- Joins each active room as a hidden, subscribe-only observer (`auto_subscribe=False`)
  to receive broadcast `anuvad.events` packets (user input, model output, latency metrics,
  VoiceLock stats, state transitions, and Smartboard visuals) without affecting the session.
- Serves a simple single-page web UI at http://127.0.0.1:8787.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from livekit import api, rtc

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / 'backend' / '.env')

INDEX_HTML = Path(__file__).with_name('index.html')
DEFAULT_TARGETS = [
    ('8001', os.getenv('MONITOR_PRIMARY_URL', 'http://127.0.0.1:8001').rstrip('/')),
    ('8000', os.getenv('MONITOR_SECONDARY_URL', 'http://127.0.0.1:8000').rstrip('/')),
]
ROOM_PREFIX = os.getenv('MONITOR_ROOM_PREFIX', 'anuvad-')


def _percentile(values: list[float], p: float) -> float | None:
    clean = sorted(v for v in values if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0)
    if not clean:
        return None
    idx = max(0, math.ceil(len(clean) * p) - 1)
    return round(clean[idx], 1)


def _livekit_configured() -> bool:
    return bool(
        os.getenv('LIVEKIT_URL', '').startswith('wss://')
        and os.getenv('LIVEKIT_API_KEY')
        and os.getenv('LIVEKIT_API_SECRET')
    )


def _observer_token(room_name: str, identity: str) -> str:
    return (
        api.AccessToken(os.environ['LIVEKIT_API_KEY'], os.environ['LIVEKIT_API_SECRET'])
        .with_identity(identity)
        .with_ttl(timedelta(hours=1))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                hidden=True,
                can_publish=False,
                can_subscribe=True,
                can_publish_data=False,
            )
        )
        .to_jwt()
    )


class MonitorState:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.health: dict[str, dict[str, Any]] = {}
        self.livekit_status: dict[str, Any] = {
            'configured': _livekit_configured(),
            'connected': False,
            'error': None,
            'active_rooms': [],
            'last_poll_ts': None,
        }
        self.observers: dict[str, rtc.Room] = {}
        self.rooms_meta: dict[str, dict[str, Any]] = {}
        self._audio_tasks: dict[str, asyncio.Task] = {}
        self._rms_ring: dict[str, deque[tuple[float, float, bool]]] = {}
        self._noise_floor: dict[str, float] = {}
        self.messages: list[dict[str, Any]] = []
        self._msg_index: dict[str, dict[str, Any]] = {}
        self._student_seq: dict[str, int] = {}
        self._speech_end_mono: dict[str, float] = {}
        self._turn_latency_recorded: set[tuple[str, int]] = set()
        self._turn_server_latency: dict[tuple[str, int], float] = {}
        self._barge_duck_mono: dict[str, tuple[float, bool, int]] = {}
        self._pending_barge_stop: dict[str, tuple[float, int, str]] = {}
        self._pending_barge_recovery: dict[str, tuple[float, int, str]] = {}
        self.barge_history: deque[dict[str, Any]] = deque(maxlen=40)
        self.barge_stats: dict[str, Any] = {
            'confirmed': 0,
            'while_speaking': 0,
            'resumed': 0,
            'ducked': False,
            'last_reason': None,
            'last_ms': None,
            'last_stop_ms': None,
            'last_recovery_ms': None,
        }
        self.metrics: dict[str, deque[float]] = {}
        self.metric_meta: dict[str, dict[str, Any]] = {}
        self.turn_history: deque[dict[str, Any]] = deque(maxlen=40)
        self.raw_events: deque[dict[str, Any]] = deque(maxlen=250)
        self.session_info: dict[str, Any] = {
            'session_id': None,
            'room_name': None,
            'state': 'idle',
            'turn_id': 0,
            'subject': '-',
            'topic': '',
            'voicelock': 'off',
            'voice_stats': {},
            'last_event_ts': None,
        }

    def record_student_rms(self, room_name: str, rms: float) -> None:
        now_mono = time.perf_counter()
        floor = self._noise_floor.get(room_name, 0.008)
        threshold = max(floor * 3.5, 0.018)
        is_loud = rms > threshold
        if not is_loud:
            alpha = 0.12 if rms < floor else 0.02
            self._noise_floor[room_name] = max(0.004, min(0.05, (1.0 - alpha) * floor + alpha * rms))
        ring = self._rms_ring.get(room_name)
        if ring is None:
            ring = deque(maxlen=90)  # ~1.8 s of 20 ms frames (scalar RMS only; zero PCM kept)
            self._rms_ring[room_name] = ring
        ring.append((now_mono, rms, is_loud))

    def _trace_onset(self, samples: list[tuple[float, float, bool]], interrupt_mono: float, pred) -> float | None:
        # Find the most recent matching speech frame within 400 ms before interrupt.
        end_idx = None
        for i in range(len(samples) - 1, -1, -1):
            ts, rms, flag = samples[i]
            if interrupt_mono - ts > 0.40:
                break
            if pred(rms, flag):
                end_idx = i
                break
        if end_idx is None:
            return None
        # Walk backward to the start of this speech burst (allow 1 quiet 20 ms dip).
        start_idx = end_idx
        quiet_gap = 0
        for i in range(end_idx - 1, -1, -1):
            ts, rms, flag = samples[i]
            if interrupt_mono - ts > 1.5:
                break
            if pred(rms, flag):
                start_idx = i
                quiet_gap = 0
            else:
                quiet_gap += 1
                if quiet_gap >= 2:
                    break
        delta_ms = (interrupt_mono - samples[start_idx][0]) * 1000.0
        if 40.0 <= delta_ms <= 1500.0:
            return round(delta_ms, 1)
        return None

    def consume_audio_onset_ms(self, room_name: str, interrupt_mono: float) -> float | None:
        ring = self._rms_ring.get(room_name)
        if not ring:
            return None
        samples = list(ring)
        floor = self._noise_floor.get(room_name, 0.008)
        soft_th = max(floor * 2.5, 0.012)
        delta_ms = self._trace_onset(samples, interrupt_mono, lambda _rms, flag: flag)
        if delta_ms is None:
            delta_ms = self._trace_onset(samples, interrupt_mono, lambda rms, _flag: rms > soft_th)
        if delta_ms is not None:
            # Keep only frames near/after this interrupt instead of wiping the whole buffer.
            cutoff = interrupt_mono - 0.04
            self._rms_ring[room_name] = deque((s for s in samples if s[0] >= cutoff), maxlen=90)
        return delta_ms

    def clear_feed(self) -> None:
        self.messages.clear()
        self._msg_index.clear()
        self._student_seq.clear()
        self._speech_end_mono.clear()
        self._turn_latency_recorded.clear()
        self._turn_server_latency.clear()
        self._barge_duck_mono.clear()
        self._pending_barge_stop.clear()
        self._pending_barge_recovery.clear()
        self.barge_history.clear()
        self.barge_stats = {
            'confirmed': 0,
            'while_speaking': 0,
            'resumed': 0,
            'ducked': False,
            'last_reason': None,
            'last_ms': None,
            'last_stop_ms': None,
            'last_recovery_ms': None,
        }
        self.metrics.clear()
        self.metric_meta.clear()
        self.turn_history.clear()
        self.raw_events.clear()
        if not self.observers:
            self.session_info.update(
                state='idle',
                turn_id=0,
                voicelock='off',
                voice_stats={},
                last_event_ts=None,
            )

    def _metrics_summary(self) -> list[dict[str, Any]]:
        rows = []
        for name, values in sorted(self.metrics.items()):
            vals = list(values)
            if not vals:
                continue
            meta = self.metric_meta.get(name, {})
            rows.append({
                'name': name,
                'latest': round(vals[-1], 1),
                'p50': _percentile(vals, 0.50),
                'p95': _percentile(vals, 0.95),
                'count': len(vals),
                'clock': meta.get('clock', 'server_monotonic'),
            })
        return rows

    def snapshot(self) -> dict[str, Any]:
        return {
            'type': 'snapshot',
            'server_ts': time.time(),
            'health': self.health,
            'livekit': self.livekit_status,
            'rooms': list(self.rooms_meta.values()),
            'session': self.session_info,
            'messages': self.messages[-120:],
            'metrics': self._metrics_summary(),
            'turns': list(self.turn_history),
            'barge': {
                'stats': self.barge_stats,
                'history': list(self.barge_history),
            },
            'events': list(self.raw_events)[-80:],
        }

    async def broadcast(self, message: dict[str, Any]) -> None:
        if not self.clients:
            return
        dead: list[WebSocket] = []
        text = json.dumps(message, ensure_ascii=False)
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def _record_metric(self, name: str, value_ms: float, clock: str, turn_id: int, record_turn: bool = False) -> None:
        if not isinstance(value_ms, (int, float)) or not math.isfinite(value_ms) or value_ms < 0:
            return
        val = float(value_ms)
        bucket = self.metrics.setdefault(name, deque(maxlen=200))
        bucket.append(val)
        self.metric_meta[name] = {'clock': clock, 'turn_id': turn_id, 'ts': time.time()}
        if record_turn:
            self.turn_history.append({
                'turn_id': turn_id,
                'metric': name,
                'value_ms': round(val, 1),
                'clock': clock,
                'ts': time.time(),
            })

    def _upsert_message(
        self,
        key: str,
        speaker: str,
        text: str,
        final: bool,
        turn_id: int,
        session_id: str,
        raw_text: str | None = None,
        kind: str = 'transcript',
        title: str | None = None,
        latency_ms: float | None = None,
    ) -> dict[str, Any]:
        now = time.time()
        entry = self._msg_index.get(key)
        if entry is None:
            entry = {
                'id': key,
                'session_id': session_id,
                'speaker': speaker,
                'kind': kind,
                'title': title,
                'text': text,
                'raw_text': raw_text,
                'final': final,
                'turn_id': turn_id,
                'latency_ms': latency_ms,
                'ts': now,
                'updated_ts': now,
            }
            self._msg_index[key] = entry
            self.messages.append(entry)
            if len(self.messages) > 240:
                dropped = self.messages.pop(0)
                self._msg_index.pop(dropped['id'], None)
        else:
            entry['text'] = text
            if raw_text is not None:
                entry['raw_text'] = raw_text
            entry['final'] = final
            entry['turn_id'] = turn_id
            if latency_ms is not None:
                entry['latency_ms'] = latency_ms
            entry['updated_ts'] = now
        return entry

    async def handle_anuvad_event(self, room_name: str, data: bytes) -> None:
        try:
            evt = json.loads(data.decode('utf-8'))
        except Exception:
            return
        etype = evt.get('type', 'unknown')
        payload = evt.get('payload') if isinstance(evt.get('payload'), dict) else {}
        sid = str(evt.get('session_id') or room_name)
        turn_id = evt.get('turn_id') if isinstance(evt.get('turn_id'), int) else 0
        seq = evt.get('sequence')
        now = time.time()
        now_mono = time.perf_counter()

        self.session_info['session_id'] = sid
        self.session_info['room_name'] = room_name
        self.session_info['turn_id'] = turn_id
        self.session_info['last_event_ts'] = now

        changed_msg: dict[str, Any] | None = None

        if etype == 'state':
            st = str(payload.get('state', 'listening'))
            self.session_info['state'] = st
            if st == 'listening' and sid in self._pending_barge_stop:
                stop_mono, stop_turn, msg_key = self._pending_barge_stop.pop(sid)
                stop_ms = (now_mono - stop_mono) * 1000.0
                if 0 <= stop_ms <= 5000:
                    rounded_stop = round(stop_ms, 1)
                    self._record_metric('barge_in_server_stop', rounded_stop, 'monitor_wall_clock', stop_turn)
                    self.barge_stats['last_stop_ms'] = rounded_stop
                    if msg_key in self._msg_index:
                        m = self._msg_index[msg_key]
                        m['stop_ms'] = rounded_stop
                        if m.get('latency_ms') is None:
                            m['latency_ms'] = rounded_stop
                            m['latency_label'] = 'stop'
                        changed_msg = m
                    for item in reversed(self.barge_history):
                        if item.get('msg_key') == msg_key:
                            item['stop_ms'] = rounded_stop
                            break
            elif st == 'speaking':
                if sid in self._speech_end_mono and (sid, turn_id) not in self._turn_latency_recorded:
                    obs_ms = (now_mono - self._speech_end_mono.pop(sid)) * 1000.0
                    if 0 <= obs_ms <= 60000:
                        self._turn_latency_recorded.add((sid, turn_id))
                        self._record_metric('observed_speech_end_to_speaking', obs_ms, 'monitor_wall_clock', turn_id)
                if sid in self._pending_barge_recovery:
                    rec_mono, rec_turn, msg_key = self._pending_barge_recovery.pop(sid)
                    rec_ms = (now_mono - rec_mono) * 1000.0
                    if 0 <= rec_ms <= 30000:
                        rounded_rec = round(rec_ms, 1)
                        self._record_metric('barge_in_recovery', rounded_rec, 'monitor_wall_clock', rec_turn)
                        self.barge_stats['last_recovery_ms'] = rounded_rec
                        if msg_key in self._msg_index:
                            self._msg_index[msg_key]['recovery_ms'] = rounded_rec
                            changed_msg = self._msg_index[msg_key]
                        for item in reversed(self.barge_history):
                            if item.get('msg_key') == msg_key:
                                item['recovery_ms'] = rounded_rec
                                break
        elif etype == 'vad':
            if payload.get('state') == 'speech_end':
                self._speech_end_mono[sid] = now_mono
            elif payload.get('state') == 'speech_start':
                self.session_info['state'] = 'listening'
        elif etype == 'context':
            self.session_info['subject'] = str(payload.get('subject') or '-')
            self.session_info['topic'] = str(payload.get('topic') or '')
        elif etype == 'voicelock':
            self.session_info['voicelock'] = str(payload.get('state') or 'off')
        elif etype == 'voice_stats':
            self.session_info['voice_stats'] = payload
        elif etype == 'telemetry':
            name = str(payload.get('name') or 'metric')
            val = payload.get('value_ms')
            clock = str(payload.get('clock') or 'server_monotonic')
            is_turn_metric = name in {'server_first_frame', 'llm_first_token', 'tts_first_frame'}
            if isinstance(val, (int, float)):
                self._record_metric(name, float(val), clock, turn_id, record_turn=(name == 'server_first_frame'))
                if name == 'server_first_frame':
                    rounded = round(float(val), 1)
                    self._turn_server_latency[(sid, turn_id)] = rounded
                    tkey = f'{sid}:tutor:{turn_id}:turn-{turn_id}-speech'
                    if tkey in self._msg_index:
                        self._msg_index[tkey]['latency_ms'] = rounded
                        changed_msg = self._msg_index[tkey]
        elif etype == 'transcript':
            speaker = str(payload.get('speaker') or 'unknown')
            text = str(payload.get('text') or '')
            raw_text = payload.get('raw_text')
            final = bool(payload.get('final'))
            seg = str(payload.get('segment_id') or 'default')
            if speaker == 'student':
                sseq = self._student_seq.get(sid, 0)
                key = f'{sid}:student:{sseq}'
                if text.strip() or key in self._msg_index:
                    changed_msg = self._upsert_message(
                        key, 'student', text, final, turn_id, sid,
                        raw_text=str(raw_text) if isinstance(raw_text, str) else None,
                    )
                if final:
                    self._student_seq[sid] = sseq + 1
                    if sid not in self._speech_end_mono:
                        self._speech_end_mono[sid] = now_mono
            else:
                key = f'{sid}:tutor:{turn_id}:{seg}'
                lat = self._turn_server_latency.get((sid, turn_id))
                if lat is None and sid in self._speech_end_mono and (sid, turn_id) not in self._turn_latency_recorded:
                    obs_ms = (now_mono - self._speech_end_mono[sid]) * 1000.0
                    if 0 <= obs_ms <= 60000:
                        lat = round(obs_ms, 1)
                if text.strip() or key in self._msg_index:
                    changed_msg = self._upsert_message(
                        key, speaker, text, final, turn_id, sid, latency_ms=lat,
                    )
                if final:
                    self.session_info['state'] = 'listening'
        elif etype == 'visual':
            kind = str(payload.get('kind') or 'formula')
            title = str(payload.get('title') or kind)
            content = str(payload.get('content') or '')
            key = f'{sid}:visual:{turn_id}:{seq}'
            changed_msg = self._upsert_message(
                key, 'smartboard', content, True, turn_id, sid, kind=kind, title=title,
            )
        elif etype == 'error':
            msg = str(payload.get('message') or 'Voice stream error')
            key = f'{sid}:error:{seq}'
            changed_msg = self._upsert_message(key, 'system', msg, True, turn_id, sid, kind='error', title='Error')
        elif etype == 'playback':
            action = str(payload.get('action') or '')
            if action == 'duck':
                was_speaking = self.session_info.get('state') == 'speaking'
                if sid not in self._barge_duck_mono:
                    self._barge_duck_mono[sid] = (now_mono, was_speaking, turn_id)
                self.barge_stats['ducked'] = True
            elif action == 'resume':
                duck_info = self._barge_duck_mono.pop(sid, None)
                self.barge_stats['ducked'] = False
                if duck_info is not None:
                    duck_mono, was_speaking, duck_turn = duck_info
                    res_ms = (now_mono - duck_mono) * 1000.0
                    if 0 <= res_ms <= 15000:
                        rounded_res = round(res_ms, 1)
                        self._record_metric('barge_in_duck_to_resume', rounded_res, 'monitor_wall_clock', duck_turn)
                        self.barge_stats['resumed'] += 1
                        entry = {
                            'turn_id': duck_turn,
                            'outcome': 'resumed',
                            'reason': 'false_barge_or_timeout',
                            'while_speaking': was_speaking,
                            'value_ms': rounded_res,
                            'clock': 'monitor_wall_clock',
                            'ts': now,
                        }
                        self.barge_history.append(entry)
                        changed_msg = self._upsert_message(
                            f'{sid}:barge-resume:{seq}',
                            'barge',
                            'Provisional duck cleared — model resumed speaking (not confirmed as barge-in).',
                            True,
                            duck_turn,
                            sid,
                            kind='resumed',
                            title='Barge-in Cancelled · Resumed',
                            latency_ms=rounded_res,
                        )
        elif etype == 'interrupt':
            reason = str(payload.get('reason') or 'interrupt')
            duck_info = self._barge_duck_mono.pop(sid, None)
            was_speaking = (self.session_info.get('state') == 'speaking') or (duck_info is not None and duck_info[1])
            self.barge_stats['ducked'] = False
            barge_ms: float | None = None
            if duck_info is not None:
                duck_mono, _, _ = duck_info
                delta = (now_mono - duck_mono) * 1000.0
                if 0 <= delta <= 15000:
                    barge_ms = round(delta, 1)
                    self._record_metric('barge_in_duck_to_interrupt', barge_ms, 'monitor_wall_clock', turn_id)
            if was_speaking or duck_info is not None:
                onset_ms = self.consume_audio_onset_ms(room_name, now_mono)
                if onset_ms is not None:
                    self._record_metric('barge_in_onset_to_interrupt', onset_ms, 'monitor_audio_onset', turn_id)
                self.barge_stats['confirmed'] += 1
                if was_speaking:
                    self.barge_stats['while_speaking'] += 1
                self.barge_stats['last_reason'] = reason
                if onset_ms is not None:
                    self.barge_stats['last_ms'] = onset_ms
                elif barge_ms is not None:
                    self.barge_stats['last_ms'] = barge_ms
                msg_key = f'{sid}:barge:{seq}'
                self._pending_barge_stop[sid] = (now_mono, turn_id, msg_key)
                self._pending_barge_recovery[sid] = (now_mono, turn_id, msg_key)
                primary_ms = onset_ms if onset_ms is not None else barge_ms
                primary_label = 'onset→int' if onset_ms is not None else ('duck→int' if barge_ms is not None else None)
                self.barge_history.append({
                    'msg_key': msg_key,
                    'turn_id': turn_id,
                    'outcome': 'confirmed',
                    'reason': reason,
                    'while_speaking': was_speaking,
                    'onset_ms': onset_ms,
                    'value_ms': barge_ms,
                    'stop_ms': None,
                    'recovery_ms': None,
                    'clock': 'monitor_audio_onset' if onset_ms is not None else ('monitor_wall_clock' if barge_ms is not None else 'server_stop_wall_clock'),
                    'ts': now,
                })
                label = f'User interrupted model ({reason})' if was_speaking else f'Interrupt ({reason})'
                changed_msg = self._upsert_message(
                    msg_key,
                    'barge',
                    label,
                    True,
                    turn_id,
                    sid,
                    kind='confirmed',
                    title='Barge-in' if was_speaking else 'Interrupt',
                    latency_ms=primary_ms,
                )
                if primary_label is not None:
                    changed_msg['latency_label'] = primary_label
                if onset_ms is not None and barge_ms is not None:
                    changed_msg['duck_ms'] = barge_ms
            self.session_info['state'] = 'listening'
            self._speech_end_mono.pop(sid, None)

        raw_item = {
            'ts': now,
            'room': room_name,
            'turn_id': turn_id,
            'seq': seq,
            'type': etype,
            'payload': payload,
        }
        self.raw_events.append(raw_item)

        await self.broadcast({
            'type': 'event',
            'session': self.session_info,
            'message': changed_msg,
            'metrics': self._metrics_summary(),
            'turns': list(self.turn_history),
            'barge': {
                'stats': self.barge_stats,
                'history': list(self.barge_history),
            },
            'raw': raw_item,
        })


state = MonitorState()


async def _poll_health_loop() -> None:
    async with httpx.AsyncClient(timeout=2.5) as client:
        while True:
            for port, base in DEFAULT_TARGETS:
                t0 = time.perf_counter()
                try:
                    resp = await client.get(f'{base}/health')
                    rtt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                    data = resp.json() if resp.headers.get('content-type', '').startswith('application/json') else {}
                    state.health[port] = {
                        'port': port,
                        'url': base,
                        'reachable': resp.status_code == 200,
                        'status_code': resp.status_code,
                        'rtt_ms': rtt_ms,
                        'ready': bool(data.get('ready')),
                        'provider': data.get('voice_provider') or ('sarvam' if 'stt' in (data.get('models') or {}) else 'unknown'),
                        'models': data.get('models') or {},
                        'voicelock_available': bool(data.get('voicelock_available')),
                        'missing': data.get('missing') or [],
                        'version': data.get('version'),
                        'checked_ts': time.time(),
                    }
                except Exception as exc:
                    state.health[port] = {
                        'port': port,
                        'url': base,
                        'reachable': False,
                        'status_code': None,
                        'rtt_ms': None,
                        'ready': False,
                        'provider': None,
                        'models': {},
                        'voicelock_available': False,
                        'missing': [],
                        'error': type(exc).__name__,
                        'checked_ts': time.time(),
                    }
            await state.broadcast({'type': 'health', 'health': state.health, 'livekit': state.livekit_status, 'rooms': list(state.rooms_meta.values())})
            await asyncio.sleep(2.0)


async def _watch_student_audio(room_name: str, track: rtc.Track) -> None:
    """Read-only scalar RMS tracker on student mic track. Zero PCM stored or logged."""
    try:
        async with contextlib.aclosing(
            rtc.AudioStream(track, sample_rate=16000, num_channels=1, frame_size_ms=20, capacity=50)
        ) as stream:
            async for event in stream:
                pcm = np.frombuffer(bytes(event.frame.data), dtype='<i2').astype(np.float32) / 32768.0
                if pcm.size:
                    rms = float(np.sqrt(np.mean(pcm * pcm)))
                    state.record_student_rms(room_name, rms)
    except asyncio.CancelledError:
        pass
    except Exception:
        pass
    finally:
        state._audio_tasks.pop(room_name, None)


def _subscribe_student_pub(participant: rtc.RemoteParticipant, publication: rtc.RemoteTrackPublication) -> None:
    if participant.identity.startswith('student-') and publication.kind == rtc.TrackKind.KIND_AUDIO:
        with contextlib.suppress(Exception):
            publication.set_subscribed(True)


async def _attach_room(room_name: str, num_participants: int) -> None:
    if room_name in state.observers:
        return
    room = rtc.Room()
    state.observers[room_name] = room
    state.rooms_meta[room_name] = {
        'name': room_name,
        'participants': num_participants,
        'attached': False,
        'joined_ts': time.time(),
    }

    @room.on('data_received')
    def on_data(packet: rtc.DataPacket) -> None:
        if packet.topic == 'anuvad.events' and packet.data:
            asyncio.create_task(state.handle_anuvad_event(room_name, bytes(packet.data)))

    @room.on('track_published')
    def on_pub(publication: rtc.RemoteTrackPublication, participant: rtc.RemoteParticipant) -> None:
        _subscribe_student_pub(participant, publication)

    @room.on('track_subscribed')
    def on_sub(track: rtc.Track, _pub: rtc.RemoteTrackPublication, participant: rtc.RemoteParticipant) -> None:
        if participant.identity.startswith('student-') and track.kind == rtc.TrackKind.KIND_AUDIO:
            prev = state._audio_tasks.pop(room_name, None)
            if prev is not None:
                prev.cancel()
            state._audio_tasks[room_name] = asyncio.create_task(_watch_student_audio(room_name, track))

    @room.on('disconnected')
    def on_disconnect(*_args: Any) -> None:
        state.observers.pop(room_name, None)
        state.rooms_meta.pop(room_name, None)
        task = state._audio_tasks.pop(room_name, None)
        if task is not None:
            task.cancel()
        state._rms_ring.pop(room_name, None)
        state._noise_floor.pop(room_name, None)
        if not state.observers:
            state.session_info['state'] = 'idle'
        asyncio.create_task(state.broadcast({
            'type': 'rooms',
            'rooms': list(state.rooms_meta.values()),
            'session': state.session_info,
        }))

    try:
        identity = f'monitor-{uuid.uuid4().hex[:8]}'
        token = _observer_token(room_name, identity)
        await room.connect(
            os.environ['LIVEKIT_URL'],
            token,
            options=rtc.RoomOptions(auto_subscribe=False),
        )
        # Subscribe to any student audio track already published before the monitor joined.
        for participant in room.remote_participants.values():
            for publication in participant.track_publications.values():
                _subscribe_student_pub(participant, publication)
        if room_name in state.rooms_meta:
            state.rooms_meta[room_name]['attached'] = True
        await state.broadcast({'type': 'rooms', 'rooms': list(state.rooms_meta.values()), 'session': state.session_info})
    except Exception:
        state.observers.pop(room_name, None)
        state.rooms_meta.pop(room_name, None)
        task = state._audio_tasks.pop(room_name, None)
        if task is not None:
            task.cancel()
        with contextlib.suppress(Exception):
            await room.disconnect()


async def _poll_livekit_loop() -> None:
    while True:
        if not _livekit_configured():
            state.livekit_status.update(configured=False, connected=False, error='LiveKit env vars missing in backend/.env', active_rooms=[], last_poll_ts=time.time())
            await asyncio.sleep(5.0)
            continue
        try:
            async with api.LiveKitAPI() as client:
                resp = await client.room.list_rooms(api.ListRoomsRequest())
            active = [r for r in resp.rooms if r.name.startswith(ROOM_PREFIX)]
            active_names = {r.name for r in active}
            state.livekit_status.update(
                configured=True,
                connected=True,
                error=None,
                active_rooms=sorted(active_names),
                last_poll_ts=time.time(),
            )
            for r in active:
                if r.name in state.observers and r.num_participants <= 1:
                    obs = state.observers.pop(r.name, None)
                    state.rooms_meta.pop(r.name, None)
                    if obs is not None:
                        asyncio.create_task(obs.disconnect())
                    continue
                if r.name not in state.observers:
                    if r.num_participants >= 1:
                        asyncio.create_task(_attach_room(r.name, r.num_participants))
                elif r.name in state.rooms_meta:
                    state.rooms_meta[r.name]['participants'] = r.num_participants
            for name in list(state.observers):
                if name not in active_names:
                    obs = state.observers.pop(name, None)
                    state.rooms_meta.pop(name, None)
                    if obs is not None:
                        asyncio.create_task(obs.disconnect())
            if not active and not state.observers and state.session_info.get('state') != 'idle':
                state.session_info['state'] = 'idle'
        except Exception as exc:
            state.livekit_status.update(
                configured=True,
                connected=False,
                error=type(exc).__name__,
                last_poll_ts=time.time(),
            )
        await asyncio.sleep(1.5)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    health_task = asyncio.create_task(_poll_health_loop())
    lk_task = asyncio.create_task(_poll_livekit_loop())
    yield
    health_task.cancel()
    lk_task.cancel()
    await asyncio.gather(health_task, lk_task, return_exceptions=True)
    for task in list(state._audio_tasks.values()):
        task.cancel()
    state._audio_tasks.clear()
    for obs in list(state.observers.values()):
        with contextlib.suppress(Exception):
            await obs.disconnect()
    state.observers.clear()


app = FastAPI(title='Anuvad AI Live Monitor', version='1.0.0', lifespan=lifespan)


@app.get('/')
async def index():
    return FileResponse(INDEX_HTML)


@app.get('/api/snapshot')
async def get_snapshot():
    return JSONResponse(state.snapshot())


@app.post('/api/clear')
async def clear_feed():
    state.clear_feed()
    await state.broadcast(state.snapshot())
    return {'status': 'cleared'}


@app.websocket('/ws')
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    state.clients.add(ws)
    try:
        await ws.send_text(json.dumps(state.snapshot(), ensure_ascii=False))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        state.clients.discard(ws)


if __name__ == '__main__':
    import uvicorn

    port = int(os.getenv('MONITOR_PORT', '8787'))
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='warning')

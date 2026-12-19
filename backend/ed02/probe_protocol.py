"""Protocol probes: multi-flush TTS sockets and STT language 'auto' with code-mixed speech."""
from __future__ import annotations

import asyncio
import base64
import json
import sys
import time

import aiohttp
import numpy as np

from ed02.probe_latency import H, stt_final_after_end


async def tts_multi_flush(s):
    url = 'wss://api.sarvam.ai/text-to-speech/ws/v2?model=bulbul:v4-flash&send_completion_event=true'
    ws = await s.ws_connect(url, headers=H)
    await ws.send_str(json.dumps({'type': 'config', 'data': {
        'target_language_code': 'hi-IN', 'speaker': 'shubh_enhi_companion', 'pace': 1.1, 'model': 'bulbul:v4-flash',
        'speech_sample_rate': 16000, 'output_audio_codec': 'linear16', 'min_buffer_size': 30, 'max_chunk_length': 150}}))
    t0 = time.perf_counter()
    log = []

    async def rx():
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                log.append(('closed', msg.type))
                break
            d = json.loads(msg.data)
            t = round((time.perf_counter() - t0) * 1000)
            if d.get('type') == 'audio':
                log.append((t, 'audio', len(base64.b64decode(d['data']['audio'])) // 2))
            else:
                log.append((t, d.get('type'), d.get('data')))
    task = asyncio.create_task(rx())
    for i, text in enumerate(['ठीक है, समझते हैं।', 'Dijkstra algorithm हर step पर सबसे छोटी distance वाला node चुनता है।',
                              'इसीलिए priority queue use होती है।']):
        await ws.send_str(json.dumps({'type': 'text', 'data': {'text': text}}))
        await ws.send_str(json.dumps({'type': 'flush'}))
        log.append((round((time.perf_counter() - t0) * 1000), 'sent', i))
        await asyncio.sleep(0.15)
    await asyncio.sleep(4)
    await ws.close()
    task.cancel()
    for row in log:
        print('TTS', row)


async def main():
    sys.stdout.reconfigure(encoding='utf-8')
    from ed02.probe_latency import synth
    async with aiohttp.ClientSession() as s:
        await tts_multi_flush(s)
        mr = await synth(s, 'mr-IN', 'Kirchhoff चा current law junction वर कसा apply करायचा?', 'ritu_mr_narration')
        hi = await synth(s, 'hi-IN', 'Eigenvalue का मतलब simple words में समझाओ।', 'ritu_hi_edtech')
        pad = lambda x: np.concatenate([np.zeros(3200, np.int16), x, np.zeros(1600, np.int16)])
        for name, pcm in (('mr', pad(mr)), ('hi', pad(hi))):
            for lang in ('auto', 'hi-IN', 'mr-IN'):
                r = await stt_final_after_end(s, pcm, lang, None)
                print('STT', name, lang, r['final_ms'] and round(r['final_ms']), r['text'], r['err'])


if __name__ == '__main__':
    asyncio.run(main())

"""Deterministic evaluation fixtures (dev split only): learner utterances, interruptions and
classroom noise. Synthesised once with Bulbul voices that differ from the tutor voice and cached
as WAV so every run (and a judge) streams identical audio. Seeded noise mixing.

Human recordings can replace the synthetic utterances: drop `<id>.wav` (16 kHz mono) into
`ed02/data/human/` and run the suite with `--human`.
"""
from __future__ import annotations

import asyncio
import base64
import json
import math
from pathlib import Path

import aiohttp
import numpy as np
import soundfile as sf

from .config import BACKEND_DIR, PKG_DIR, SAMPLE_RATE, SETTINGS

DATA = PKG_DIR / 'data'
SYN = DATA / 'synthetic'
HUMAN = DATA / 'human'
CORPUS = BACKEND_DIR.parent / 'evaluation' / 'corpus.json'
SEED = SETTINGS.seed

LEARNER_VOICES = {
    'hi-IN': ['aditya_hi_conversational', 'shreya_hi_conversational', 'rahul_hi_conversational',
              'kavya_hi_conversational', 'amit_hi_conversational'],
    'mr-IN': ['ishita_mr_conversational', 'rupali_mr_stories', 'soham_mr_narration', 'mrunal_mr_narration'],
}
# Mid-answer interruptions (real follow-up questions, code-mixed).
INTERRUPTIONS = [
    ('hi-IN', 'रुको, Big-O notation फिर से simple तरीके से बताओ.'),
    ('mr-IN', 'थांबा, recursion चा base case म्हणजे काय?'),
    ('hi-IN', 'एक मिनट, Dijkstra negative weights के साथ काम करता है क्या?'),
    ('mr-IN', 'थांबा थांबा, eigenvalue चा उपयोग कुठे होतो?'),
    ('hi-IN', 'रुको, Kirchhoff voltage law का example दो.'),
]
# Background classroom chatter for babble (no target STEM terms).
CHATTER = [
    ('hi-IN', 'अरे कल की class में क्या हुआ था, मुझे notes भेज देना.'),
    ('mr-IN', 'आज canteen मध्ये काय मिळतंय माहिती आहे का?'),
    ('en-IN', 'Did you finish the lab record, we have to submit it tomorrow morning.'),
    ('hi-IN', 'बस थोड़ी देर और, फिर हम library चलते हैं.'),
    ('mr-IN', 'तुझा project partner कोण आहे यावेळी?'),
    ('en-IN', 'The bus was late again today, I almost missed the first lecture.'),
    ('hi-IN', 'मैंने वो movie देखी, ending बहुत अच्छी थी यार.'),
    ('mr-IN', 'उद्या सकाळी लवकर ये, आपण सराव करू.'),
]
CHATTER_VOICES = ['rehan_hi_social', 'suhani_hi_social', 'neha_mr_narration', 'sunny_en_social',
                  'tarun_hi_conversational', 'ritu_mr_narration', 'amelia_en_conversational', 'manan_hi_conversational']


async def synth(http: aiohttp.ClientSession, lang: str, text: str, speaker: str, pace: float = 1.0) -> np.ndarray:
    url = f'wss://api.sarvam.ai/text-to-speech/ws/v2?model={SETTINGS.tts_model}&send_completion_event=true'
    async with http.ws_connect(url, headers={'api-subscription-key': SETTINGS.api_key}) as ws:
        await ws.send_str(json.dumps({'type': 'config', 'data': {
            'target_language_code': lang, 'speaker': speaker, 'pace': pace, 'model': SETTINGS.tts_model,
            'speech_sample_rate': SAMPLE_RATE, 'output_audio_codec': 'linear16', 'min_buffer_size': 30,
            'max_chunk_length': 250}}))
        await ws.send_str(json.dumps({'type': 'text', 'data': {'text': text}}, ensure_ascii=False))
        await ws.send_str('{"type": "flush"}')
        pcm = bytearray()
        async for msg in ws:
            d = json.loads(msg.data)
            if d.get('type') == 'audio':
                pcm += base64.b64decode(d['data']['audio'])
            elif d.get('type') == 'event' and d['data'].get('event_type') == 'final':
                break
            elif d.get('type') == 'error':
                raise RuntimeError(d)
    return np.frombuffer(bytes(pcm), '<i2').astype(np.float32) / 32768


def trim(x: np.ndarray, thr_db: float = -45) -> np.ndarray:
    win = 160
    env = np.array([np.sqrt(np.mean(x[i:i + win] ** 2) + 1e-12) for i in range(0, len(x), win)])
    on = np.where(20 * np.log10(env) > thr_db)[0]
    if len(on) == 0:
        return x
    return x[max(0, on[0] * win - 800): min(len(x), (on[-1] + 1) * win + 800)]


def corpus() -> dict:
    return json.loads(CORPUS.read_text(encoding='utf-8'))


async def build(force: bool = False) -> None:
    SYN.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    jobs = []
    for i, u in enumerate(corpus()['utterances']):
        voices = LEARNER_VOICES[u['language']]
        jobs.append((SYN / f"{u['id']}.wav", u['language'], u['text'], voices[i % len(voices)],
                     float(rng.choice([0.95, 1.0, 1.05, 1.1]))))
    for i, (lang, text) in enumerate(INTERRUPTIONS):
        voices = LEARNER_VOICES[lang]
        jobs.append((SYN / f'int{i:02d}.wav', lang, text, voices[(i + 2) % len(voices)], 1.1))
    for i, (lang, text) in enumerate(CHATTER):
        jobs.append((SYN / f'chat{i:02d}.wav', lang, text, CHATTER_VOICES[i], 1.0))
    sem = asyncio.Semaphore(4)
    async with aiohttp.ClientSession() as http:
        async def one(path, lang, text, voice, pace):
            if path.exists() and not force:
                return
            async with sem:
                audio = trim(await synth(http, lang, text, voice, pace))
            sf.write(path, audio, SAMPLE_RATE, subtype='PCM_16')
            print('fixture', path.name, voice, f'{len(audio) / SAMPLE_RATE:.2f}s', flush=True)
        await asyncio.gather(*(one(*j) for j in jobs))
    noise_path = SYN / 'classroom_noise.wav'
    if force or not noise_path.exists():
        sf.write(noise_path, classroom_noise(60.0), SAMPLE_RATE, subtype='PCM_16')


def load(path: Path) -> np.ndarray:
    x, sr = sf.read(path, dtype='float32')
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != SAMPLE_RATE:
        n = int(len(x) * SAMPLE_RATE / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    return x


def classroom_noise(seconds: float) -> np.ndarray:
    """Babble of 5 overlapping distant talkers + fan hum + pink noise + desk transients (seeded)."""
    rng = np.random.default_rng(SEED)
    n = int(seconds * SAMPLE_RATE)
    babble = np.zeros(n, np.float32)
    clips = [load(p) for p in sorted(SYN.glob('chat*.wav'))]
    for _ in range(5):                                   # 5 simultaneous talkers
        pos = int(rng.integers(0, SAMPLE_RATE))
        while pos < n:
            c = clips[int(rng.integers(len(clips)))] * float(rng.uniform(0.5, 1.0))
            c = np.convolve(c, np.exp(-np.arange(1200) / 300.0) * rng.normal(0, 1, 1200) * 0.02, 'same')  # room
            end = min(n, pos + len(c))
            babble[pos:end] += c[:end - pos]
            pos = end + int(rng.integers(SAMPLE_RATE // 4, SAMPLE_RATE))
    t = np.arange(n) / SAMPLE_RATE
    hum = 0.6 * np.sin(2 * np.pi * 50 * t) + 0.3 * np.sin(2 * np.pi * 100 * t) + 0.2 * np.sin(2 * np.pi * 150 * t)
    white = rng.normal(0, 1, n)
    pink = np.cumsum(white)
    pink = pink - np.convolve(pink, np.ones(256) / 256, 'same')   # crude 1/f, DC removed
    pink /= np.std(pink) + 1e-9
    clicks = np.zeros(n)
    for k in rng.integers(0, n - 400, size=int(seconds / 3)):
        clicks[k:k + 400] += np.hanning(400) * rng.normal(0, 1, 400) * 3
    def unit(x):
        return x / (np.sqrt(np.mean(x ** 2)) + 1e-9)
    mix = unit(babble) * 1.0 + unit(hum) * 0.35 + unit(pink) * 0.45 + clicks * 0.15
    mix = mix / (np.sqrt(np.mean(mix ** 2)) + 1e-9) * 0.05
    return mix.astype(np.float32)


def active_rms(x: np.ndarray) -> float:
    """RMS over active speech (frames within 30 dB of the loudest), the usual SNR reference."""
    win = 320
    frames = [x[i:i + win] for i in range(0, len(x) - win, win)]
    e = np.array([np.mean(f ** 2) for f in frames]) + 1e-12
    act = e[10 * np.log10(e) > 10 * np.log10(e.max()) - 30]
    return float(np.sqrt(act.mean()))


def noise_gain_for(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> float:
    return active_rms(speech) / (float(np.sqrt(np.mean(noise ** 2))) * 10 ** (snr_db / 20))


if __name__ == '__main__':
    import sys
    asyncio.run(build(force='--force' in sys.argv))
    print('fixtures ready in', SYN)

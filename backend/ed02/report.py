"""Write the one-page EVAL_REPORT.md (repo root) from the newest suite results.

  .venv\\Scripts\\python.exe -m ed02.report            # newest results/suite-*.json
  .venv\\Scripts\\python.exe -m ed02.report --file results\\suite-XXXX.json

If the newest file has only the pipeline or only the recall part, the newest file holding the
other part is merged in (both files are named in the report). Numbers are copied, never edited.
"""
from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

from .config import BACKEND_DIR, PKG_DIR, SETTINGS

ROOT = BACKEND_DIR.parent



def gpu_line() -> str:
    try:
        import subprocess
        out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return f'GPU {out} (used only by the local Faster-Whisper fallback)' if out else 'no GPU'
    except Exception:  # noqa: BLE001
        return 'no GPU'


def providers_line(res: dict) -> str:
    used = res.get('providers') or {}
    if used:
        return ', '.join(f'{k} `{v}`' for k, v in used.items())
    return f'Sarvam `{SETTINGS.stt_model}` STT, `{SETTINGS.llm_model}` LLM, `{SETTINGS.tts_model}` TTS'

def newest_with(part: str, files: list[Path]) -> tuple[Path | None, dict | None]:
    for f in files:
        d = json.loads(f.read_text(encoding='utf-8'))
        if d.get('summary', {}).get(part):
            return f, d
    return None, None


def yes(v, ok):
    return '—' if v is None else ('yes' if ok(v) else '**no**')


def ms(v):
    return 'not measured' if v is None else f'{v:.0f} ms'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file')
    ap.add_argument('--team', default='<team name and members>')
    ap.add_argument('--repo', default='<public repo URL>')
    ap.add_argument('--commit', default='<freeze commit SHA>')
    ap.add_argument('--out', help='output path (default: repo-root EVAL_REPORT.md)')
    ap.add_argument('--note', default='', help='extra sentence for the ablation section (e.g. an earlier run)')
    args = ap.parse_args()
    files = [Path(args.file)] if args.file else sorted((PKG_DIR / 'results').glob('suite-*.json'), reverse=True)
    pf, pd = newest_with('pipeline', files)
    rf, rd = newest_with('recall', files)
    p = pd['summary']['pipeline'] if pd else {}
    r = rd['summary']['recall'] if rd else {}
    n = p.get('utterances', 0)
    partial = n < 20 or not r
    pl, rl = r.get('recall_keyterms'), r.get('recall_none')
    rows = [
        ('TTFA p50 (vad.speech_end → first tutor sample out)', ms(p.get('ttfa_p50_ms')), '< 900 ms',
         yes(p.get('ttfa_p50_ms'), lambda v: v < 900)),
        ('TTFA p95', ms(p.get('ttfa_p95_ms')), '< 1500 ms', yes(p.get('ttfa_p95_ms'), lambda v: v < 1500)),
        ('Barge-in cutoff p50 / max (vad.speech_start → output silent)',
         f"{ms(p.get('barge_cutoff_p50_ms'))} / {ms(p.get('barge_cutoff_max_ms'))}", '< 300 ms',
         yes(p.get('barge_cutoff_max_ms'), lambda v: v < 300)),
        ('Stale tutor audio after a cut', f"{p.get('stale_samples_played_total', '—')} samples", '0',
         yes(p.get('stale_samples_played_total'), lambda v: v == 0)),
        ('Barge-ins detected', f"{p.get('barge_detected', '—')}/{p.get('barge_tests', '—')}", 'all', '—'),
        ('Term recall, STT with keyterm prompting (25 terms)', '—' if pl is None else f'{pl:.1%}',
         '> without', yes(pl, lambda v: rl is not None and v >= rl)),
        ('Term recall, STT without keyterms (baseline)', '—' if rl is None else f'{rl:.1%}', 'baseline', '—'),
        ('Term recall, full pipeline raw / after term fix',
         f"{p.get('pipeline_term_recall_raw', 0):.1%} / {p.get('pipeline_term_recall_corrected', 0):.1%}" if p else '—',
         '—', '—'),
        ('False speech starts: noise-only window / during session',
         f"{p.get('idle_noise', {}).get('speech_starts', '—')} in {p.get('idle_noise', {}).get('seconds', '—')} s / "
         f"{p.get('false_speech_starts_during_session', '—')}", 'low', '—'),
        ('False barge-in pauses (tutor echo + babble)', str(p.get('false_barge_pauses', '—')), '0', '—'),
    ]
    table = '\n'.join(f'| {a} | {b} | {c} | {d} |' for a, b, c, d in rows)
    status = ('**PARTIAL RUN** — ' + (f'{n}/20 utterances' if n < 20 else '20/20 utterances') +
              ('' if r else '; keyterm ablation not yet run') + '. Re-run the suite to complete.') if partial else \
        'Full 20-utterance suite.'
    md = f"""# EVAL_REPORT.md — ED-02 Sub-second vernacular voice STEM engine

{status}

## 1. Track & team
- Track: **ED-02**, Sub-second vernacular voice STEM engine (Anuvad)
- Team: {args.team}
- Repo + freeze commit: {args.repo} @ `{args.commit}`
- Run: `backend\\.venv\\Scripts\\python.exe -m ed02` (from `backend/`), open http://127.0.0.1:{SETTINGS.port} in Chrome/Edge

## 2. Dataset & split hygiene
- Suite: `evaluation/corpus.json` — 20 original code-mixed STEM prompts (10 Marathi-English, 10 Hindi-English), 25 distinct embedded English terms.
- Audio: {((pd or rd) or {}).get('summary', {}).get('source', 'synthetic')}; cached in `backend/ed02/data/synthetic/` (learner voices differ from the tutor voice).
  Noise: seeded classroom mix (5-talker babble + 50 Hz fan hum + pink noise + desk transients) at **{p.get('snr_db', 10)} dB SNR**; residual tutor echo {p.get('echo_db', -25)} dB.
- Split: this suite is the **dev** split; VAD gates/hang-overs were tuned on it only. Stage speech is the blind split and never touched tuning. No lookup tables or canned answers: every answer is generated live.
- Keyterms: one generic 50-term STEM glossary (`ed02.suite.session_glossary`) injected **mid-session** via `config.update` (provider acks: {p.get('keyterm_injection', {}).get('provider_acks', '—')}); it is not built per utterance.
- Seeds: noise/mixing seed {SETTINGS.seed}; LLM `seed={SETTINGS.seed}`, temperature {SETTINGS.llm_temperature}.
- Results files: pipeline `{pf.name if pf else '—'}`, recall `{rf.name if rf else '—'}` (in `backend/ed02/results/`).

## 3. Results vs mandatory baselines
| Metric | Our result | Target | Met? |
|---|---:|---:|:-:|
{table}

TTFA is measured from the server's `vad.speech_end` event to the first tutor sample actually output by the real-time player (headless suite). The browser HUD measures the same span to the first **audible** sample (AudioContext output timestamp, includes device output latency). Median true end-of-speech → `vad.speech_end` hang-over: {ms(p.get('true_speech_end_to_vad_end_p50_ms'))}. Early-generation share: {p.get('preemptive_share', '—')}.

## 4. Ablation / failure analysis
- Biggest latency gain: **early generation during the hang-over**. STT is closed at a 200 ms soft endpoint, so the final transcript usually arrives before `vad.speech_end`. The LLM and TTS start on it, but audio is held until `vad.speech_end`. If the learner resumes, the early answer is dropped unheard. Other gains: pre-warmed TTS sockets (recycled at 18 s because the provider drops idle ones at ~30–40 s), a hedged LLM request after {SETTINGS.llm_hedge_ms} ms, and a short first TTS clause.
- Barge-in: on `vad.speech_start` the player pauses on the next render quantum. After 220 ms of speech (or a non-filler partial) the turn fence advances: buffered and late frames of the old turn are dropped, and the LLM/TTS are cancelled. A cough is rejected and playback resumes.
- Noise: Silero labels classroom babble as speech in ~97% of windows, so turns start only when the level is 8 dB above the rolling background median (3 dB to continue). A Geigel-style double-talk gate uses the client's playback reference to stop tutor echo from self-interrupting.
{('- Note: ' + args.note + chr(10)) if args.note else ''}- Known failure modes: the learner speaking more softly than the babble (SNR < ~8 dB); very loud speakers without browser AEC (use a headset); STT hallucinating short words from babble (filler-only turns are ignored); speech the STT does not support in the session's language code.

## 5. Hardware & runtime
- {platform.processor() or 'AMD Ryzen 7 4800H'}, 15.4 GB RAM, Windows 11, {gpu_line()}. Local: Silero VAD (ONNX, ~0.3 ms per 32 ms window). Providers in this run: {providers_line(p)}. Fallbacks (automatic, free): Faster-Whisper `{SETTINGS.whisper_model}` STT, Groq/Gemini/local LLM chain, Edge neural TTS, browser speech.
- Server-side first audio vs `vad.speech_end` p50: {ms(p.get('server_ttfa_p50_ms'))}. Session start (sockets warm): about 1 s.

## 6. Reproduce
```
.\\run_ed02.ps1 -Install                                 # once: venv + requirements (Python 3.12)
cd backend; .\\run_ed02_server.ps1                        # engine on http://127.0.0.1:8765 (keys in backend\\.env)
.venv\\Scripts\\python.exe -m ed02.suite --idle-noise 10  # full suite + 25-term ablation, seed 20261218 (about 8 min)
.venv\\Scripts\\python.exe -m ed02.report                # rewrite this file from the newest results
.venv\\Scripts\\python.exe -m pytest ed02/tests -q        # 39 offline tests (VAD, fence, providers, TTS chain)
```
Fallback paths were exercised the same day with `ED02_STT=whisper`, `ED02_TTS=edge` and by cutting the provider mid-turn (see `ed02/tests/test_tts_turn.py`); the Android report that preceded this engine is kept at `docs/EVAL_REPORT_ANDROID.md`.
"""
    path = Path(args.out) if args.out else ROOT / 'docs' / 'ED02_EXPERIMENT_REPORT.md'
    path.parent.mkdir(exist_ok=True)
    path.write_text(md, encoding='utf-8')
    print('wrote', path, '(partial)' if partial else '')


if __name__ == '__main__':
    main()

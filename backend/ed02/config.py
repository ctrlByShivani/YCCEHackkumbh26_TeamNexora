"""Static configuration for the ED-02 voice engine. Every tunable lives here."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PKG_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / '.env')

SAMPLE_RATE = 16000          # mic, VAD, STT and TTS all run at 16 kHz mono PCM16
FRAME_SAMPLES = 320          # 20 ms uplink frames
VAD_WINDOW = 512             # Silero v5 window at 16 kHz (32 ms)
DOWNLINK_CHUNK = 1600        # 100 ms downlink audio packets (fine-grained cut/hold)

# Session languages offered in the UI. STT runs with one fixed language code per
# session (codemix mode); `hi-IN` also transcribes Marathi code-mix correctly
# (probe_protocol.py), and the reply language follows the detected question language.
LANGUAGES = {
    'hi-IN': 'Hindi',
    'mr-IN': 'Marathi',
    'ta-IN': 'Tamil',
    'te-IN': 'Telugu',
    'kn-IN': 'Kannada',
    'en-IN': 'English',
}
# bulbul:v4-flash speakers per reply language (validated against the provider catalogue).
TTS_SPEAKERS = {
    'hi-IN': 'shubh_enhi_companion',
    'mr-IN': 'nilesh_mr_conversation',
    'ta-IN': 'vijay_ta_narration',
    'te-IN': 'tarun_te_narration',
    'kn-IN': 'chetan_kn_conversation',
    'en-IN': 'shubh_en_narration',
}


@dataclass
class VADConfig:
    start_threshold: float = 0.55        # Silero probability to count a window as speech
    end_threshold: float = 0.35          # below this a window counts as silence
    start_windows: int = 2               # 2 x 32 ms consecutive speech windows -> speech_start
    barge_start_windows: int = 3         # stricter while the tutor is audible
    soft_end_ms: int = 200               # close the STT segment early (finalise transcript)
    hard_end_ms: int = 450               # vad.speech_end: the learner's turn is over
    hard_end_incomplete_ms: int = 900    # longer hang-over when the partial ends mid-phrase
    hard_end_question_ms: int = 380      # shorter when the partial ends with a question mark
    barge_confirm_ms: int = 220          # speech needed to turn a pause into a cut
    noise_gate_db: float = 8.0           # to START: window RMS over the background median (dB)
    continue_gate_db: float = 3.0        # to STAY in speech (hysteresis)
    echo_margin: float = 2.5             # double-talk: mic must beat learned echo x margin (~8 dB)
    preroll_ms: int = 320                # audio before speech_start that is sent to STT


# Edge neural voices (free, no key) used when Sarvam TTS is unavailable.
EDGE_VOICES = {
    'hi-IN': 'hi-IN-MadhurNeural',
    'mr-IN': 'mr-IN-ManoharNeural',
    'ta-IN': 'ta-IN-ValluvarNeural',
    'te-IN': 'te-IN-MohanNeural',
    'kn-IN': 'kn-IN-GaganNeural',
    'en-IN': 'en-IN-PrabhatNeural',
}
WHISPER_LANG = {'hi-IN': 'hi', 'mr-IN': 'mr', 'ta-IN': 'ta', 'te-IN': 'te', 'kn-IN': 'kn', 'en-IN': 'en'}


def _env(name: str, default: str = '') -> str:
    return os.environ.get(name, default).strip()


@dataclass
class LLMEndpoint:
    """One OpenAI-compatible streaming chat endpoint. `models[0]` answers, `models[1:]` are
    tried when it errors; `card_model` makes the visual companion card (cheap and fast)."""
    name: str
    url: str
    headers: dict
    models: list[str]
    card_model: str
    extra_body: dict = field(default_factory=dict)
    hedge: bool = False          # race a duplicate request when the first token is late (paid tiers only)
    free: bool = True


@dataclass
class Settings:
    api_key: str = field(default_factory=lambda: _env('SARVAM_API_KEY'))
    # provider selection: auto = the best configured provider with automatic fallback
    stt_provider: str = field(default_factory=lambda: _env('ED02_STT', 'auto'))      # auto|sarvam|whisper
    llm_provider: str = field(default_factory=lambda: _env('ED02_LLM', 'auto'))      # auto|sarvam|groq|gemini|local
    tts_provider: str = field(default_factory=lambda: _env('ED02_TTS', 'auto'))      # auto|sarvam|edge|browser
    stt_model: str = 'saaras:v4'
    stt_mode: str = 'codemix'
    stt_stream_type: str = 'fast'
    whisper_model: str = field(default_factory=lambda: _env('ED02_WHISPER_MODEL', 'small'))
    whisper_device: str = field(default_factory=lambda: _env('ED02_WHISPER_DEVICE', 'auto'))  # auto|cuda|cpu
    llm_model: str = field(default_factory=lambda: _env('ED02_LLM_MODEL', 'sarvam-105b'))
    llm_fallback_model: str = 'gemma4'
    llm_url: str = 'https://api.sarvam.ai/v2/chat/completions'
    llm_hedge_ms: int = 450              # launch a duplicate request if no token by then
    llm_max_tokens: int = 220
    llm_temperature: float = 0.2
    card_model: str = field(default_factory=lambda: _env('ED02_CARD_MODEL', 'gemma4'))
    groq_api_key: str = field(default_factory=lambda: _env('GROQ_API_KEY'))
    # Groq catalogue as of Dec 2026: qwen3.8-27b answers in ~0.6 s with good Hindi/Marathi; gpt-oss-20b is the spare
    groq_model: str = field(default_factory=lambda: _env('GROQ_MODEL', 'qwen/qwen3.8-27b'))
    groq_fast_model: str = field(default_factory=lambda: _env('GROQ_FAST_MODEL', 'openai/gpt-oss-20b'))
    groq_stt_model: str = field(default_factory=lambda: _env('GROQ_STT_MODEL', 'whisper-large-v3-turbo'))
    gemini_api_key: str = field(default_factory=lambda: _env('GEMINI_API_KEY'))
    # Gemini catalogue as of Dec 2026: 3.1-flash-lite answers in ~0.8 s with reasoning off; 2.5-flash-lite is retired
    gemini_model: str = field(default_factory=lambda: _env('GEMINI_MODEL', 'gemini-3.1-flash-lite'))
    gemini_fast_model: str = field(default_factory=lambda: _env('GEMINI_FAST_MODEL', 'gemini-3.5-flash-lite'))
    gemini_stt_model: str = field(default_factory=lambda: _env('GEMINI_STT_MODEL', 'gemini-3.1-flash-lite'))
    local_llm_url: str = field(default_factory=lambda: _env('ED02_LOCAL_LLM_URL'))   # e.g. http://127.0.0.1:1234/v1
    local_llm_model: str = field(default_factory=lambda: _env('ED02_LOCAL_LLM_MODEL', 'local'))
    tts_model: str = 'bulbul:v4-flash'
    tts_pace: float = 1.08
    tts_pool_size: int = 2
    edge_rate: str = '+8%'
    seed: int = 20261218
    vad: VADConfig = field(default_factory=VADConfig)
    host: str = field(default_factory=lambda: _env('ED02_HOST', '127.0.0.1'))
    port: int = field(default_factory=lambda: int(_env('ED02_PORT', '8765')))
    runs_dir: Path = PKG_DIR / 'runs'

    # -- derived -------------------------------------------------------------------
    def llm_endpoints(self) -> list[LLMEndpoint]:
        """Ordered chain. The first configured endpoint answers; the next one takes over on
        error (HTTP failure, exhausted credits, timeout). `ED02_LLM` pins the first one."""
        chain: list[LLMEndpoint] = []
        if self.api_key:
            chain.append(LLMEndpoint('sarvam', self.llm_url, {'api-subscription-key': self.api_key},
                                     [self.llm_model, self.llm_fallback_model], self.card_model,
                                     {'reasoning_effort': 'none'}, free=False))
        if self.groq_api_key:
            chain.append(LLMEndpoint('groq', 'https://api.groq.com/openai/v1/chat/completions',
                                     {'Authorization': f'Bearer {self.groq_api_key}'},
                                     [self.groq_model, self.groq_fast_model], self.groq_model))
        if self.gemini_api_key:
            chain.append(LLMEndpoint('gemini', 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions',
                                     {'Authorization': f'Bearer {self.gemini_api_key}'},
                                     [self.gemini_model, self.gemini_fast_model], self.gemini_model,
                                     {'reasoning_effort': 'none'}))
        if self.local_llm_url:
            chain.append(LLMEndpoint('local', self.local_llm_url.rstrip('/') + '/chat/completions', {},
                                     [self.local_llm_model], self.local_llm_model))
        if self.llm_provider != 'auto':
            chain.sort(key=lambda e: 0 if e.name == self.llm_provider else 1)
        return chain

    def stt_chain(self) -> list[str]:
        """Ordered STT tiers: Sarvam realtime (partials + keyterm acks), Groq-hosted Whisper
        large-v3-turbo (free, 100 requests/day, final-only), Gemini flash-lite transcription
        (free, accurate on code-mix, ~2 s), local Faster-Whisper (offline, unlimited).
        `ED02_STT` pins the first tier; everything after it stays as fallback."""
        chain = []
        if self.api_key:
            chain.append('sarvam')
        if self.groq_api_key:
            chain.append('groq')
        if self.gemini_api_key:
            chain.append('gemini')
        chain.append('whisper')
        if self.stt_provider in chain and self.stt_provider != 'auto':
            i = chain.index(self.stt_provider)
            chain = chain[i:]
        return chain

    def stt_choice(self) -> str:
        return self.stt_chain()[0]

    def tts_choice(self) -> str:
        if self.tts_provider in ('edge', 'browser'):
            return self.tts_provider
        return 'sarvam' if self.api_key else 'edge'


SETTINGS = Settings()

"""Shared low-latency classroom endpointing configuration, prewarmed per process."""
import threading
from livekit.plugins import silero

PROFILES={
    'classroom':dict(min_speech_duration=.10,min_silence_duration=.32,prefix_padding_duration=.3,activation_threshold=.60,deactivation_threshold=.35),
    'legacy':dict(min_speech_duration=.08,min_silence_duration=.3,prefix_padding_duration=.3,activation_threshold=.55),
}
_models={}
_lock=threading.Lock()

def load_voice_vad(profile='classroom'):
    with _lock:
        if profile not in _models:_models[profile]=silero.VAD.load(**PROFILES[profile])
        return _models[profile]

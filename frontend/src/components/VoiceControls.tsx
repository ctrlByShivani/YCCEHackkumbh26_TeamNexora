import { useState, type FormEvent } from 'react';
import {
  Hand,
  Mic,
  MicOff,
  Phone,
  PhoneOff,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type { SessionSettings, TutorState } from '../types/tutor';

interface VoiceControlsProps {
  state: TutorState;
  isSessionActive: boolean;
  isMuted: boolean;
  settings: SessionSettings;
  voiceLockEnrolled: boolean;
  isDark: boolean;
  onStart: () => void;
  onEnd: () => void;
  onToggleMute: () => void;
  onInterrupt: () => void;
  onReset: () => void;
  onToggleNoiseCancellation: () => void;
  onToggleVoiceLock: () => void;
  onSendText: (text: string) => void;
  onOpenVoiceLockEnroll: () => void;
}

export function VoiceControls({
  state,
  isSessionActive,
  isMuted,
  settings,
  voiceLockEnrolled,
  isDark,
  onStart,
  onEnd,
  onToggleMute,
  onInterrupt,
  onReset,
  onToggleNoiseCancellation,
  onToggleVoiceLock,
  onSendText,
  onOpenVoiceLockEnroll,
}: VoiceControlsProps) {
  const [textInput, setTextInput] = useState('');

  const canInterrupt =
    isSessionActive && (state === 'SPEAKING' || state === 'PROCESSING');
  const localTextOnly = settings.providerMode === 'ollama-only';

  const handleSubmitText = (e: FormEvent) => {
    e.preventDefault();
    const clean = textInput.trim();
    if (!clean) return;
    onSendText(clean);
    setTextInput('');
  };

  const chipBase = isDark
    ? 'border-zinc-800 bg-zinc-900/70 text-zinc-300 hover:bg-zinc-800'
    : 'border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50';

  const chipActive = isDark
    ? 'border-indigo-500/50 bg-indigo-500/15 text-indigo-300'
    : 'border-indigo-300 bg-indigo-50 text-indigo-700';

  return (
    <div className="flex flex-col items-center gap-4 w-full max-w-2xl mx-auto">
      {/* Primary action row */}
      <div className="flex flex-wrap items-center justify-center gap-2.5 sm:gap-3">
        {!isSessionActive ? (
          <button
            type="button"
            onClick={onStart}
            disabled={state === 'CONNECTING'}
            className="inline-flex items-center gap-2.5 rounded-full bg-indigo-600 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-600/25 transition hover:bg-indigo-500 active:scale-[0.98] disabled:opacity-60 cursor-pointer"
          >
            <Phone className="h-4 w-4" />
            <span>{state === 'CONNECTING' ? 'Connecting...' : 'Start Conversation'}</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={onEnd}
            className="inline-flex items-center gap-2 rounded-full bg-rose-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-rose-600/20 transition hover:bg-rose-500 active:scale-[0.98] cursor-pointer"
          >
            <PhoneOff className="h-4 w-4" />
            <span>End Session</span>
          </button>
        )}

        <button
          type="button"
          onClick={onToggleMute}
          disabled={!isSessionActive}
          aria-label={isMuted ? 'Unmute Microphone' : 'Mute Microphone'}
          className={`inline-flex items-center gap-2 rounded-full border px-4 py-3 text-sm font-medium transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
            isMuted
              ? 'border-amber-500/50 bg-amber-500/15 text-amber-400'
              : isDark
                ? 'border-zinc-700 bg-zinc-900 text-zinc-100 hover:bg-zinc-800'
                : 'border-zinc-300 bg-white text-zinc-800 hover:bg-zinc-100'
          }`}
        >
          {isMuted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          <span>{isMuted ? 'Unmute' : 'Mute'}</span>
        </button>

        <button
          type="button"
          onClick={onInterrupt}
          disabled={!canInterrupt}
          aria-label="Interrupt Tutor"
          className={`inline-flex items-center gap-2 rounded-full border px-4 py-3 text-sm font-medium transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
            canInterrupt
              ? 'border-indigo-400 bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600/30'
              : isDark
                ? 'border-zinc-800 bg-zinc-900 text-zinc-400'
                : 'border-zinc-200 bg-zinc-100 text-zinc-500'
          }`}
        >
          <Hand className="h-4 w-4" />
          <span>Interrupt</span>
        </button>

        <button
          type="button"
          onClick={onReset}
          aria-label="Reset Conversation"
          className={`inline-flex items-center gap-2 rounded-full border px-4 py-3 text-sm font-medium transition cursor-pointer ${
            isDark
              ? 'border-zinc-800 bg-zinc-900 text-zinc-300 hover:bg-zinc-800'
              : 'border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-100'
          }`}
        >
          <RotateCcw className="h-4 w-4" />
          <span>Reset</span>
        </button>
      </div>

      {/* Audio intelligence quick toggle chips */}
      <div className="flex flex-wrap items-center justify-center gap-2">
        <button
          type="button"
          onClick={onToggleNoiseCancellation}
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
            settings.noiseCancellation ? chipActive : chipBase
          }`}
        >
          <Sparkles className="h-3.5 w-3.5" />
          <span>Noise Cancellation: {settings.noiseCancellation ? 'ON' : 'OFF'}</span>
        </button>

        <button
          type="button"
          onClick={() => {
            if (!voiceLockEnrolled && !settings.voiceLockEnabled) {
              onOpenVoiceLockEnroll();
            } else {
              onToggleVoiceLock();
            }
          }}
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition cursor-pointer ${
            settings.voiceLockEnabled ? chipActive : chipBase
          }`}
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          <span>
            Voice Lock: {settings.voiceLockEnabled ? (voiceLockEnrolled ? 'ON' : 'Needs Profile') : 'OFF'}
          </span>
        </button>
      </div>

      {localTextOnly && (
        <p className="text-center text-xs text-amber-300/80">
          Local voice mode transcribes on this device with Whisper tiny. Its model downloads on first use; microphone audio stays in your browser.
        </p>
      )}

      {/* Typed turns are supported by every provider. */}
      <form onSubmit={handleSubmitText} className="flex w-full items-center gap-2">
        <input
          type="text"
          value={textInput}
          onChange={(e) => setTextInput(e.target.value)}
          placeholder="Type a question (e.g., What is photosynthesis?)..."
          className={`flex-1 rounded-xl border px-3.5 py-2.5 text-sm outline-none transition ${
            isDark
              ? 'border-zinc-800 bg-zinc-900/90 text-zinc-100 placeholder:text-zinc-500 focus:border-indigo-500'
              : 'border-zinc-200 bg-white text-zinc-900 placeholder:text-zinc-400 focus:border-indigo-500'
          }`}
        />
        <button
          type="submit"
          disabled={!textInput.trim()}
          aria-label="Send text question"
          className="inline-flex items-center justify-center rounded-xl bg-indigo-600 px-3.5 py-2.5 text-white transition hover:bg-indigo-500 disabled:opacity-40 cursor-pointer"
        >
          <Send className="h-4 w-4" />
        </button>
      </form>
    </div>
  );
}

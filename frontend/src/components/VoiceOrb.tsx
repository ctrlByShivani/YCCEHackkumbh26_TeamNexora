import { motion } from 'framer-motion';
import type { TutorState } from '../types/tutor';

interface VoiceOrbProps {
  state: TutorState;
  micRms: number;
  outputRms: number;
  vadProbability: number;
  isDark: boolean;
}

const STATE_LABELS: Record<TutorState, string> = {
  IDLE: 'Ready to teach',
  CONNECTING: 'Connecting live voice...',
  LISTENING: 'Listening to you',
  PROCESSING: 'Thinking...',
  SPEAKING: 'Tutor speaking',
  INTERRUPTED: 'Interrupted — listening',
  RECONNECTING: 'Reconnecting session...',
  SWITCHING_PROVIDER: 'Switching AI engine...',
  MUTED: 'Microphone muted',
  RATE_LIMITED: 'Free-tier limit reached',
  ERROR: 'Connection error',
  DISCONNECTED: 'Disconnected',
};

function getOrbPalette(state: TutorState, isDark: boolean) {
  switch (state) {
    case 'LISTENING':
    case 'INTERRUPTED':
      return {
        core: 'from-sky-500 to-indigo-600',
        glow: 'rgba(56, 189, 248, 0.35)',
        ring: 'border-sky-400/50',
        badge: isDark ? 'bg-sky-500/15 text-sky-300 border-sky-500/30' : 'bg-sky-50 text-sky-700 border-sky-200',
      };
    case 'PROCESSING':
    case 'CONNECTING':
    case 'RECONNECTING':
    case 'SWITCHING_PROVIDER':
      return {
        core: 'from-violet-500 to-indigo-600',
        glow: 'rgba(139, 92, 246, 0.35)',
        ring: 'border-violet-400/50',
        badge: isDark ? 'bg-violet-500/15 text-violet-300 border-violet-500/30' : 'bg-violet-50 text-violet-700 border-violet-200',
      };
    case 'SPEAKING':
      return {
        core: 'from-emerald-500 to-indigo-600',
        glow: 'rgba(16, 185, 129, 0.35)',
        ring: 'border-emerald-400/50',
        badge: isDark ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' : 'bg-emerald-50 text-emerald-700 border-emerald-200',
      };
    case 'MUTED':
      return {
        core: 'from-amber-500/70 to-zinc-600',
        glow: 'rgba(245, 158, 11, 0.18)',
        ring: 'border-amber-400/30',
        badge: isDark ? 'bg-amber-500/15 text-amber-300 border-amber-500/30' : 'bg-amber-50 text-amber-700 border-amber-200',
      };
    case 'ERROR':
    case 'RATE_LIMITED':
      return {
        core: 'from-rose-500 to-red-700',
        glow: 'rgba(244, 63, 94, 0.35)',
        ring: 'border-rose-400/50',
        badge: isDark ? 'bg-rose-500/15 text-rose-300 border-rose-500/30' : 'bg-rose-50 text-rose-700 border-rose-200',
      };
    case 'DISCONNECTED':
    case 'IDLE':
    default:
      return {
        core: isDark ? 'from-zinc-700 to-zinc-900' : 'from-zinc-300 to-zinc-500',
        glow: isDark ? 'rgba(99, 102, 241, 0.16)' : 'rgba(99, 102, 241, 0.12)',
        ring: isDark ? 'border-zinc-700' : 'border-zinc-300',
        badge: isDark ? 'bg-zinc-800 text-zinc-300 border-zinc-700' : 'bg-zinc-100 text-zinc-700 border-zinc-200',
      };
  }
}

export function VoiceOrb({ state, micRms, outputRms, vadProbability, isDark }: VoiceOrbProps) {
  const palette = getOrbPalette(state, isDark);
  // Real audio amplitude mapping (0..1) — no fake random waveforms
  const activeLevel =
    state === 'SPEAKING'
      ? Math.min(1, outputRms * 5.2)
      : state === 'LISTENING' || state === 'INTERRUPTED'
        ? Math.min(1, Math.max(micRms * 8.0, vadProbability * 0.55))
        : 0;

  const coreScale = 1 + activeLevel * 0.18;
  const ringScale = 1.15 + activeLevel * 0.34;

  // Deterministic 16-bar radial energy ring strictly shaped by measured level + fixed cosine envelope
  const bars = 16;

  return (
    <div className="flex flex-col items-center justify-center py-4 select-none">
      <div className="relative flex h-56 w-56 sm:h-64 sm:w-64 items-center justify-center">
        {/* Outer reactive acoustic halo */}
        <motion.div
          animate={{
            scale: ringScale,
            opacity: state === 'IDLE' || state === 'DISCONNECTED' ? 0.25 : 0.45 + activeLevel * 0.45,
          }}
          transition={{ type: 'spring', stiffness: 260, damping: 22 }}
          className={`absolute inset-4 rounded-full border-2 ${palette.ring}`}
          style={{
            boxShadow: `0 0 ${32 + Math.round(activeLevel * 44)}px ${palette.glow}`,
          }}
        />

        {/* Processing subtle orbital spin */}
        {(state === 'PROCESSING' || state === 'CONNECTING' || state === 'RECONNECTING' || state === 'SWITCHING_PROVIDER') && (
          <motion.div
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 2.2, ease: 'linear' }}
            className="absolute inset-2 rounded-full border-2 border-transparent border-t-indigo-400 border-r-violet-400/70"
          />
        )}

        {/* Deterministic radial audio meter bars */}
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
          {Array.from({ length: bars }).map((_, idx) => {
            const angle = (idx / bars) * 360;
            const harmonic = 0.65 + 0.35 * Math.cos((idx / bars) * Math.PI * 4);
            const barHeight =
              activeLevel > 0.01 ? 8 + activeLevel * 22 * harmonic : 4;
            return (
              <div
                key={idx}
                className="absolute h-full w-1 flex items-start justify-center"
                style={{ transform: `rotate(${angle}deg)` }}
              >
                <div
                  className={`w-1 rounded-full transition-all duration-75 ${
                    state === 'SPEAKING'
                      ? 'bg-emerald-400/80'
                      : state === 'LISTENING' || state === 'INTERRUPTED'
                        ? 'bg-sky-400/80'
                        : isDark
                          ? 'bg-zinc-700/40'
                          : 'bg-zinc-300/60'
                  }`}
                  style={{ height: `${barHeight}px` }}
                />
              </div>
            );
          })}
        </div>

        {/* Core interactive orb */}
        <motion.div
          animate={{ scale: coreScale }}
          transition={{ type: 'spring', stiffness: 320, damping: 24 }}
          className={`relative z-10 flex h-36 w-36 sm:h-40 sm:w-40 items-center justify-center rounded-full bg-gradient-to-br ${palette.core} shadow-2xl`}
        >
          <div className="absolute inset-1 rounded-full bg-gradient-to-tr from-white/15 to-transparent" />
          <div className="text-center px-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-white/80">
              {state === 'SPEAKING'
                ? 'Speaking'
                : state === 'LISTENING'
                  ? 'Listening'
                  : state === 'PROCESSING'
                    ? 'Thinking'
                    : state === 'MUTED'
                      ? 'Muted'
                      : state}
            </div>
            {activeLevel > 0.02 && (
              <div className="mt-1 text-[11px] font-mono text-white/75">
                {state === 'SPEAKING'
                  ? `OUT ${(outputRms * 100).toFixed(1)}%`
                  : `VAD ${(vadProbability * 100).toFixed(0)}%`}
              </div>
            )}
          </div>
        </motion.div>
      </div>

      {/* State status pill */}
      <div
        className={`mt-2 inline-flex items-center gap-2 rounded-full border px-3.5 py-1 text-xs font-medium ${palette.badge}`}
      >
        <span
          className={`h-2 w-2 rounded-full ${
            state === 'SPEAKING'
              ? 'bg-emerald-400 animate-pulse'
              : state === 'LISTENING' || state === 'INTERRUPTED'
                ? 'bg-sky-400 animate-pulse'
                : state === 'PROCESSING'
                  ? 'bg-violet-400 animate-pulse'
                  : state === 'ERROR' || state === 'RATE_LIMITED'
                    ? 'bg-rose-400'
                    : 'bg-zinc-400'
          }`}
        />
        <span>{STATE_LABELS[state]}</span>
      </div>
    </div>
  );
}

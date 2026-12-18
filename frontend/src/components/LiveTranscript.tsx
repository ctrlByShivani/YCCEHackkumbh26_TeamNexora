import { useEffect, useRef } from 'react';
import { Bot, CheckCircle2, Scissors, User } from 'lucide-react';
import type { TranscriptEntry } from '../types/tutor';

interface LiveTranscriptProps {
  entries: TranscriptEntry[];
  isDark: boolean;
}

export function LiveTranscript({ entries, isDark }: LiveTranscriptProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [entries]);

  return (
    <div
      className={`flex h-full flex-col rounded-2xl border p-4 transition-colors ${
        isDark ? 'border-zinc-800 bg-zinc-900/60' : 'border-zinc-200 bg-white shadow-sm'
      }`}
    >
      <div className="mb-3 flex items-center justify-between">
        <h2
          className={`text-xs font-semibold uppercase tracking-wider ${
            isDark ? 'text-zinc-400' : 'text-zinc-500'
          }`}
        >
          Live Transcript
        </h2>
        <span className={`text-xs ${isDark ? 'text-zinc-500' : 'text-zinc-400'}`}>
          {entries.length} {entries.length === 1 ? 'event' : 'events'}
        </span>
      </div>

      <div
        ref={scrollRef}
        className="flex-1 min-h-56 max-h-[460px] space-y-3 overflow-y-auto pr-1"
      >
        {entries.length === 0 ? (
          <div
            className={`flex h-36 flex-col items-center justify-center text-center text-sm ${
              isDark ? 'text-zinc-500' : 'text-zinc-400'
            }`}
          >
            <p>Press Start Conversation and ask any question out loud.</p>
            <p className="mt-1 text-xs">
              Interrupt naturally anytime while the tutor is speaking.
            </p>
          </div>
        ) : (
          entries.map((item) => {
            if (item.role === 'system') {
              return (
                <div
                  key={item.id}
                  className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs ${
                    isDark
                      ? 'bg-zinc-800/70 text-zinc-400'
                      : 'bg-zinc-100 text-zinc-600'
                  }`}
                >
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
                  <span className="flex-1">{item.text}</span>
                  {item.toolNote && (
                    <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-[10px] font-medium text-indigo-400">
                      {item.toolNote}
                    </span>
                  )}
                </div>
              );
            }

            const isStudent = item.role === 'student';
            return (
              <div
                key={item.id}
                className={`flex gap-3 ${isStudent ? 'justify-end' : 'justify-start'}`}
              >
                {!isStudent && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-600/20 text-indigo-400">
                    <Bot className="h-4 w-4" />
                  </div>
                )}

                <div
                  className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                    isStudent
                      ? 'bg-indigo-600 text-white'
                      : isDark
                        ? 'bg-zinc-800/90 text-zinc-100'
                        : 'bg-zinc-100 text-zinc-900'
                  }`}
                >
                  <div className="whitespace-pre-wrap break-words">{item.text}</div>

                  <div className="mt-1 flex items-center gap-2 text-[11px] opacity-70">
                    <span>{isStudent ? 'You' : 'Tutor AI'}</span>
                    {!item.isFinal && (
                      <span className="inline-flex items-center gap-1 italic">
                        • streaming...
                      </span>
                    )}
                    {item.interrupted && (
                      <span className="inline-flex items-center gap-1 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                        <Scissors className="h-2.5 w-2.5" />
                        Interrupted
                      </span>
                    )}
                  </div>
                </div>

                {isStudent && (
                  <div
                    className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${
                      isDark ? 'bg-zinc-800 text-zinc-300' : 'bg-zinc-200 text-zinc-700'
                    }`}
                  >
                    <User className="h-4 w-4" />
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

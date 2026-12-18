import React, { useEffect, useRef, useState } from 'react';
import { ArrowDown } from 'lucide-react';
import type { TranscriptEntry } from '../../types/domain';

interface TranscriptPaneProps {
  entries: TranscriptEntry[];
  dark?: boolean;
}

function formatTime(tsMs: number): string {
  const d = new Date(tsMs);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export const TranscriptPane: React.FC<TranscriptPaneProps> = ({ entries, dark = false }) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [autoScroll, setAutoScroll] = useState(true);

  // Never display unspoken cancelled tutor speech as delivered content
  const visibleEntries = entries.filter(
    (entry) => !(entry.speaker === 'tutor' && entry.cancelled),
  );

  useEffect(() => {
    if (!autoScroll || !containerRef.current) return;
    containerRef.current.scrollTop = containerRef.current.scrollHeight;
  }, [visibleEntries.length, autoScroll]);

  const handleScroll = () => {
    const el = containerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setAutoScroll(distanceFromBottom < 36);
  };

  return (
    <div className="relative flex h-full flex-col">
      <div
        ref={containerRef}
        onScroll={handleScroll}
        aria-live="polite"
        aria-label="Live conversation transcript"
        className="flex-1 space-y-3 overflow-y-auto pr-1"
      >
        {visibleEntries.length === 0 ? (
          <p className={`text-xs ${dark ? 'text-[#DED7C9]' : 'text-[#695D52]'}`}>
            Live partial and final transcripts will stream here as you speak.
          </p>
        ) : (
          visibleEntries.map((item) => {
            const isStudent = item.speaker === 'student';
            return (
              <div
                key={item.id}
                className={`rounded-2xl border p-3 ${
                  isStudent
                    ? dark
                      ? 'border-[#19794B]/40 bg-[#19794B]/15'
                      : 'border-[#19794B]/25 bg-[#19794B]/10'
                    : dark
                      ? 'border-[#695D52] bg-[#261B15]'
                      : 'border-[#DED7C9] bg-[#FFFCF5]'
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-[11px] font-bold uppercase tracking-wider">
                  <span className={isStudent ? 'text-[#19794B]' : 'text-[#B43E16]'}>
                    {isStudent ? 'You' : 'Anuvad Tutor'}
                    {!item.isFinal && ' · partial'}
                  </span>
                  <span className={dark ? 'text-[#DED7C9]' : 'text-[#695D52]'}>
                    {formatTime(item.timestampMs)}
                  </span>
                </div>
                <p
                  className={`mt-1 text-sm leading-relaxed ${
                    !item.isFinal ? 'italic opacity-80' : ''
                  } ${dark ? 'text-[#FFFCF5]' : 'text-[#302218]'}`}
                  style={{ fontFamily: 'var(--font-devanagari)' }}
                >
                  {item.text}
                </p>
              </div>
            );
          })
        )}
      </div>

      {!autoScroll && (
        <button
          type="button"
          onClick={() => {
            setAutoScroll(true);
            if (containerRef.current) {
              containerRef.current.scrollTop = containerRef.current.scrollHeight;
            }
          }}
          className="absolute right-2 bottom-2 inline-flex min-h-9 items-center gap-1 rounded-full bg-[#33251D] px-3 py-1 text-xs font-semibold text-[#FFFCF5] shadow cursor-pointer"
        >
          <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Jump to latest</span>
        </button>
      )}
    </div>
  );
};

import React from 'react';

interface AnuvadLogoProps {
  compact?: boolean;
  dark?: boolean;
}

export const AnuvadLogo: React.FC<AnuvadLogoProps> = ({ compact = false, dark = false }) => {
  const ink = dark ? '#FFFCF5' : '#302218';
  const muted = dark ? '#DED7C9' : '#695D52';
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg
        width="38"
        height="38"
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect width="64" height="64" rx="18" fill={dark ? '#B43E16' : '#33251D'} />
        <path
          d="M17 47L28.5 17H35.5L47 47H39.8L37.4 39.8H26.6L24.2 47H17ZM28.7 33.8H35.3L32 23.8L28.7 33.8Z"
          fill="#FFFCF5"
        />
        <path
          d="M9.5 32.5C13.5 26 17.5 39 21.5 32.5M42.5 32.5C46.5 26 50.5 39 54.5 32.5"
          stroke={dark ? '#F8CF35' : '#F36B32'}
          strokeWidth="3.4"
          strokeLinecap="round"
        />
      </svg>
      {!compact && (
        <span className="flex flex-col leading-none">
          <span
            className="font-editorial text-xl font-bold tracking-tight"
            style={{ color: ink }}
          >
            Anuvad<span className="text-[#F36B32]">.</span>AI
          </span>
          <span
            className="text-[11px] font-semibold tracking-wide"
            style={{ color: muted, fontFamily: 'var(--font-devanagari)' }}
          >
            अनुवाद AI
          </span>
        </span>
      )}
    </span>
  );
};

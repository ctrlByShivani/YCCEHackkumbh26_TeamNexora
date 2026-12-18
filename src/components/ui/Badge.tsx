import React from 'react';
import { cn } from '../../lib/cn';

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: 'neutral' | 'orange' | 'green' | 'yellow' | 'sky' | 'brown' | 'danger';
}

const TONE_MAP: Record<NonNullable<BadgeProps['tone']>, string> = {
  neutral: 'bg-[#FFFCF5] text-[#302218] border-[#DED7C9]',
  orange: 'bg-[#F36B32]/15 text-[#9C3512] border-[#F36B32]/40',
  green: 'bg-[#19794B]/14 text-[#115936] border-[#19794B]/35',
  yellow: 'bg-[#F8CF35]/35 text-[#302218] border-[#D4AC18]',
  sky: 'bg-[#3999D1]/16 text-[#134D70] border-[#3999D1]/40',
  brown: 'bg-[#33251D] text-[#FFFCF5] border-[#33251D]',
  danger: 'bg-[#9E2A2B]/14 text-[#7F2021] border-[#9E2A2B]/35',
};

export const Badge: React.FC<BadgeProps> = ({
  tone = 'neutral',
  className,
  children,
  ...props
}) => (
  <span
    className={cn(
      'inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold leading-tight',
      TONE_MAP[tone],
      className,
    )}
    {...props}
  >
    {children}
  </span>
);

import React from 'react';

interface DoodleProps {
  className?: string;
}

export const AtomDoodle: React.FC<DoodleProps> = ({ className = 'w-12 h-12' }) => (
  <svg viewBox="0 0 64 64" fill="none" aria-hidden="true" className={className}>
    <ellipse cx="32" cy="32" rx="24" ry="9" transform="rotate(28 32 32)" stroke="#302218" strokeWidth="2.3" strokeLinecap="round" />
    <ellipse cx="32" cy="32" rx="24" ry="9" transform="rotate(-28 32 32)" stroke="#19794B" strokeWidth="2.3" strokeLinecap="round" />
    <ellipse cx="32" cy="32" rx="24" ry="9" transform="rotate(90 32 32)" stroke="#B43E16" strokeWidth="2.1" strokeDasharray="4 4" strokeLinecap="round" />
    <circle cx="32" cy="32" r="4.5" fill="#F36B32" />
  </svg>
);

export const OrbitDoodle: React.FC<DoodleProps> = ({ className = 'w-12 h-12' }) => (
  <svg viewBox="0 0 64 64" fill="none" aria-hidden="true" className={className}>
    <circle cx="32" cy="32" r="18" stroke="#302218" strokeWidth="2" strokeDasharray="5 4" />
    <path d="M10 38C18 22 46 16 54 26" stroke="#3999D1" strokeWidth="2.6" strokeLinecap="round" />
    <circle cx="32" cy="32" r="6" fill="#F8CF35" stroke="#302218" strokeWidth="2" />
    <circle cx="51" cy="24" r="3.5" fill="#F36B32" />
  </svg>
);

export const WaveformDoodle: React.FC<DoodleProps> = ({ className = 'w-14 h-10' }) => (
  <svg viewBox="0 0 72 44" fill="none" aria-hidden="true" className={className}>
    <path d="M6 22V22M14 14V30M22 8V36M30 16V28M38 6V38M46 13V31M54 18V26M62 11V33" stroke="#F36B32" strokeWidth="3.5" strokeLinecap="round" />
  </svg>
);

export const PaperPlaneDoodle: React.FC<DoodleProps> = ({ className = 'w-12 h-12' }) => (
  <svg viewBox="0 0 64 64" fill="none" aria-hidden="true" className={className}>
    <path d="M54 12L10 30L28 36L54 12Z" fill="#3999D1" stroke="#302218" strokeWidth="2" strokeLinejoin="round" />
    <path d="M54 12L36 52L28 36L54 12Z" fill="#F8CF35" stroke="#302218" strokeWidth="2" strokeLinejoin="round" />
    <path d="M10 42C16 40 20 46 25 43" stroke="#FFFCF5" strokeWidth="2" strokeLinecap="round" strokeDasharray="3 4" />
  </svg>
);

export const CircuitDoodle: React.FC<DoodleProps> = ({ className = 'w-12 h-12' }) => (
  <svg viewBox="0 0 64 64" fill="none" aria-hidden="true" className={className}>
    <path d="M10 20H24L30 28H46" stroke="#302218" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M10 44H28L36 36H52" stroke="#19794B" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx="10" cy="20" r="3.5" fill="#F8CF35" stroke="#302218" strokeWidth="2" />
    <circle cx="48" cy="28" r="4" fill="#F36B32" stroke="#302218" strokeWidth="2" />
    <circle cx="52" cy="36" r="3.5" fill="#3999D1" stroke="#302218" strokeWidth="2" />
  </svg>
);

export const EquationDoodle: React.FC<DoodleProps> = ({ className = 'w-12 h-12' }) => (
  <svg viewBox="0 0 64 64" fill="none" aria-hidden="true" className={className}>
    <path d="M12 18C18 18 18 46 24 46" stroke="#B43E16" strokeWidth="2.6" strokeLinecap="round" />
    <path d="M29 22L41 38M41 22L29 38" stroke="#302218" strokeWidth="2.4" strokeLinecap="round" />
    <path d="M46 24H56M46 34H56" stroke="#19794B" strokeWidth="2.6" strokeLinecap="round" />
  </svg>
);

export const StarsDoodle: React.FC<DoodleProps> = ({ className = 'w-10 h-10' }) => (
  <svg viewBox="0 0 48 48" fill="none" aria-hidden="true" className={className}>
    <path d="M22 6L24.8 14.2L33 17L24.8 19.8L22 28L19.2 19.8L11 17L19.2 14.2L22 6Z" fill="#F8CF35" stroke="#302218" strokeWidth="1.8" strokeLinejoin="round" />
    <path d="M37 26L38.6 30.4L43 32L38.6 33.6L37 38L35.4 33.6L31 32L35.4 30.4L37 26Z" fill="#F36B32" />
  </svg>
);

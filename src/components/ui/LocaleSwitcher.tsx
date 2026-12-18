import React from 'react';
import { Globe } from 'lucide-react';
import { useAppStore } from '../../stores/appStore';
import type { SupportedLocale } from '../../types/domain';
import { localeToVoiceLanguage } from '../../lib/i18n';

const LOCALES: Array<{ id: SupportedLocale; label: string; native: string }> = [
  { id: 'en', label: 'English', native: 'EN' },
  { id: 'mr', label: 'Marathi', native: 'मराठी' },
  { id: 'hi', label: 'Hindi', native: 'हिन्दी' },
];

export const LocaleSwitcher: React.FC<{ syncVoice?: boolean }> = ({ syncVoice = false }) => {
  const locale = useAppStore((s) => s.locale);
  const setLocale = useAppStore((s) => s.setLocale);
  const setVoiceLanguage = useAppStore((s) => s.setVoiceLanguage);

  return (
    <div
      role="group"
      aria-label="Interface language"
      className="inline-flex items-center gap-1 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] p-1"
    >
      <Globe className="ml-2 h-4 w-4 text-[#695D52]" aria-hidden="true" />
      {LOCALES.map((item) => {
        const active = locale === item.id;
        return (
          <button
            key={item.id}
            type="button"
            aria-pressed={active}
            onClick={() => {
              setLocale(item.id);
              if (syncVoice) {
                setVoiceLanguage(localeToVoiceLanguage(item.id));
              }
            }}
            className={`min-h-9 rounded-xl px-2.5 py-1 text-xs font-semibold transition-colors cursor-pointer ${
              active
                ? 'bg-[#33251D] text-[#FFFCF5]'
                : 'text-[#302218] hover:bg-[#EFE9DA]'
            }`}
          >
            {item.native}
          </button>
        );
      })}
    </div>
  );
};

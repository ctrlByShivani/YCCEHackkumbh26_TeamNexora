import type { ProviderId, ProviderMode } from '../types/tutor';

export const PROVIDER_MODE_OPTIONS: ReadonlyArray<{ value: ProviderMode; label: string }> = [
  { value: 'auto', label: 'Auto (configured backend routing)' },
  { value: 'gemini-only', label: 'Gemini Live' },
  { value: 'groq-only', label: 'Groq' },
  { value: 'ollama-only', label: 'Ollama Local' },
];

const PROVIDER_LABELS: Record<ProviderId, string> = {
  gemini: 'Gemini Live',
  groq: 'Groq',
  ollama: 'Ollama Local',
};

export function getProviderLabel(provider: ProviderId): string {
  return PROVIDER_LABELS[provider];
}

export function usesLocalTts(provider: ProviderId): boolean {
  return provider === 'groq' || provider === 'ollama';
}

export function isProviderMode(value: string): value is ProviderMode {
  return PROVIDER_MODE_OPTIONS.some((option) => option.value === value);
}

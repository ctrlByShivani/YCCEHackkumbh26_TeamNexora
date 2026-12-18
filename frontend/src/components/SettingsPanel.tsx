import { ShieldCheck, Trash2, Volume2, X } from 'lucide-react';
import type {
  EducationLevel,
  LanguagePreference,
  NoiseSuppressionStrength,
  SessionSettings,
} from '../types/tutor';
import { isProviderMode, PROVIDER_MODE_OPTIONS } from '../utils/providerDisplay';

interface SettingsPanelProps {
  open: boolean;
  settings: SessionSettings;
  voiceLockEnrolling: boolean;
  voiceLockProfileMeta: {
    enrolled: boolean;
    enrolledAtIso?: string;
    sampleSeconds?: number;
  };
  isDark: boolean;
  onClose: () => void;
  onUpdate: (patch: Partial<SessionSettings>) => void;
  onEnrollVoiceLock: () => void;
  onDeleteVoiceProfile: () => void;
}

export function SettingsPanel({
  open,
  settings,
  voiceLockEnrolling,
  voiceLockProfileMeta,
  isDark,
  onClose,
  onUpdate,
  onEnrollVoiceLock,
  onDeleteVoiceProfile,
}: SettingsPanelProps) {
  if (!open) return null;

  const panelBg = isDark
    ? 'border-zinc-800 bg-zinc-950 text-zinc-100'
    : 'border-zinc-200 bg-white text-zinc-900';

  const inputStyle = isDark
    ? 'border-zinc-800 bg-zinc-900 text-zinc-100'
    : 'border-zinc-200 bg-zinc-50 text-zinc-900';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Tutor Settings"
        className={`max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border p-6 shadow-2xl ${panelBg}`}
      >
        <div className="flex items-center justify-between pb-4 border-b border-zinc-800/40">
          <div>
            <h2 className="text-lg font-semibold">Tutor & Audio Settings</h2>
            <p className={`text-xs ${isDark ? 'text-zinc-400' : 'text-zinc-500'}`}>
              Configure language, learning level, noise cancellation, Voice Lock, and AI routing
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close settings"
            className={`rounded-lg p-1.5 transition cursor-pointer ${
              isDark ? 'hover:bg-zinc-800 text-zinc-400' : 'hover:bg-zinc-100 text-zinc-500'
            }`}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-5 space-y-5">
          {/* Language & Level */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="text-xs font-medium opacity-80">Spoken Language</span>
              <select
                value={settings.language}
                onChange={(e) => onUpdate({ language: e.target.value as LanguagePreference })}
                className={`mt-1.5 w-full rounded-xl border px-3 py-2 text-sm ${inputStyle}`}
              >
                <option value="auto">Auto-detect (Recommended)</option>
                <option value="en">English</option>
                <option value="hi">Hindi (हिन्दी)</option>
                <option value="mr">Marathi (मराठी)</option>
                <option value="hinglish">Hinglish</option>
              </select>
            </label>

            <label className="block">
              <span className="text-xs font-medium opacity-80">Educational Level</span>
              <select
                value={settings.level}
                onChange={(e) => onUpdate({ level: e.target.value as EducationLevel })}
                className={`mt-1.5 w-full rounded-xl border px-3 py-2 text-sm ${inputStyle}`}
              >
                <option value="school">School (K-12)</option>
                <option value="college">College / University</option>
                <option value="general">General Learning</option>
              </select>
            </label>
          </div>

          <label className="block">
            <span className="text-xs font-medium opacity-80">Subject Focus (Optional)</span>
            <input
              type="text"
              value={settings.subject}
              onChange={(e) => onUpdate({ subject: e.target.value })}
              placeholder="e.g. Physics, Calculus, Organic Chemistry, Python..."
              className={`mt-1.5 w-full rounded-xl border px-3 py-2 text-sm ${inputStyle}`}
            />
          </label>

          {/* AI Provider Routing */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block">
              <span className="text-xs font-medium opacity-80">AI Provider Routing</span>
              <select
                value={settings.providerMode}
                onChange={(e) => {
                  if (isProviderMode(e.target.value)) {
                    onUpdate({ providerMode: e.target.value });
                  }
                }}
                className={`mt-1.5 w-full rounded-xl border px-3 py-2 text-sm ${inputStyle}`}
              >
                {PROVIDER_MODE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <span className="mt-1.5 block text-[11px] leading-relaxed opacity-65">
                Ollama Local is selected by default. It streams responses from your local model and
                uses local speech output and on-device Whisper transcription. Whisper weights
                download on first use; audio stays in your browser.
              </span>
            </label>

            <label className="block">
              <span className="flex items-center justify-between text-xs font-medium opacity-80">
                <span className="inline-flex items-center gap-1">
                  <Volume2 className="h-3.5 w-3.5" /> Fallback Speech Speed
                </span>
                <span>{settings.speechSpeed.toFixed(1)}x</span>
              </span>
              <input
                type="range"
                min="0.7"
                max="1.5"
                step="0.1"
                value={settings.speechSpeed}
                onChange={(e) => onUpdate({ speechSpeed: Number(e.target.value) })}
                className="mt-3 w-full accent-indigo-500"
              />
            </label>
          </div>

          {/* Audio Suppression & AGC */}
          <div className={`rounded-xl border p-4 space-y-3 ${inputStyle}`}>
            <div className="flex items-center justify-between">
              <div>
                <div className="text-sm font-medium">RNNoise & Adaptive Noise Gate</div>
                <div className="text-xs opacity-65">
                  Filters fans, AC, typing, and ambient background noise
                </div>
              </div>
              <input
                type="checkbox"
                checked={settings.noiseCancellation}
                onChange={(e) => onUpdate({ noiseCancellation: e.target.checked })}
                className="h-4 w-4 accent-indigo-500"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <label className="block">
                <span className="text-xs opacity-75">Suppression Strength</span>
                <select
                  value={settings.noiseStrength}
                  disabled={!settings.noiseCancellation}
                  onChange={(e) =>
                    onUpdate({ noiseStrength: e.target.value as NoiseSuppressionStrength })
                  }
                  className={`mt-1 w-full rounded-lg border px-2.5 py-1.5 text-xs ${inputStyle}`}
                >
                  <option value="off">Off</option>
                  <option value="standard">Standard (RNNoise + Gate)</option>
                  <option value="aggressive">Aggressive (Browser NS + RNNoise + Tight Gate)</option>
                </select>
              </label>

              <label className="flex items-center justify-between rounded-lg border border-zinc-700/40 px-3 py-2 mt-4 sm:mt-5">
                <span className="text-xs">Auto Gain Control (AGC)</span>
                <input
                  type="checkbox"
                  checked={settings.autoGainControl}
                  onChange={(e) => onUpdate({ autoGainControl: e.target.checked })}
                  className="h-4 w-4 accent-indigo-500"
                />
              </label>
            </div>
          </div>

          {/* Optional Voice Lock (ECAPA-TDNN Speaker Verification) */}
          <div className={`rounded-xl border p-4 space-y-3 ${inputStyle}`}>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-indigo-400" />
                <div>
                  <div className="text-sm font-medium">Voice Lock (Target Speaker Detection)</div>
                  <div className="text-xs opacity-65">
                    Local ECAPA-TDNN ONNX speaker embedding verification (no raw audio stored)
                  </div>
                </div>
              </div>
              <input
                type="checkbox"
                checked={settings.voiceLockEnabled}
                onChange={(e) => onUpdate({ voiceLockEnabled: e.target.checked })}
                className="h-4 w-4 accent-indigo-500"
              />
            </div>

            <div className="rounded-lg bg-indigo-500/10 px-3 py-2 text-xs opacity-85">
              Enrollment prompt: &ldquo;Hello, I am ready to learn. Please explain concepts in a simple way.&rdquo;
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs opacity-75">
                {voiceLockProfileMeta.enrolled
                  ? `Profile enrolled (${voiceLockProfileMeta.sampleSeconds ?? 6}s speech)`
                  : 'No voice profile enrolled yet'}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onEnrollVoiceLock}
                  disabled={voiceLockEnrolling}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50 cursor-pointer"
                >
                  {voiceLockEnrolling ? 'Recording 6s...' : voiceLockProfileMeta.enrolled ? 'Re-enroll Voice' : 'Enroll (6s)'}
                </button>

                {voiceLockProfileMeta.enrolled && (
                  <button
                    type="button"
                    onClick={onDeleteVoiceProfile}
                    aria-label="Delete voice profile"
                    className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 px-2.5 py-1.5 text-xs text-rose-400 hover:bg-rose-500/10 cursor-pointer"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Delete</span>
                  </button>
                )}
              </div>
            </div>

            <label className="block pt-1">
              <span className="flex justify-between text-xs opacity-75">
                <span>Similarity Threshold</span>
                <span>{settings.voiceLockThreshold.toFixed(2)}</span>
              </span>
              <input
                type="range"
                min="0.40"
                max="0.80"
                step="0.02"
                value={settings.voiceLockThreshold}
                onChange={(e) => onUpdate({ voiceLockThreshold: Number(e.target.value) })}
                className="mt-1 w-full accent-indigo-500"
              />
            </label>
          </div>

          <p className="text-[11px] leading-relaxed opacity-65">
            Privacy notice: Gemini Live and Groq use their configured cloud services. Ollama Local
            generates text on your machine. In Ollama-only mode, Whisper transcribes audio in your
            browser and only the resulting text is sent to the local Ollama server. The Whisper
            model downloads on first use. Avoid sharing sensitive personal identifiers with any
            provider.
          </p>
        </div>
      </div>
    </div>
  );
}

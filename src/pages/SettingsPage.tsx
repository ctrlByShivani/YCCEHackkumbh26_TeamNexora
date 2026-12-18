import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Volume2, Mic, Moon, Sun, LogOut, Check } from 'lucide-react';
import { SiteHeader } from '../components/layout/SiteHeader';
import { SiteFooter } from '../components/layout/SiteFooter';
import { LocaleSwitcher } from '../components/ui/LocaleSwitcher';
import { useAppStore } from '../stores/appStore';
import { signOutFirebase } from '../lib/firebase';
import type { VoiceLanguageCode } from '../types/domain';

export const SettingsPage: React.FC = () => {
  const voiceLanguage = useAppStore((s) => s.voiceLanguage);
  const setVoiceLanguage = useAppStore((s) => s.setVoiceLanguage);
  const classroomDark = useAppStore((s) => s.classroomDark);
  const setClassroomDark = useAppStore((s) => s.setClassroomDark);
  const speakerVolume = useAppStore((s) => s.speakerVolume);
  const setSpeakerVolume = useAppStore((s) => s.setSpeakerVolume);
  const selectedMicId = useAppStore((s) => s.selectedMicId);
  const setSelectedMicId = useAppStore((s) => s.setSelectedMicId);
  const echoCancellation = useAppStore((s) => s.echoCancellation);
  const noiseSuppression = useAppStore((s) => s.noiseSuppression);
  const setAudioProcessing = useAppStore((s) => s.setAudioProcessing);
  const user = useAppStore((s) => s.user);
  const clearAuthSession = useAppStore((s) => s.clearAuthSession);

  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);

  useEffect(() => {
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.enumerateDevices) return;
    navigator.mediaDevices
      .enumerateDevices()
      .then((devices) => setMics(devices.filter((d) => d.kind === 'audioinput')))
      .catch(() => setMics([]));
  }, []);

  const languages: Array<{ code: VoiceLanguageCode; label: string }> = [
    { code: 'mr-IN', label: 'Marathi + English (mr-IN)' },
    { code: 'hi-IN', label: 'Hindi + English (hi-IN)' },
    { code: 'en-IN', label: 'Indian English (en-IN)' },
  ];

  return (
    <div className="min-h-screen bg-[#F5F2E9] text-[#302218]">
      <SiteHeader />
      <main id="main-content" className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="font-editorial text-3xl font-bold">Classroom &amp; Audio Settings</h1>
            <p className="mt-1 text-sm text-[#695D52]">
              Preferences stay local in your browser; zero raw audio is stored by default.
            </p>
          </div>
          <Link
            to="/classroom"
            className="min-h-11 inline-flex items-center rounded-2xl bg-[#B43E16] px-5 text-sm font-semibold text-[#FFFCF5] hover:bg-[#9C3512]"
          >
            Back to Classroom
          </Link>
        </div>

        <div className="mt-8 space-y-6">
          <section className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
            <h2 className="font-sans text-lg font-bold">Language &amp; Interface</h2>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-4">
              <div>
                <p className="text-sm font-semibold">Interface localization</p>
                <p className="text-xs text-[#695D52]">Switches page labels between EN, मराठी, and हिन्दी.</p>
              </div>
              <LocaleSwitcher />
            </div>

            <div className="mt-5 border-t border-[#DED7C9] pt-5">
              <p className="text-sm font-semibold">Default Tutor Voice Language</p>
              <div className="mt-3 grid gap-2.5 sm:grid-cols-3">
                {languages.map((l) => {
                  const active = voiceLanguage === l.code;
                  return (
                    <button
                      key={l.code}
                      type="button"
                      onClick={() => setVoiceLanguage(l.code)}
                      className={`min-h-11 flex items-center justify-between rounded-2xl border px-4 text-sm font-semibold cursor-pointer ${
                        active
                          ? 'border-[#33251D] bg-[#33251D] text-[#FFFCF5]'
                          : 'border-[#DED7C9] bg-[#F5F2E9] text-[#302218]'
                      }`}
                    >
                      <span>{l.label}</span>
                      {active && <Check className="h-4 w-4 text-[#F8CF35]" aria-hidden="true" />}
                    </button>
                  );
                })}
              </div>
            </div>
          </section>

          <section className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6 space-y-5">
            <h2 className="font-sans text-lg font-bold">Audio Capture &amp; Playback</h2>

            <div>
              <label htmlFor="mic-select" className="flex items-center gap-2 text-sm font-semibold">
                <Mic className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />
                <span>Microphone input device</span>
              </label>
              <select
                id="mic-select"
                value={selectedMicId}
                onChange={(e) => setSelectedMicId(e.target.value)}
                className="mt-2 min-h-11 w-full rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-3.5 text-sm text-[#302218]"
              >
                <option value="default">System default microphone</option>
                {mics.map((m, i) => (
                  <option key={m.deviceId || i} value={m.deviceId}>
                    {m.label || `Microphone ${i + 1}`}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="vol-slider" className="flex items-center justify-between text-sm font-semibold">
                <span className="inline-flex items-center gap-2">
                  <Volume2 className="h-4 w-4 text-[#19794B]" aria-hidden="true" />
                  Tutor speaker volume
                </span>
                <span className="font-mono text-xs">{Math.round(speakerVolume * 100)}%</span>
              </label>
              <input
                id="vol-slider"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={speakerVolume}
                onChange={(e) => setSpeakerVolume(Number(e.target.value))}
                className="mt-2 w-full accent-[#B43E16]"
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex min-h-12 items-center justify-between rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-4 py-2 cursor-pointer">
                <span className="text-sm font-medium">Echo cancellation (AEC)</span>
                <input
                  type="checkbox"
                  checked={echoCancellation}
                  onChange={(e) => setAudioProcessing({ echoCancellation: e.target.checked })}
                  className="h-5 w-5 accent-[#19794B]"
                />
              </label>
              <label className="flex min-h-12 items-center justify-between rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-4 py-2 cursor-pointer">
                <span className="text-sm font-medium">Browser noise suppression</span>
                <input
                  type="checkbox"
                  checked={noiseSuppression}
                  onChange={(e) => setAudioProcessing({ noiseSuppression: e.target.checked })}
                  className="h-5 w-5 accent-[#19794B]"
                />
              </label>
            </div>

            <div className="flex items-center justify-between border-t border-[#DED7C9] pt-4">
              <div>
                <p className="text-sm font-semibold">Classroom visual theme</p>
                <p className="text-xs text-[#695D52]">Toggle optional dark studio mode for low-light study.</p>
              </div>
              <button
                type="button"
                onClick={() => setClassroomDark(!classroomDark)}
                className="min-h-11 inline-flex items-center gap-2 rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-4 text-sm font-semibold cursor-pointer"
              >
                {classroomDark ? <Sun className="h-4 w-4 text-[#B43E16]" /> : <Moon className="h-4 w-4" />}
                <span>{classroomDark ? 'Switch to Warm Ivory' : 'Switch to Studio Dark'}</span>
              </button>
            </div>
          </section>

          {user && (
            <section className="flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
              <div>
                <p className="text-sm font-bold">{user.displayName}</p>
                <p className="text-xs text-[#695D52]">
                  {user.isGuest ? 'Guest Demo Session (isolated room)' : user.email ?? user.uid}
                </p>
              </div>
              <button
                type="button"
                onClick={async () => {
                  await signOutFirebase();
                  clearAuthSession();
                }}
                className="min-h-11 inline-flex items-center gap-2 rounded-2xl border border-[#9E2A2B]/40 bg-[#9E2A2B]/10 px-4 text-sm font-semibold text-[#7F2021] cursor-pointer"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
                <span>Sign out</span>
              </button>
            </section>
          )}
        </div>
      </main>
      <SiteFooter />
    </div>
  );
};

import { useState } from 'react';
import { AlertTriangle, Cpu, GraduationCap, Moon, Settings, Sun, Wifi } from 'lucide-react';
import { DiagnosticsPanel } from './components/DiagnosticsPanel';
import { LiveTranscript } from './components/LiveTranscript';
import { SettingsPanel } from './components/SettingsPanel';
import { VoiceControls } from './components/VoiceControls';
import { VoiceOrb } from './components/VoiceOrb';
import { useTutorSession } from './hooks/useTutorSession';
import { getProviderLabel } from './utils/providerDisplay';

export function App() {
  const {
    state,
    settings,
    transcript,
    isSessionActive,
    isMuted,
    errorMessage,
    diagnostics,
    voiceLockEnrolling,
    voiceLockProfileMeta,
    startSession,
    endSession,
    toggleMute,
    manualInterrupt,
    resetConversation,
    sendTextTurn,
    updateSettings,
    enrollVoiceLock,
    deleteVoiceProfile,
  } = useTutorSession();

  const [settingsOpen, setSettingsOpen] = useState(false);
  const isDark = settings.theme === 'dark';

  const pageTheme = isDark
    ? 'bg-zinc-950 text-zinc-100'
    : 'bg-zinc-50 text-zinc-900';

  const headerTheme = isDark
    ? 'border-zinc-800/80 bg-zinc-950/80'
    : 'border-zinc-200 bg-white/80';

  const pillTheme = isDark
    ? 'border-zinc-800 bg-zinc-900 text-zinc-300'
    : 'border-zinc-200 bg-zinc-100 text-zinc-700';

  return (
    <div className={`min-h-screen flex flex-col transition-colors duration-200 ${pageTheme}`}>
      {/* Header */}
      <header className={`sticky top-0 z-30 border-b backdrop-blur-md ${headerTheme}`}>
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-md shadow-indigo-600/25">
              <GraduationCap className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight leading-none">Tutor AI</h1>
              <p className={`text-[11px] mt-0.5 ${isDark ? 'text-zinc-400' : 'text-zinc-500'}`}>
                Full-Duplex Conversational AI Tutor
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Connection status pill */}
            <div
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs ${pillTheme}`}
            >
              <Wifi
                className={`h-3.5 w-3.5 ${
                  diagnostics.wsStatus === 'open'
                    ? 'text-emerald-400'
                    : diagnostics.wsStatus === 'connecting'
                      ? 'text-amber-400'
                      : 'text-zinc-400'
                }`}
              />
              <span className="capitalize">{diagnostics.wsStatus}</span>
            </div>

            {/* Active provider pill */}
            <div
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${pillTheme}`}
            >
              <Cpu className="h-3.5 w-3.5 text-indigo-400" />
              <span>
                {diagnostics.activeProvider
                  ? getProviderLabel(diagnostics.activeProvider)
                  : 'Ready'}
              </span>
            </div>

            <button
              type="button"
              onClick={() => updateSettings({ theme: isDark ? 'light' : 'dark' })}
              aria-label="Toggle theme"
              className={`rounded-xl border p-2 transition cursor-pointer ${pillTheme}`}
            >
              {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Open settings"
              className={`rounded-xl border p-2 transition cursor-pointer ${pillTheme}`}
            >
              <Settings className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-5 px-4 py-5">
        {errorMessage && (
          <div className="flex items-start gap-2.5 rounded-2xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-400">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        )}

        {diagnostics.ttsNotice && (
          <div className="flex items-start gap-2.5 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-400">
            <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
            <span>{diagnostics.ttsNotice}</span>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
          {/* Voice Orb & Controls */}
          <section
            className={`lg:col-span-5 flex flex-col justify-between rounded-3xl border px-4 py-5 sm:px-6 transition-colors ${
              isDark ? 'border-zinc-800/80 bg-zinc-900/40' : 'border-zinc-200 bg-white shadow-sm'
            }`}
          >
            <VoiceOrb
              state={state}
              micRms={diagnostics.micRms}
              outputRms={diagnostics.outputRms}
              vadProbability={diagnostics.vadProbability}
              isDark={isDark}
            />

            {/* Live active caption strip directly below orb */}
            {(() => {
              const latest = [...transcript].reverse().find((t) => t.role !== 'system');
              if (!latest) return null;
              return (
                <div
                  className={`mx-auto mt-2 w-full rounded-xl border px-3 py-2 text-xs leading-relaxed line-clamp-2 ${
                    isDark
                      ? 'border-zinc-800 bg-zinc-950/60 text-zinc-300'
                      : 'border-zinc-200 bg-zinc-50 text-zinc-700'
                  }`}
                >
                  <span className="font-semibold text-indigo-400 mr-1.5">
                    {latest.role === 'student' ? 'You:' : 'Tutor:'}
                  </span>
                  <span>{latest.text}</span>
                </div>
              );
            })()}

            <div className="mt-4">
              <VoiceControls
                state={state}
                isSessionActive={isSessionActive}
                isMuted={isMuted}
                settings={settings}
                voiceLockEnrolled={voiceLockProfileMeta.enrolled}
                isDark={isDark}
                onStart={() => void startSession()}
                onEnd={() => void endSession()}
                onToggleMute={toggleMute}
                onInterrupt={manualInterrupt}
                onReset={resetConversation}
                onToggleNoiseCancellation={() =>
                  updateSettings({ noiseCancellation: !settings.noiseCancellation })
                }
                onToggleVoiceLock={() =>
                  updateSettings({ voiceLockEnabled: !settings.voiceLockEnabled })
                }
                onSendText={(text) => void sendTextTurn(text)}
                onOpenVoiceLockEnroll={() => setSettingsOpen(true)}
              />
            </div>
          </section>

          {/* Live Transcript — always visible side-by-side on laptop/desktop */}
          <div className="lg:col-span-7">
            <LiveTranscript entries={transcript} isDark={isDark} />
          </div>
        </div>

        {/* Collapsible Developer Diagnostics */}
        <DiagnosticsPanel diagnostics={diagnostics} isDark={isDark} />
      </main>

      <footer
        className={`border-t py-3 text-center text-[11px] ${
          isDark ? 'border-zinc-900 text-zinc-500' : 'border-zinc-200 text-zinc-500'
        }`}
      >
        Tutor AI supports Gemini Live, Groq, and Ollama Local. Ollama handles text generation
        locally; use Gemini Live or Groq for microphone input with the current backend.
      </footer>

      <SettingsPanel
        open={settingsOpen}
        settings={settings}
        voiceLockEnrolling={voiceLockEnrolling}
        voiceLockProfileMeta={voiceLockProfileMeta}
        isDark={isDark}
        onClose={() => setSettingsOpen(false)}
        onUpdate={updateSettings}
        onEnrollVoiceLock={() => void enrollVoiceLock()}
        onDeleteVoiceProfile={deleteVoiceProfile}
      />
    </div>
  );
}

export default App;

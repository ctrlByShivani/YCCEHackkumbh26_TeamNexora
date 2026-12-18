import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AlertCircle, ArrowRight, Loader2, Shield, Sparkles } from 'lucide-react';
import { SiteHeader } from '../components/layout/SiteHeader';
import { SiteFooter } from '../components/layout/SiteFooter';
import { AtomDoodle, WaveformDoodle, OrbitDoodle } from '../components/brand/StemDoodles';
import {
  isFirebaseConfigured,
  isGuestModeAllowed,
  resolveRedirectSignIn,
  signInWithGoogle,
} from '../lib/firebase';
import { useAppStore } from '../stores/appStore';

export const SignInPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const user = useAppStore((s) => s.user);
  const startGuestSession = useAppStore((s) => s.startGuestSession);

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const redirectTo = searchParams.get('redirect') || '/classroom';
  const safeRedirect = redirectTo.startsWith('/') ? redirectTo : '/classroom';
  const firebaseReady = isFirebaseConfigured();
  const guestAllowed = isGuestModeAllowed();

  useEffect(() => {
    if (user) {
      navigate(safeRedirect, { replace: true });
    }
  }, [user, navigate, safeRedirect]);

  useEffect(() => {
    if (!firebaseReady) return;
    resolveRedirectSignIn().catch((err: unknown) => {
      setErrorMsg(err instanceof Error ? err.message : 'Redirect sign-in failed.');
    });
  }, [firebaseReady]);

  const handleGoogleLogin = async () => {
    setErrorMsg(null);
    setLoading(true);
    try {
      await signInWithGoogle();
    } catch (err: unknown) {
      setErrorMsg(
        err instanceof Error ? err.message : 'Unable to complete Google sign-in right now.',
      );
    } finally {
      setLoading(false);
    }
  };

  const handleGuestMode = () => {
    startGuestSession();
    navigate(safeRedirect, { replace: true });
  };

  return (
    <div className="min-h-screen bg-[#F5F2E9] text-[#302218]">
      <SiteHeader />
      <main id="main-content" className="mx-auto max-w-6xl px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
        <div className="grid items-center gap-8 lg:grid-cols-12">
          {/* Editorial illustration panel */}
          <div className="rounded-3xl rounded-tl-[64px] bg-[#19794B] p-8 text-[#FFFCF5] lg:col-span-6">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F8CF35] px-3 py-1 text-xs font-bold text-[#302218]">
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                Protected Voice Classroom
              </span>
              <OrbitDoodle className="h-10 w-10" />
            </div>

            <h1 className="mt-6 font-editorial text-3xl font-bold leading-tight sm:text-4xl">
              Step into your vernacular STEM studio.
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-[#FFFCF5]/90">
              Your Firebase identity is verified server-side before minting a short-lived,
              room-scoped LiveKit token. Provider API secrets never reach the browser.
            </p>

            {/* Original editorial study scene SVG illustration */}
            <div className="mt-6 rounded-2xl bg-[#FFFCF5] p-5 text-[#302218]">
              <div className="flex items-center justify-between">
                <AtomDoodle className="h-11 w-11" />
                <WaveformDoodle className="h-9 w-20" />
              </div>
              <p
                className="mt-3 text-sm font-semibold text-[#302218]"
                style={{ fontFamily: 'var(--font-devanagari)' }}
              >
                &ldquo;सर, Eigenvalues आणि Diagonalization मध्ये काय संबंध आहे?&rdquo;
              </p>
              <p className="mt-1 text-xs text-[#695D52]">
                Encrypted WebRTC audio · No raw audio stored by default
              </p>
            </div>
          </div>

          {/* Auth card */}
          <div className="rounded-3xl rounded-br-[56px] border border-[#DED7C9] bg-[#FFFCF5] p-6 shadow-sm sm:p-8 lg:col-span-6">
            <h2 className="font-editorial text-2xl font-bold text-[#302218]">
              Sign in to Anuvad AI
            </h2>
            <p className="mt-2 text-sm text-[#695D52]">
              Continue to <code className="rounded bg-[#F5F2E9] px-1.5 py-0.5 text-xs">{safeRedirect}</code>
            </p>

            {errorMsg && (
              <div
                role="alert"
                className="mt-5 flex items-start gap-2.5 rounded-2xl border border-[#9E2A2B]/40 bg-[#9E2A2B]/10 p-3.5 text-sm text-[#7F2021]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{errorMsg}</span>
              </div>
            )}

            <div className="mt-6 space-y-4">
              {firebaseReady ? (
                <button
                  type="button"
                  disabled={loading}
                  onClick={handleGoogleLogin}
                  className="flex min-h-12 w-full items-center justify-center gap-3 rounded-2xl bg-[#B43E16] px-5 py-3 text-sm font-semibold text-[#FFFCF5] hover:bg-[#9C3512] disabled:opacity-60 cursor-pointer"
                >
                  {loading ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[#FFFCF5] text-xs font-bold text-[#302218]">
                      G
                    </span>
                  )}
                  <span>{loading ? 'Signing in with Google…' : 'Continue with Google'}</span>
                </button>
              ) : (
                <div className="rounded-2xl border border-[#D4AC18] bg-[#F8CF35]/20 p-4 text-sm text-[#302218]">
                  <p className="font-bold">Firebase OAuth setup required</p>
                  <p className="mt-1 text-xs leading-relaxed text-[#695D52]">
                    Configure <code className="font-mono">VITE_FIREBASE_API_KEY</code>,{' '}
                    <code className="font-mono">VITE_FIREBASE_AUTH_DOMAIN</code>,{' '}
                    <code className="font-mono">VITE_FIREBASE_PROJECT_ID</code>, and{' '}
                    <code className="font-mono">VITE_FIREBASE_APP_ID</code> to enable Google
                    Sign-In.
                  </p>
                </div>
              )}

              {guestAllowed ? (
                <div className="border-t border-[#DED7C9] pt-4">
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#695D52]">
                    Operator-Enabled Guest Demo
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-[#695D52]">
                    Starts an isolated, rate-limited demo room without storing personal account
                    data.
                  </p>
                  <button
                    type="button"
                    onClick={handleGuestMode}
                    className="mt-3 flex min-h-11 w-full items-center justify-center gap-2 rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-4 text-sm font-semibold text-[#302218] hover:border-[#302218] hover:bg-[#EFE9DA] cursor-pointer"
                  >
                    <span>Enter Guest Demo Session</span>
                    <ArrowRight className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />
                  </button>
                </div>
              ) : (
                <p className="text-xs text-[#695D52]">
                  Guest demo mode is disabled by the operator (<code className="font-mono">VITE_ENABLE_GUEST_MODE=false</code>).
                </p>
              )}
            </div>

            <div className="mt-6 flex items-start gap-2 rounded-2xl bg-[#F5F2E9] p-3.5 text-xs text-[#695D52]">
              <Shield className="mt-0.5 h-4 w-4 shrink-0 text-[#19794B]" aria-hidden="true" />
              <p>
                Review our{' '}
                <Link to="/privacy" className="font-semibold text-[#B43E16] underline">
                  Privacy &amp; Microphone Notice
                </Link>{' '}
                before starting a microphone session.
              </p>
            </div>
          </div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
};

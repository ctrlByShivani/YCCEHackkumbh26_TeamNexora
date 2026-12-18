import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, ShieldCheck, Cpu, Waves } from 'lucide-react';
import { LocaleSwitcher } from '../ui/LocaleSwitcher';
import { useAppStore } from '../../stores/appStore';
import { getLocaleStrings } from '../../lib/i18n';

export const LanguagesAndTechSection: React.FC = () => {
  const locale = useAppStore((s) => s.locale);
  const strings = getLocaleStrings(locale);

  return (
    <>
      <section id="languages" className="py-12 sm:py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="rounded-3xl rounded-br-[56px] border border-[#DED7C9] bg-[#FFFCF5] p-6 sm:p-10">
            <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
              <div className="max-w-2xl">
                <h2 className="font-editorial text-[clamp(1.7rem,3.2vw,2.5rem)] font-bold leading-tight text-[#302218]">
                  {strings.languagesHeading}
                </h2>
                <p className="mt-2 text-base text-[#695D52]">{strings.languagesSubheading}</p>
              </div>
              <LocaleSwitcher syncVoice />
            </div>

            <div className="mt-8 grid gap-5 md:grid-cols-3">
              <div className="rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] p-5">
                <p
                  className="font-bold text-lg text-[#B43E16]"
                  style={{ fontFamily: 'var(--font-devanagari)' }}
                >
                  मराठी (Marathi)
                </p>
                <p className="mt-2 text-sm leading-relaxed text-[#302218]">
                  Supports <code className="font-mono text-xs">mr-IN</code> streaming STT and
                  Bulbul v4 Flash Marathi tutor voices while keeping formulas and algorithms in
                  clean English.
                </p>
              </div>
              <div className="rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] p-5">
                <p
                  className="font-bold text-lg text-[#19794B]"
                  style={{ fontFamily: 'var(--font-devanagari)' }}
                >
                  हिन्दी (Hindi)
                </p>
                <p className="mt-2 text-sm leading-relaxed text-[#302218]">
                  Supports <code className="font-mono text-xs">hi-IN</code> Hinglish code-mixing so
                  phrases like &ldquo;eigenvalues ka determinant&rdquo; decode accurately.
                </p>
              </div>
              <div className="rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] p-5">
                <p className="font-bold text-lg text-[#134D70]">English STEM Vocabulary</p>
                <p className="mt-2 text-sm leading-relaxed text-[#302218]">
                  Dynamic keyterm injection sends up to 50 active syllabus terms to Sarvam Saaras
                  v4 so technical nouns do not drift phonetically.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section id="technology" className="py-12 sm:py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <h2 className="font-editorial text-[clamp(1.7rem,3.2vw,2.5rem)] font-bold leading-tight text-[#302218]">
              {strings.techHeading}
            </h2>
            <p className="mt-2 text-base text-[#695D52]">{strings.techSubheading}</p>
          </div>

          <div className="mt-8 grid gap-5 md:grid-cols-3">
            <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
              <Waves className="h-7 w-7 text-[#B43E16]" aria-hidden="true" />
              <h3 className="mt-4 font-sans text-lg font-bold text-[#302218]">
                Streaming pipeline &amp; TTFA targets
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#695D52]">
                Browser captures WebRTC audio with echo cancellation and noise suppression. Server
                runs persistent Saaras v4 STT, Sarvam 105B streaming LLM, and Bulbul v4 Flash
                streaming PCM TTS. Targets: <strong>p50 &lt;900 ms</strong>,{' '}
                <strong>p95 &lt;1500 ms</strong> (marked as engineering targets until measured).
              </p>
            </div>
            <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
              <Cpu className="h-7 w-7 text-[#19794B]" aria-hidden="true" />
              <h3 className="mt-4 font-sans text-lg font-bold text-[#302218]">
                Barge-in &amp; stale-audio defense
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#695D52]">
                Browser WebRTC echo cancellation pairs with server-side{' '}
                <strong>DeepFilterNet3</strong> neural denoising and <strong>Silero VAD</strong> to
                cleanly detect speech start/end in noisy rooms and trigger sub-300 ms barge-in
                cutoff.
              </p>
            </div>
            <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
              <ShieldCheck className="h-7 w-7 text-[#134D70]" aria-hidden="true" />
              <h3 className="mt-4 font-sans text-lg font-bold text-[#302218]">
                Honest telemetry &amp; Evaluation Lab
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#695D52]">
                Unmeasured metrics read &ldquo;Not measured&rdquo;. Server monotonic timing stays
                separated from browser audible RMS playback timing. Inspect live stats or run the
                20-utterance 10 dB SNR STEM suite.
              </p>
            </div>
          </div>

          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              to="/engineering"
              className="min-h-11 inline-flex items-center gap-1.5 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 text-sm font-semibold text-[#302218] hover:bg-[#EFE9DA]"
            >
              <span>Inspect live telemetry</span>
              <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link
              to="/evaluation"
              className="min-h-11 inline-flex items-center gap-1.5 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 text-sm font-semibold text-[#302218] hover:bg-[#EFE9DA]"
            >
              <span>Open Evaluation Lab</span>
              <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
            </Link>
          </div>
        </div>
      </section>

      {/* Final editorial CTA */}
      <section className="py-12 sm:py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid items-center gap-6 overflow-hidden rounded-3xl rounded-tl-[64px] bg-[#F8CF35] p-6 sm:p-10 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <span className="inline-flex rounded-full bg-[#19794B] px-3.5 py-1 text-xs font-bold text-[#FFFCF5]">
                Start free in your browser
              </span>
              <h2 className="mt-4 font-editorial text-[clamp(1.85rem,3.6vw,2.85rem)] font-bold leading-tight text-[#302218]">
                {strings.ctaHeading}
              </h2>
              <p className="mt-3 max-w-xl text-base leading-relaxed text-[#302218]/90">
                {strings.ctaSubtitle}
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <Link
                  to="/classroom"
                  className="min-h-12 inline-flex items-center gap-2 rounded-2xl bg-[#33251D] px-6 py-3 text-base font-semibold text-[#FFFCF5] hover:bg-[#1E1510]"
                >
                  <span>{strings.startLearning}</span>
                  <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                </Link>
                <Link
                  to="/signin"
                  className="min-h-12 inline-flex items-center rounded-2xl border border-[#302218]/30 bg-[#FFFCF5] px-5 py-3 text-base font-semibold text-[#302218] hover:bg-[#F5F2E9]"
                >
                  <span>{strings.signIn}</span>
                </Link>
              </div>
            </div>
            <div className="lg:col-span-5">
              <div className="mx-auto max-w-[300px] overflow-hidden rounded-3xl rounded-br-[64px] bg-[#19794B] p-3">
                <img
                  src="/images/cta-student.webp"
                  srcSet="/images/cta-student-480w.webp 480w, /images/cta-student.webp 640w"
                  sizes="(max-width: 768px) 280px, 300px"
                  width={640}
                  height={853}
                  loading="lazy"
                  alt="Confident young Indian learner holding hardcover STEM textbooks"
                  className="h-72 w-full rounded-2xl object-cover object-top"
                />
              </div>
            </div>
          </div>
        </div>
      </section>
    </>
  );
};

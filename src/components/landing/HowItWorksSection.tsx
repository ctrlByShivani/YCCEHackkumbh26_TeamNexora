import React from 'react';
import { MessageSquare, Mic, Sparkles } from 'lucide-react';
import { useRevealOnScroll } from '../../hooks/useRevealOnScroll';
import { useAppStore } from '../../stores/appStore';
import { getLocaleStrings } from '../../lib/i18n';

const STEPS = [
  {
    step: '01',
    title: 'Choose your language & topic',
    desc: 'Pick Marathi, Hindi, or English and load relevant STEM keyterms like eigenvalue, Kirchhoff, or Big-O into Saaras v4.',
    icon: Sparkles,
    badgeBg: 'bg-[#F8CF35] text-[#302218]',
  },
  {
    step: '02',
    title: 'Ask and interrupt by voice',
    desc: 'Speak continuously over WebRTC. Silero VAD and Saaras v4 stream partial transcripts immediately and stop tutor audio on barge-in.',
    icon: Mic,
    badgeBg: 'bg-[#F36B32] text-[#302218]',
  },
  {
    step: '03',
    title: 'Learn with synchronized visuals',
    desc: 'Sarvam Bulbul v4 Flash streams natural vernacular speech while formulas, code blocks, and safe SVG diagrams update live.',
    icon: MessageSquare,
    badgeBg: 'bg-[#19794B] text-[#FFFCF5]',
  },
];

export const HowItWorksSection: React.FC = () => {
  const { ref, visible } = useRevealOnScroll<HTMLElement>();
  const locale = useAppStore((s) => s.locale);
  const strings = getLocaleStrings(locale);

  return (
    <section id="how-it-works" ref={ref} className="py-12 sm:py-16">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="grid gap-8 lg:grid-cols-12 lg:items-start">
          <div className="lg:col-span-6">
            <h2 className="font-editorial text-[clamp(1.75rem,3.4vw,2.65rem)] font-bold leading-tight text-[#302218]">
              {strings.howHeading}
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#695D52]">
              No push-to-talk audio uploads. Continuous full-duplex audio lets you think aloud just
              like sitting next to a patient teacher.
            </p>

            <div className="mt-6 space-y-4">
              {STEPS.map((item, idx) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.step}
                    data-visible={visible}
                    style={{ transitionDelay: `${idx * 90}ms` }}
                    className="reveal-card flex gap-4 rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-5"
                  >
                    <span
                      className={`inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl font-bold ${item.badgeBg}`}
                    >
                      <Icon className="h-5 w-5" aria-hidden="true" />
                    </span>
                    <div>
                      <p className="text-xs font-bold uppercase tracking-wider text-[#B43E16]">
                        Step {item.step}
                      </p>
                      <h3 className="mt-0.5 font-sans text-lg font-bold text-[#302218]">
                        {item.title}
                      </h3>
                      <p className="mt-1 text-sm leading-relaxed text-[#695D52]">{item.desc}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Illustrative conversation + formula preview card */}
          <div className="lg:col-span-6">
            <div className="rounded-3xl rounded-tl-[48px] border border-[#DED7C9] bg-[#FFFCF5] p-6 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#DED7C9] pb-4">
                <span className="font-sans text-sm font-bold text-[#302218]">
                  Code-Mixed Physics Example
                </span>
                <span className="rounded-full border border-[#D4AC18] bg-[#F8CF35]/35 px-3 py-1 text-xs font-semibold text-[#302218]">
                  Illustrative example — not a live session
                </span>
              </div>

              <div className="mt-5 space-y-4">
                <div className="rounded-2xl bg-[#F5F2E9] p-4">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#19794B]">
                    Student · Marathi + English
                  </p>
                  <p
                    className="mt-1.5 text-sm leading-relaxed text-[#302218]"
                    style={{ fontFamily: 'var(--font-devanagari)' }}
                  >
                    &ldquo;सर, <span className="font-semibold">Newton&apos;s second law</span> मध्ये{' '}
                    <span className="font-semibold">mass constant</span> नसेल तर{' '}
                    <code className="rounded bg-[#EFE9DA] px-1.5 py-0.5 font-mono text-xs">
                      F = ma
                    </code>{' '}
                    वापरता येते का?&rdquo;
                  </p>
                </div>

                <div className="rounded-2xl border border-[#F36B32]/30 bg-[#FFF5EF] p-4">
                  <p className="text-xs font-bold uppercase tracking-wider text-[#B43E16]">
                    Tutor · Streamed Response
                  </p>
                  <p
                    className="mt-1.5 text-sm leading-relaxed text-[#302218]"
                    style={{ fontFamily: 'var(--font-devanagari)' }}
                  >
                    &ldquo;खूप छान प्रश्न! जेव्हा <span className="font-semibold">mass</span>{' '}
                    बदलत असेल, तेव्हा मूळ समीकरण{' '}
                    <span className="font-semibold">momentum rate of change</span> वर आधारित असते
                    — जसे rocket propulsion मध्ये!&rdquo;
                  </p>
                </div>

                <div className="rounded-2xl bg-[#33251D] p-4 text-[#FFFCF5]">
                  <div className="flex items-center justify-between text-xs text-[#DED7C9]">
                    <span>Synchronized Smartboard Card</span>
                    <span className="font-mono text-[#F8CF35]">Formula · Turn #1</span>
                  </div>
                  <p className="mt-3 text-center font-mono text-lg font-semibold tracking-wide text-[#FFFCF5]">
                    F_net = dp / dt = m(dv/dt) + v(dm/dt)
                  </p>
                  <p className="mt-2 text-center text-xs text-[#DED7C9]">
                    Reduces to F = ma only when dm/dt = 0 (constant mass).
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};

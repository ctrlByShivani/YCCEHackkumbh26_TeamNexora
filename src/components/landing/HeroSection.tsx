import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Mic, Sparkles, CheckCircle2 } from 'lucide-react';
import {
  AtomDoodle,
  OrbitDoodle,
  WaveformDoodle,
  StarsDoodle,
  PaperPlaneDoodle,
} from '../brand/StemDoodles';
import { useAppStore } from '../../stores/appStore';
import { getLocaleStrings } from '../../lib/i18n';

export const HeroSection: React.FC = () => {
  const locale = useAppStore((s) => s.locale);
  const strings = getLocaleStrings(locale);

  return (
    <section className="relative overflow-hidden pt-8 pb-10 sm:pt-12 sm:pb-14">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="relative grid items-center gap-8 lg:grid-cols-12 lg:gap-6">
          {/* Center editorial copy — rendered first in DOM so mobile stacks headline + CTAs before images */}
          <div className="animate-hero-rise relative z-10 text-center lg:col-span-6 lg:col-start-4">
            <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-[#DED7C9] bg-[#FFFCF5] px-3.5 py-1.5 text-xs font-semibold text-[#302218]">
              <Sparkles className="h-3.5 w-3.5 text-[#B43E16]" aria-hidden="true" />
              <span>HackKumbh ED-02 · Sub-Second Vernacular STEM Tutor</span>
            </div>

            <h1 className="font-editorial text-[clamp(2.35rem,4.9vw,4.05rem)] font-bold leading-[1.07] tracking-tight text-[#302218]">
              {strings.heroTitlePrefix}{' '}
              <span className="text-[#B43E16] italic">{strings.heroTitleAccent}</span>{' '}
              {strings.heroTitleSuffix}
            </h1>

            <p className="mx-auto mt-5 max-w-xl text-[clamp(1rem,1.5vw,1.15rem)] leading-relaxed text-[#695D52]">
              {strings.heroSubtitle}
            </p>

            <div className="mt-5 flex flex-wrap items-center justify-center gap-x-5 gap-y-2 text-xs font-semibold text-[#302218]">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-[#19794B]" aria-hidden="true" />
                Marathi · हिन्दी · English
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-[#19794B]" aria-hidden="true" />
                Full-duplex LiveKit voice
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-[#19794B]" aria-hidden="true" />
                KaTeX &amp; Code smartboard
              </span>
            </div>

            <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
              <Link
                to="/classroom"
                className="min-h-12 inline-flex items-center gap-2 rounded-2xl bg-[#B43E16] px-6 py-3 text-base font-semibold text-[#FFFCF5] shadow-sm transition-transform hover:-translate-y-0.5 hover:bg-[#9C3512]"
              >
                <Mic className="h-4 w-4" aria-hidden="true" />
                <span>{strings.startLearning}</span>
                <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <a
                href="#how-it-works"
                className="min-h-12 inline-flex items-center gap-2 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-5 py-3 text-base font-semibold text-[#302218] transition-colors hover:border-[#302218] hover:bg-[#EFE9DA]"
              >
                <span>{strings.seeHowItWorks}</span>
              </a>
            </div>

            <div className="mt-6 flex items-center justify-center gap-3">
              <WaveformDoodle className="h-9 w-16" />
              <StarsDoodle className="h-8 w-8 animate-doodle-float" />
            </div>
          </div>

          {/* Left student cutout on green organic panel */}
          <div className="animate-hero-rise relative mx-auto w-full max-w-[260px] sm:max-w-[290px] lg:col-span-3 lg:col-start-1 lg:row-start-1 lg:max-w-none">
            <AtomDoodle className="animate-doodle-float absolute -top-5 -left-2 z-10 h-12 w-12" />
            <div className="relative overflow-hidden rounded-tl-[88px] rounded-tr-[24px] rounded-br-[88px] rounded-bl-[24px] bg-[#19794B] px-3 pt-6 shadow-sm">
              <img
                src="/images/hero-student-left.webp"
                srcSet="/images/hero-student-left-480w.webp 480w, /images/hero-student-left.webp 640w"
                sizes="(max-width: 768px) 260px, 280px"
                width={640}
                height={853}
                alt="Cheerful Indian teenage student wearing a teal shirt and backpack straps"
                className="relative z-10 mx-auto h-auto w-full object-contain"
                fetchPriority="high"
              />
            </div>
          </div>

          {/* Right student cutout on yellow organic panel */}
          <div className="animate-hero-rise relative mx-auto w-full max-w-[260px] sm:max-w-[290px] lg:col-span-3 lg:col-start-10 lg:row-start-1 lg:max-w-none">
            <OrbitDoodle className="animate-doodle-float absolute -top-5 right-0 z-10 h-12 w-12" />
            <div className="relative overflow-hidden rounded-tl-[24px] rounded-tr-[88px] rounded-br-[24px] rounded-bl-[88px] bg-[#F8CF35] px-3 pt-6 shadow-sm">
              <img
                src="/images/hero-student-right.webp"
                srcSet="/images/hero-student-right-480w.webp 480w, /images/hero-student-right.webp 640w"
                sizes="(max-width: 768px) 260px, 280px"
                width={640}
                height={853}
                alt="Curious Indian teenage student holding notebooks with headphones around neck"
                className="relative z-10 mx-auto h-auto w-full object-contain"
              />
            </div>
          </div>
        </div>

        {/* Deep brown capability strip */}
        <div className="relative mt-10 rounded-3xl rounded-tr-[56px] bg-[#33251D] p-6 text-[#FFFCF5] shadow-sm sm:mt-14 sm:p-8">
          <PaperPlaneDoodle className="animate-doodle-float absolute -top-5 right-5 hidden h-12 w-12 sm:block" />
          <div className="grid gap-6 md:grid-cols-3 md:divide-x md:divide-[#FFFCF5]/15">
            <div className="flex items-start gap-4 md:pr-6">
              <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#F36B32] text-[#302218] font-editorial text-lg font-bold">
                &lt;0.9s
              </span>
              <div>
                <p className="text-xs font-bold uppercase tracking-wider text-[#F8CF35]">
                  Engineering Target
                </p>
                <h2 className="mt-0.5 font-sans text-base font-bold text-[#FFFCF5]">
                  {strings.cap1Title}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-[#DED7C9]">{strings.cap1Desc}</p>
              </div>
            </div>

            <div className="flex items-start gap-4 md:px-6">
              <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#F8CF35] text-[#302218] font-editorial text-base font-bold">
                अ+A
              </span>
              <div>
                <p className="text-xs font-bold uppercase tracking-wider text-[#F8CF35]">
                  Saaras v4 Codemix
                </p>
                <h2 className="mt-0.5 font-sans text-base font-bold text-[#FFFCF5]">
                  {strings.cap2Title}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-[#DED7C9]">{strings.cap2Desc}</p>
              </div>
            </div>

            <div className="flex items-start gap-4 md:pl-6">
              <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#19794B] text-[#FFFCF5] font-editorial text-lg font-bold">
                &lt;0.3s
              </span>
              <div>
                <p className="text-xs font-bold uppercase tracking-wider text-[#F8CF35]">
                  Barge-In Target
                </p>
                <h2 className="mt-0.5 font-sans text-base font-bold text-[#FFFCF5]">
                  {strings.cap3Title}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-[#DED7C9]">{strings.cap3Desc}</p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
};

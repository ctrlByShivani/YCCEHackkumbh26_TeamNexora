import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';
import { useRevealOnScroll } from '../../hooks/useRevealOnScroll';
import { useAppStore } from '../../stores/appStore';
import { getLocaleStrings } from '../../lib/i18n';

const FEATURES = [
  {
    id: 'speak',
    title: 'Speak naturally',
    summary:
      'Ask doubts in everyday Marathi or Hindi mixed with English physics, math and coding terms—no awkward pure-script translation needed.',
    panelClass: 'bg-[#F36B32] text-[#302218]',
    pillClass: 'bg-[#33251D] text-[#FFFCF5]',
    tag: 'Continuous full-duplex STT',
    image: '/images/feature-voice.webp',
    image480: '/images/feature-voice-480w.webp',
    alt: 'Indian student speaking naturally into a headset microphone while studying',
  },
  {
    id: 'understand',
    title: 'Understand deeply',
    summary:
      'Interrupt the tutor mid-sentence whenever a step feels fast. Old audio stops cleanly and conversation pivots to your follow-up question.',
    panelClass: 'bg-[#19794B] text-[#FFFCF5]',
    pillClass: 'bg-[#F8CF35] text-[#302218]',
    tag: 'Barge-in & turn isolation',
    image: '/images/feature-understand.webp',
    image480: '/images/feature-understand-480w.webp',
    alt: 'Indian college student working through physics and mathematics notes in a notebook',
  },
  {
    id: 'visual',
    title: 'See concepts come alive',
    summary:
      'KaTeX equations, code snippets, definitions and vector/graph SVG diagrams appear on the smartboard synchronized with each spoken segment.',
    panelClass: 'bg-[#3999D1] text-[#112A3A]',
    pillClass: 'bg-[#FFFCF5] text-[#112A3A]',
    tag: 'Synchronized smartboard',
    image: '/images/feature-visual.webp',
    image480: '/images/feature-visual-480w.webp',
    alt: 'Indian college learner examining colorful geometric curves and vector diagrams on a laptop',
  },
];

export const FeaturesSection: React.FC = () => {
  const { ref, visible } = useRevealOnScroll<HTMLElement>();
  const locale = useAppStore((s) => s.locale);
  const strings = getLocaleStrings(locale);

  return (
    <section id="features" ref={ref} className="py-12 sm:py-16">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
          <div className="max-w-2xl">
            <h2 className="font-editorial text-[clamp(1.75rem,3.4vw,2.65rem)] font-bold leading-tight text-[#302218]">
              {strings.featuresHeading}
            </h2>
            <p className="mt-3 text-base leading-relaxed text-[#695D52]">
              {strings.featuresSubheading}
            </p>
          </div>
          <Link
            to="/classroom"
            className="min-h-11 inline-flex shrink-0 items-center gap-2 self-start rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 py-2 text-sm font-semibold text-[#302218] hover:border-[#302218] hover:bg-[#EFE9DA]"
          >
            <span>Open voice classroom</span>
            <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>

        <div className="mt-8 grid gap-6 md:grid-cols-3">
          {FEATURES.map((card, index) => (
            <article
              key={card.id}
              data-visible={visible}
              style={{ transitionDelay: `${index * 80}ms` }}
              className={`reveal-card flex flex-col justify-between overflow-hidden rounded-3xl rounded-tr-[48px] p-5 shadow-sm ${card.panelClass}`}
            >
              <div>
                <span
                  className={`inline-flex rounded-full px-3 py-1 text-xs font-bold ${card.pillClass}`}
                >
                  {card.tag}
                </span>
                <h3 className="mt-4 font-editorial text-2xl font-bold leading-snug">
                  {card.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed opacity-95">{card.summary}</p>
              </div>
              <div className="mt-5 overflow-hidden rounded-2xl border border-black/10 bg-[#FFFCF5]/20">
                <img
                  src={card.image}
                  srcSet={`${card.image480} 480w, ${card.image} 720w`}
                  sizes="(max-width: 768px) 92vw, 380px"
                  width={720}
                  height={540}
                  loading="lazy"
                  alt={card.alt}
                  className="h-52 w-full object-cover"
                />
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
};

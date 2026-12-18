import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { STEM_SUBJECTS } from '../../lib/subjects';
import {
  EquationDoodle,
  AtomDoodle,
  CircuitDoodle,
  OrbitDoodle,
} from '../brand/StemDoodles';
import { useAppStore } from '../../stores/appStore';
import { getLocaleStrings } from '../../lib/i18n';
import type { StemSubjectId } from '../../types/domain';

const DOODLE_BY_SUBJECT: Record<StemSubjectId, React.ReactNode> = {
  mathematics: <EquationDoodle className="h-12 w-12" />,
  physics: <AtomDoodle className="h-12 w-12" />,
  'computer-science': <CircuitDoodle className="h-12 w-12" />,
  chemistry: <OrbitDoodle className="h-12 w-12" />,
};

export const SubjectsSection: React.FC = () => {
  const locale = useAppStore((s) => s.locale);
  const strings = getLocaleStrings(locale);

  return (
    <section id="subjects" className="py-12 sm:py-16">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="text-center max-w-2xl mx-auto">
          <h2 className="font-editorial text-[clamp(1.75rem,3.4vw,2.65rem)] font-bold leading-tight text-[#302218]">
            {strings.subjectsHeading}
          </h2>
          <p className="mt-3 text-base text-[#695D52]">{strings.subjectsSubheading}</p>
        </div>

        <div className="mt-8 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {STEM_SUBJECTS.map((subj) => (
            <div
              key={subj.id}
              className="flex flex-col justify-between rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6 transition-transform duration-150 hover:-translate-y-1"
            >
              <div>
                <div
                  className="inline-flex h-16 w-16 items-center justify-center rounded-2xl border border-[#DED7C9]/70"
                  style={{ backgroundColor: `${subj.accentHex}22` }}
                >
                  {DOODLE_BY_SUBJECT[subj.id]}
                </div>
                <h3 className="mt-4 font-editorial text-xl font-bold text-[#302218]">
                  {subj.name}
                </h3>
                <p
                  className="mt-0.5 text-xs font-semibold text-[#B43E16]"
                  style={{ fontFamily: 'var(--font-devanagari)' }}
                >
                  {subj.marathiName} · {subj.hindiName}
                </p>
                <p className="mt-2.5 text-sm leading-relaxed text-[#695D52]">{subj.tagline}</p>
              </div>
              <Link
                to={`/classroom?topic=${encodeURIComponent(subj.defaultTopicId)}`}
                className="mt-5 inline-flex min-h-11 items-center justify-between rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-4 text-sm font-semibold text-[#302218] hover:border-[#302218] hover:bg-[#EFE9DA]"
              >
                <span>Preload topic</span>
                <ArrowRight className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />
              </Link>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
};

import React from 'react';
import { Link } from 'react-router-dom';
import { AnuvadLogo } from '../brand/AnuvadLogo';

export const SiteFooter: React.FC = () => (
  <footer className="border-t border-[#DED7C9] bg-[#EFE9DA]/60 text-[#302218]">
    <div className="mx-auto grid max-w-7xl gap-8 px-4 py-12 sm:px-6 md:grid-cols-4 lg:px-8">
      <div className="space-y-3 md:col-span-2">
        <AnuvadLogo />
        <p className="max-w-md text-sm leading-relaxed text-[#695D52]">
          <strong className="text-[#302218]">Beyond Translation. Towards Understanding.</strong>{' '}
          Built for HackKumbh ED-02: Sub-Second Vernacular Voice STEM Engine for Marathi, Hindi
          and English code-mixed learning.
        </p>
        <p className="text-xs text-[#695D52]">
          Audio privacy default: microphone streams only after explicit start and raw audio is not
          retained by default.
        </p>
      </div>

      <div>
        <h2 className="font-sans text-xs font-bold uppercase tracking-wider text-[#695D52]">
          Product
        </h2>
        <ul className="mt-3 space-y-2 text-sm">
          <li>
            <Link to="/classroom" className="inline-flex min-h-8 items-center hover:text-[#B43E16]">
              Voice Classroom
            </Link>
          </li>
          <li>
            <Link to="/engineering" className="inline-flex min-h-8 items-center hover:text-[#B43E16]">
              Engineering Telemetry
            </Link>
          </li>
          <li>
            <Link to="/evaluation" className="inline-flex min-h-8 items-center hover:text-[#B43E16]">
              STEM Evaluation Lab
            </Link>
          </li>
          <li>
            <Link to="/settings" className="inline-flex min-h-8 items-center hover:text-[#B43E16]">
              Audio &amp; Theme Settings
            </Link>
          </li>
        </ul>
      </div>

      <div>
        <h2 className="font-sans text-xs font-bold uppercase tracking-wider text-[#695D52]">
          Trust &amp; Access
        </h2>
        <ul className="mt-3 space-y-2 text-sm">
          <li>
            <Link to="/privacy" className="inline-flex min-h-8 items-center hover:text-[#B43E16]">
              Privacy &amp; Microphone Notice
            </Link>
          </li>
          <li>
            <Link to="/signin" className="inline-flex min-h-8 items-center hover:text-[#B43E16]">
              Account Sign In
            </Link>
          </li>
          <li className="text-xs leading-relaxed text-[#695D52] pt-1">
            Accessibility: WCAG AA focus indicators, keyboard navigation, and reduced-motion
            support.
          </li>
        </ul>
      </div>
    </div>
    <div className="border-t border-[#DED7C9] px-4 py-4 text-center text-xs text-[#695D52]">
      Anuvad AI (अनुवाद AI) · HackKumbh ED-02 · Open-architecture WebRTC STEM Tutor
    </div>
  </footer>
);

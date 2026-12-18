import React from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck, MicOff, Lock } from 'lucide-react';
import { SiteHeader } from '../components/layout/SiteHeader';
import { SiteFooter } from '../components/layout/SiteFooter';

export const PrivacyPage: React.FC = () => (
  <div className="min-h-screen bg-[#F5F2E9] text-[#302218]">
    <SiteHeader />
    <main id="main-content" className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
      <span className="inline-flex items-center gap-2 rounded-full border border-[#19794B]/30 bg-[#19794B]/10 px-3.5 py-1 text-xs font-bold text-[#115936]">
        <ShieldCheck className="h-4 w-4" aria-hidden="true" />
        Privacy &amp; Safety Architecture
      </span>
      <h1 className="mt-4 font-editorial text-3xl font-bold sm:text-4xl">
        Privacy, Microphone Access &amp; Student Protection
      </h1>
      <p className="mt-3 text-base leading-relaxed text-[#695D52]">
        Anuvad AI is engineered to minimize student data collection and keep provider credentials
        strictly off the client device.
      </p>

      <div className="mt-8 space-y-5">
        <section className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
          <div className="flex items-center gap-2.5">
            <MicOff className="h-5 w-5 text-[#B43E16]" aria-hidden="true" />
            <h2 className="font-sans text-lg font-bold">Explicit Microphone Activation</h2>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-[#695D52]">
            Browser microphone capture never starts automatically on page load. Audio tracks open
            only after you explicitly click <strong>Start voice session</strong> in the classroom.
            By default (<code className="font-mono text-xs">STORE_RAW_AUDIO=false</code>), raw
            student audio is streamed transiently for real-time transcription and is not written to
            disk or database storage.
          </p>
        </section>

        <section className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
          <div className="flex items-center gap-2.5">
            <Lock className="h-5 w-5 text-[#19794B]" aria-hidden="true" />
            <h2 className="font-sans text-lg font-bold">Authentication &amp; Room Isolation</h2>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-[#695D52]">
            When Google OAuth is enabled via Firebase Authentication, only minimal session profile
            details are verified server-side before issuing a short-lived, room-scoped LiveKit
            token. Conversation history lives transiently in server RAM for active session turns
            and clears when the session ends.
          </p>
        </section>

        <section className="rounded-3xl border border-[#D4AC18] bg-[#F8CF35]/20 p-6">
          <h2 className="font-sans text-lg font-bold text-[#302218]">
            Minors &amp; Public Deployment Notice
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-[#302218]">
            If deployed publicly for secondary-school students under applicable privacy laws
            (such as India&apos;s DPDP Act or institutional school policies), operators must obtain
            verifiable parent or guardian consent before collecting any personal data and complete
            formal legal review. This prototype does not claim legal compliance certification
            without institutional review.
          </p>
        </section>
      </div>

      <div className="mt-8">
        <Link
          to="/classroom"
          className="min-h-11 inline-flex items-center rounded-2xl bg-[#B43E16] px-5 text-sm font-semibold text-[#FFFCF5] hover:bg-[#9C3512]"
        >
          Return to Classroom
        </Link>
      </div>
    </main>
    <SiteFooter />
  </div>
);

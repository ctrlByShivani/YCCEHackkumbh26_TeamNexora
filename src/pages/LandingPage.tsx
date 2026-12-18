import React from 'react';
import { SiteHeader } from '../components/layout/SiteHeader';
import { SiteFooter } from '../components/layout/SiteFooter';
import { HeroSection } from '../components/landing/HeroSection';
import { FeaturesSection } from '../components/landing/FeaturesSection';
import { HowItWorksSection } from '../components/landing/HowItWorksSection';
import { SubjectsSection } from '../components/landing/SubjectsSection';
import { LanguagesAndTechSection } from '../components/landing/LanguagesAndTechSection';

export const LandingPage: React.FC = () => (
  <div className="min-h-screen bg-[#F5F2E9] text-[#302218]">
    <SiteHeader />
    <main id="main-content">
      <HeroSection />
      <FeaturesSection />
      <HowItWorksSection />
      <SubjectsSection />
      <LanguagesAndTechSection />
    </main>
    <SiteFooter />
  </div>
);

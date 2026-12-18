import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Menu, X, ArrowUpRight, LogOut } from 'lucide-react';
import { AnuvadLogo } from '../brand/AnuvadLogo';
import { LocaleSwitcher } from '../ui/LocaleSwitcher';
import { useAppStore } from '../../stores/appStore';
import { getLocaleStrings } from '../../lib/i18n';
import { signOutFirebase } from '../../lib/firebase';

export const SiteHeader: React.FC = () => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const menuBtnRef = useRef<HTMLButtonElement>(null);
  const firstMobileLinkRef = useRef<HTMLAnchorElement>(null);
  const location = useLocation();
  const locale = useAppStore((s) => s.locale);
  const user = useAppStore((s) => s.user);
  const clearAuthSession = useAppStore((s) => s.clearAuthSession);
  const strings = getLocaleStrings(locale);

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname, location.hash]);

  useEffect(() => {
    if (!mobileOpen) return;
    firstMobileLinkRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileOpen(false);
        menuBtnRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileOpen]);

  const handleSignOut = async () => {
    await signOutFirebase();
    clearAuthSession();
  };

  const navItems = [
    { href: '/#how-it-works', label: strings.navHowItWorks },
    { href: '/#features', label: strings.navFeatures },
    { href: '/#languages', label: strings.navLanguages },
    { href: '/#technology', label: strings.navTechnology },
    { to: '/engineering', label: strings.navEngineering },
    { to: '/evaluation', label: strings.navEvaluation },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-[#DED7C9]/80 bg-[#F5F2E9]/95 backdrop-blur-sm">
      <a href="#main-content" className="sr-only-skip">
        Skip to main content
      </a>
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
        <Link to="/" className="rounded-xl focus-visible:outline-3" aria-label="Anuvad AI home">
          <AnuvadLogo />
        </Link>

        <nav aria-label="Primary navigation" className="hidden items-center gap-1 lg:flex">
          {navItems.map((item) =>
            item.to ? (
              <Link
                key={item.label}
                to={item.to}
                className="min-h-11 inline-flex items-center rounded-xl px-3 text-sm font-medium text-[#302218] hover:bg-[#EAE3D4] transition-colors"
              >
                {item.label}
              </Link>
            ) : (
              <a
                key={item.label}
                href={item.href}
                className="min-h-11 inline-flex items-center rounded-xl px-3 text-sm font-medium text-[#302218] hover:bg-[#EAE3D4] transition-colors"
              >
                {item.label}
              </a>
            ),
          )}
        </nav>

        <div className="hidden items-center gap-2.5 lg:flex">
          <LocaleSwitcher />
          {user ? (
            <button
              type="button"
              onClick={handleSignOut}
              className="min-h-11 inline-flex items-center gap-1.5 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-3.5 text-sm font-semibold text-[#302218] hover:bg-[#EFE9DA] cursor-pointer"
              title={`Signed in as ${user.displayName}`}
            >
              <LogOut className="h-4 w-4 text-[#695D52]" aria-hidden="true" />
              <span>Sign out</span>
            </button>
          ) : (
            <Link
              to="/signin"
              className="min-h-11 inline-flex items-center rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 text-sm font-semibold text-[#302218] hover:bg-[#EFE9DA]"
            >
              {strings.signIn}
            </Link>
          )}
          <Link
            to="/classroom"
            className="min-h-11 inline-flex items-center gap-1.5 rounded-2xl bg-[#B43E16] px-4.5 text-sm font-semibold text-[#FFFCF5] hover:bg-[#9C3512] transition-colors"
          >
            <span>{strings.startLearning}</span>
            <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>

        <button
          ref={menuBtnRef}
          type="button"
          className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] text-[#302218] lg:hidden cursor-pointer"
          aria-expanded={mobileOpen}
          aria-controls="mobile-nav-drawer"
          aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
          onClick={() => setMobileOpen((prev) => !prev)}
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div
          id="mobile-nav-drawer"
          role="dialog"
          aria-label="Mobile navigation"
          className="border-t border-[#DED7C9] bg-[#FFFCF5] px-4 py-4 lg:hidden"
        >
          <div className="flex flex-col gap-1.5">
            {navItems.map((item, idx) =>
              item.to ? (
                <Link
                  key={item.label}
                  ref={idx === 0 ? firstMobileLinkRef : undefined}
                  to={item.to}
                  className="min-h-11 flex items-center rounded-xl px-3 text-base font-medium text-[#302218] hover:bg-[#F5F2E9]"
                >
                  {item.label}
                </Link>
              ) : (
                <a
                  key={item.label}
                  ref={idx === 0 ? firstMobileLinkRef : undefined}
                  href={item.href}
                  className="min-h-11 flex items-center rounded-xl px-3 text-base font-medium text-[#302218] hover:bg-[#F5F2E9]"
                >
                  {item.label}
                </a>
              ),
            )}
            <div className="mt-2 flex flex-wrap items-center justify-between gap-3 border-t border-[#DED7C9] pt-3">
              <LocaleSwitcher />
              <div className="flex items-center gap-2">
                {user ? (
                  <button
                    type="button"
                    onClick={handleSignOut}
                    className="min-h-11 rounded-2xl border border-[#DED7C9] px-4 text-sm font-semibold text-[#302218]"
                  >
                    Sign out
                  </button>
                ) : (
                  <Link
                    to="/signin"
                    className="min-h-11 inline-flex items-center rounded-2xl border border-[#DED7C9] px-4 text-sm font-semibold text-[#302218]"
                  >
                    {strings.signIn}
                  </Link>
                )}
                <Link
                  to="/classroom"
                  className="min-h-11 inline-flex items-center gap-1 rounded-2xl bg-[#B43E16] px-4 text-sm font-semibold text-[#FFFCF5]"
                >
                  <span>{strings.startLearning}</span>
                  <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                </Link>
              </div>
            </div>
          </div>
        </div>
      )}
    </header>
  );
};

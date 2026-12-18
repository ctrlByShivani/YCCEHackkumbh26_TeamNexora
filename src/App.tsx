import React, { Suspense, useEffect } from 'react';
import { BrowserRouter, Route, Routes, Navigate } from 'react-router-dom';
import { LandingPage } from './pages/LandingPage';
import { ProtectedRoute } from './components/auth/ProtectedRoute';
import { isFirebaseConfigured, subscribeFirebaseAuth } from './lib/firebase';
import { useAppStore } from './stores/appStore';

const SignInPage = React.lazy(() =>
  import('./pages/SignInPage').then((m) => ({ default: m.SignInPage })),
);
const ClassroomPage = React.lazy(() =>
  import('./pages/ClassroomPage').then((m) => ({ default: m.ClassroomPage })),
);
const EngineeringPage = React.lazy(() =>
  import('./pages/EngineeringPage').then((m) => ({ default: m.EngineeringPage })),
);
const EvaluationPage = React.lazy(() =>
  import('./pages/EvaluationPage').then((m) => ({ default: m.EvaluationPage })),
);
const SettingsPage = React.lazy(() =>
  import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage })),
);
const PrivacyPage = React.lazy(() =>
  import('./pages/PrivacyPage').then((m) => ({ default: m.PrivacyPage })),
);

const RouteFallback: React.FC = () => (
  <div className="flex min-h-screen items-center justify-center bg-[#F5F2E9] text-sm font-medium text-[#302218]">
    Loading studio…
  </div>
);

export const App: React.FC = () => {
  const setAuthUser = useAppStore((s) => s.setAuthUser);
  const setAuthReady = useAppStore((s) => s.setAuthReady);

  useEffect(() => {
    if (!isFirebaseConfigured()) {
      setAuthReady(true);
      return;
    }
    const unsub = subscribeFirebaseAuth(async (fbUser) => {
      if (!fbUser) {
        const current = useAppStore.getState().user;
        if (!current?.isGuest) {
          setAuthUser(null);
        } else {
          setAuthReady(true);
        }
        return;
      }
      const token = await fbUser.getIdToken();
      setAuthUser({
        uid: fbUser.uid,
        displayName: fbUser.displayName ?? 'Student',
        email: fbUser.email,
        photoURL: fbUser.photoURL,
        isGuest: false,
        idToken: token,
      });
    });
    return unsub;
  }, [setAuthUser, setAuthReady]);

  return (
    <BrowserRouter>
      <Suspense fallback={<RouteFallback />}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/signin" element={<SignInPage />} />
          <Route
            path="/classroom"
            element={
              <ProtectedRoute>
                <ClassroomPage />
              </ProtectedRoute>
            }
          />
          <Route path="/engineering" element={<EngineeringPage />} />
          <Route path="/evaluation" element={<EvaluationPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
};

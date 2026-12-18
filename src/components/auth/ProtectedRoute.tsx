import React from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAppStore } from '../../stores/appStore';

interface ProtectedRouteProps {
  children: React.ReactNode;
}

export const ProtectedRoute: React.FC<ProtectedRouteProps> = ({ children }) => {
  const user = useAppStore((s) => s.user);
  const authReady = useAppStore((s) => s.authReady);
  const location = useLocation();

  if (!authReady) {
    return (
      <div className="flex min-h-[60vh] items-center justify-center bg-[#F5F2E9] px-4">
        <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] px-6 py-4 text-sm font-medium text-[#302218]">
          Checking session authentication…
        </div>
      </div>
    );
  }

  if (!user) {
    const target = `${location.pathname}${location.search}`;
    return <Navigate to={`/signin?redirect=${encodeURIComponent(target)}`} replace />;
  }

  return <>{children}</>;
};

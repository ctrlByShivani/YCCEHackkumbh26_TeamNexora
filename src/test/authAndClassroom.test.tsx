import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../components/auth/ProtectedRoute';
import { TranscriptPane } from '../components/classroom/TranscriptPane';
import { SmartboardRenderer } from '../components/classroom/SmartboardRenderer';
import { useAppStore } from '../stores/appStore';

describe('Auth protection, TranscriptPane & SmartboardRenderer', () => {
  it('redirects unauthenticated users from /classroom to /signin with return path', () => {
    useAppStore.getState().clearAuthSession();
    useAppStore.getState().setAuthReady(true);

    render(
      <MemoryRouter initialEntries={['/classroom?topic=dijkstra']}>
        <Routes>
          <Route
            path="/classroom"
            element={
              <ProtectedRoute>
                <div>Secret Classroom</div>
              </ProtectedRoute>
            }
          />
          <Route path="/signin" element={<div>Sign In Redirected</div>} />
        </Routes>
      </MemoryRouter>,
    );

    expect(screen.getByText('Sign In Redirected')).toBeInTheDocument();
  });

  it('never renders cancelled tutor utterances as delivered speech', () => {
    render(
      <TranscriptPane
        entries={[
          {
            id: 's1',
            turnId: 1,
            speaker: 'student',
            text: 'Newton second law kay ahe?',
            isFinal: true,
            timestampMs: 1700000000000,
          },
          {
            id: 't1',
            turnId: 1,
            speaker: 'tutor',
            text: 'Unspoken cancelled text should stay hidden',
            isFinal: true,
            cancelled: true,
            timestampMs: 1700000001000,
          },
          {
            id: 't2',
            turnId: 2,
            speaker: 'tutor',
            text: 'Delivered Marathi reply',
            isFinal: true,
            cancelled: false,
            timestampMs: 1700000002000,
          },
        ]}
      />,
    );

    expect(screen.getByText('Newton second law kay ahe?')).toBeInTheDocument();
    expect(screen.getByText('Delivered Marathi reply')).toBeInTheDocument();
    expect(screen.queryByText(/Unspoken cancelled text/i)).not.toBeInTheDocument();
  });

  it('renders active smartboard items and hides cancelled turn visuals', () => {
    render(
      <SmartboardRenderer
        topicStarterPrompt="Ready"
        items={[
          {
            id: 'b1',
            turnId: 1,
            segmentIndex: 0,
            kind: 'definition',
            title: 'Cancelled Card',
            definition: 'Must not show',
            spokenVisible: false,
            cancelled: true,
            createdAtMs: 1,
          },
          {
            id: 'b2',
            turnId: 2,
            segmentIndex: 0,
            kind: 'diagram',
            title: 'Vector Force Diagram',
            diagramTitle: 'Force Vector',
            diagramPrimitives: [
              { kind: 'axes' },
              { kind: 'vector', x1: 40, y1: 150, x2: 180, y2: 70, label: 'F_net' },
            ],
            spokenVisible: true,
            createdAtMs: 2,
          },
        ]}
      />,
    );

    expect(screen.queryByText('Cancelled Card')).not.toBeInTheDocument();
    expect(screen.getByText('Vector Force Diagram')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Force Vector' })).toBeInTheDocument();
  });
});

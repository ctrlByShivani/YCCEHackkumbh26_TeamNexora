import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { EngineeringPage } from '../pages/EngineeringPage';
import { useAppStore } from '../stores/appStore';

describe('EngineeringPage honest telemetry', () => {
  beforeEach(() => {
    useAppStore.getState().updateTelemetry({
      sampleCount: 0,
      serverTtfaP50Ms: null,
      serverTtfaP95Ms: null,
      browserTtfaP50Ms: null,
      bargeInCutoffP50Ms: null,
      recentTurns: [],
    });
  });

  it('displays Not measured instead of fabricated benchmarks when sampleCount is 0', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new Error('Offline test'));
    render(
      <MemoryRouter>
        <EngineeringPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      const notMeasured = screen.getAllByText('Not measured');
      expect(notMeasured.length).toBeGreaterThanOrEqual(4);
    });
    vi.restoreAllMocks();
  });
});

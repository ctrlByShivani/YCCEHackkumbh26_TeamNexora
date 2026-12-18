import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe('Tutor AI UI Render & Interactive Controls', () => {
  afterEach(() => {
    document.body.innerHTML = '';
    vi.restoreAllMocks();
  });

  it('renders header, controls, live transcript, settings modal, and collapsible diagnostics', () => {
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);

    act(() => {
      root.render(<App />);
    });

    expect(container.textContent).toContain('Tutor AI');
    expect(container.textContent).toContain('Start Conversation');
    expect(container.textContent).toContain('Live Transcript');
    expect(container.textContent).toContain('Developer Diagnostics');

    // Open Settings modal
    const settingsBtn = container.querySelector('button[aria-label="Open settings"]') as HTMLButtonElement;
    expect(settingsBtn).not.toBeNull();
    act(() => {
      settingsBtn.click();
    });

    expect(container.textContent).toContain('Tutor & Audio Settings');
    expect(container.textContent).toContain('Voice Lock (Target Speaker Detection)');

    // Expand Diagnostics panel
    const diagBtn = Array.from(container.querySelectorAll('button')).find((b) =>
      b.textContent?.includes('Developer Diagnostics')
    );
    expect(diagBtn).toBeDefined();
    act(() => {
      diagBtn!.click();
    });
    expect(container.textContent).toContain('Observed Latency Percentiles');

    act(() => {
      root.unmount();
    });
  });
});

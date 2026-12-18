import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { LandingPage } from '../pages/LandingPage';
import { useAppStore } from '../stores/appStore';

describe('LandingPage', () => {
  beforeEach(() => {
    useAppStore.getState().setLocale('en');
  });

  it('renders hero editorial copy, capabilities, illustrative example, and subject links', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      /Big ideas\.\s*In your own\s*language\./i,
    );
    expect(screen.getByText(/Illustrative example — not a live session/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Engineering Target/i).length).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { name: 'Mathematics' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Physics' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Computer Science' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Chemistry' })).toBeInTheDocument();
  });

  it('localizes UI labels when switching to Marathi and Hindi', () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    );

    const marathiButtons = screen.getAllByRole('button', { name: 'मराठी' });
    fireEvent.click(marathiButtons[0]!);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/मोठ्या कल्पना/);

    const hindiButtons = screen.getAllByRole('button', { name: 'हिन्दी' });
    fireEvent.click(hindiButtons[0]!);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/बड़े विचार/);
  });
});

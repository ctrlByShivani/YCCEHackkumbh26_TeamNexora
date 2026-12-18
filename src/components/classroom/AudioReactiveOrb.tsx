import React, { useEffect, useRef } from 'react';
import type { ClassroomState } from '../../types/domain';

interface AudioReactiveOrbProps {
  state: ClassroomState;
  micRmsRef: React.MutableRefObject<number>;
  agentRmsRef: React.MutableRefObject<number>;
  dark?: boolean;
}

const STATE_COLORS: Record<ClassroomState, { ring: string; core: string; label: string }> = {
  idle: { ring: '#DED7C9', core: '#695D52', label: 'Ready to connect' },
  connecting: { ring: '#F8CF35', core: '#B43E16', label: 'Connecting room…' },
  listening: { ring: '#19794B', core: '#19794B', label: 'Listening to you' },
  thinking: { ring: '#F8CF35', core: '#B43E16', label: 'Thinking…' },
  speaking: { ring: '#F36B32', core: '#B43E16', label: 'Tutor speaking' },
  interrupted: { ring: '#3999D1', core: '#134D70', label: 'Interrupted · pivoting' },
  reconnecting: { ring: '#F8CF35', core: '#B43E16', label: 'Reconnecting…' },
  'permission-denied': { ring: '#9E2A2B', core: '#9E2A2B', label: 'Mic permission needed' },
  error: { ring: '#9E2A2B', core: '#9E2A2B', label: 'Connection error' },
};

export const AudioReactiveOrb: React.FC<AudioReactiveOrbProps> = ({
  state,
  micRmsRef,
  agentRmsRef,
  dark = false,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const prefersReduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let rafId = 0;
    let phase = 0;

    const draw = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const size = 220;
      if (canvas.width !== size * dpr) {
        canvas.width = size * dpr;
        canvas.height = size * dpr;
      }
      ctx.save();
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, size, size);

      const cx = size / 2;
      const cy = size / 2;
      const rawRms = state === 'speaking' ? agentRmsRef.current : micRmsRef.current;
      const rms = Math.min(1, Math.max(0, rawRms));
      const palette = STATE_COLORS[state];

      // Outer waveform ring reflecting real WebAudio RMS energy
      const baseRadius = 60;
      const bars = 40;
      ctx.strokeStyle = palette.ring;
      ctx.lineWidth = 3;
      ctx.lineCap = 'round';
      for (let i = 0; i < bars; i++) {
        const angle = (i / bars) * Math.PI * 2 + (prefersReduced ? 0 : phase * 0.4);
        const mod = prefersReduced ? 0.5 : 0.45 + 0.55 * Math.sin(phase * 2.4 + i * 0.6);
        const amp = 4 + rms * 26 * mod;
        const r1 = baseRadius + 6;
        const r2 = r1 + amp;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
        ctx.lineTo(cx + Math.cos(angle) * r2, cy + Math.sin(angle) * r2);
        ctx.stroke();
      }

      // Inner warm core
      const coreRadius = 46 + rms * 10;
      ctx.beginPath();
      ctx.arc(cx, cy, coreRadius, 0, Math.PI * 2);
      ctx.fillStyle = palette.core;
      ctx.fill();

      // Subtle highlight rim
      ctx.beginPath();
      ctx.arc(cx, cy, coreRadius - 6, 0, Math.PI * 2);
      ctx.strokeStyle = dark ? 'rgba(255,252,245,0.22)' : 'rgba(255,252,245,0.35)';
      ctx.lineWidth = 2;
      ctx.stroke();

      ctx.restore();
      if (!prefersReduced) {
        phase += 0.04;
        rafId = requestAnimationFrame(draw);
      }
    };

    draw();
    return () => {
      if (rafId) cancelAnimationFrame(rafId);
    };
  }, [state, micRmsRef, agentRmsRef, dark]);

  const info = STATE_COLORS[state];

  return (
    <div className="flex flex-col items-center">
      <div className="relative flex h-[220px] w-[220px] items-center justify-center">
        <canvas
          ref={canvasRef}
          className="h-[220px] w-[220px]"
          aria-label={`Audio activity indicator: ${info.label}`}
        />
        <span className="pointer-events-none absolute text-center text-xs font-bold uppercase tracking-wider text-[#FFFCF5] max-w-[92px] leading-tight">
          {state}
        </span>
      </div>
      <p
        className={`mt-1 text-sm font-semibold ${dark ? 'text-[#FFFCF5]' : 'text-[#302218]'}`}
        aria-live="polite"
      >
        {info.label}
      </p>
    </div>
  );
};

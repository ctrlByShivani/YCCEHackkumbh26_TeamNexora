import React, { useEffect, useState } from 'react';
import { Code2, BookOpen, Compass, Sigma } from 'lucide-react';
import type { DiagramPrimitive, SmartboardItem } from '../../types/domain';

interface KatexBlockProps {
  latex: string;
}

const KatexBlock: React.FC<KatexBlockProps> = ({ latex }) => {
  const [html, setHtml] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([import('katex'), import('katex/dist/katex.min.css')])
      .then(([katexMod]) => {
        if (!active) return;
        const rendered = katexMod.default.renderToString(latex, {
          displayMode: true,
          throwOnError: false,
          strict: 'ignore',
          trust: false,
        });
        setHtml(rendered);
      })
      .catch(() => {
        if (active) setHtml(null);
      });
    return () => {
      active = false;
    };
  }, [latex]);

  if (!html) {
    return (
      <pre className="overflow-x-auto rounded-xl bg-[#F5F2E9] p-3 font-mono text-sm text-[#302218]">
        {latex}
      </pre>
    );
  }
  return (
    <div
      className="overflow-x-auto rounded-xl bg-[#F5F2E9] px-4 py-3 text-[#302218]"
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
};

const SafeSvgDiagram: React.FC<{ primitives: DiagramPrimitive[]; title: string }> = ({
  primitives,
  title,
}) => (
  <svg
    viewBox="0 0 320 180"
    className="w-full max-w-md rounded-2xl border border-[#DED7C9] bg-[#F5F2E9]"
    role="img"
    aria-label={title}
  >
    <defs>
      <marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
        <path d="M0,0 L6,3 L0,6 Z" fill="#B43E16" />
      </marker>
    </defs>
    {primitives.map((p, idx) => {
      const color = p.color ?? '#302218';
      if (p.kind === 'axes') {
        return (
          <g key={idx} stroke="#695D52" strokeWidth="1.4">
            <line x1="24" y1="150" x2="300" y2="150" />
            <line x1="40" y1="16" x2="40" y2="164" />
          </g>
        );
      }
      if (p.kind === 'vector') {
        return (
          <g key={idx}>
            <line
              x1={p.x1 ?? 40}
              y1={p.y1 ?? 150}
              x2={p.x2 ?? 180}
              y2={p.y2 ?? 60}
              stroke={color}
              strokeWidth="2.8"
              markerEnd="url(#arrow)"
            />
            {p.label && (
              <text
                x={((p.x1 ?? 40) + (p.x2 ?? 180)) / 2 + 6}
                y={((p.y1 ?? 150) + (p.y2 ?? 60)) / 2 - 6}
                fontSize="11"
                fontWeight="700"
                fill="#302218"
              >
                {p.label}
              </text>
            )}
          </g>
        );
      }
      if (p.kind === 'circle' || p.kind === 'node') {
        return (
          <g key={idx}>
            <circle
              cx={p.x1 ?? 160}
              cy={p.y1 ?? 90}
              r={p.r ?? 16}
              fill={p.kind === 'node' ? '#F8CF35' : 'none'}
              stroke={color}
              strokeWidth="2.2"
            />
            {p.label && (
              <text
                x={p.x1 ?? 160}
                y={(p.y1 ?? 90) + 4}
                textAnchor="middle"
                fontSize="11"
                fontWeight="700"
                fill="#302218"
              >
                {p.label}
              </text>
            )}
          </g>
        );
      }
      if (p.kind === 'edge') {
        return (
          <g key={idx}>
            <line
              x1={p.x1 ?? 60}
              y1={p.y1 ?? 90}
              x2={p.x2 ?? 220}
              y2={p.y2 ?? 90}
              stroke={color}
              strokeWidth="2"
            />
            {p.label && (
              <text
                x={((p.x1 ?? 60) + (p.x2 ?? 220)) / 2}
                y={((p.y1 ?? 90) + (p.y2 ?? 90)) / 2 - 6}
                textAnchor="middle"
                fontSize="10"
                fontWeight="600"
                fill="#B43E16"
              >
                {p.label}
              </text>
            )}
          </g>
        );
      }
      if (p.kind === 'curve' && p.points) {
        return (
          <polyline
            key={idx}
            points={p.points}
            fill="none"
            stroke={color}
            strokeWidth="2.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        );
      }
      if (p.kind === 'label' && p.label) {
        return (
          <text
            key={idx}
            x={p.x1 ?? 160}
            y={p.y1 ?? 24}
            fontSize="12"
            fontWeight="700"
            fill={color}
          >
            {p.label}
          </text>
        );
      }
      return null;
    })}
  </svg>
);

interface SmartboardRendererProps {
  items: SmartboardItem[];
  dark?: boolean;
  topicStarterPrompt: string;
}

export const SmartboardRenderer: React.FC<SmartboardRendererProps> = ({
  items,
  dark = false,
  topicStarterPrompt,
}) => {
  const visibleItems = items.filter((item) => item.spokenVisible && !item.cancelled);

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto pr-1">
      {visibleItems.length === 0 ? (
        <div
          className={`flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed p-6 text-center ${
            dark
              ? 'border-[#695D52] bg-[#241A14] text-[#DED7C9]'
              : 'border-[#DED7C9] bg-[#F5F2E9]/70 text-[#695D52]'
          }`}
        >
          <Sigma className="h-8 w-8 text-[#B43E16]" aria-hidden="true" />
          <p className="mt-3 text-sm font-semibold">
            Synchronized Smartboard Ready
          </p>
          <p className="mt-1 max-w-sm text-xs leading-relaxed">
            {topicStarterPrompt} Equations, code snippets and diagrams will appear here as the
            tutor explains each concept.
          </p>
        </div>
      ) : (
        visibleItems.map((item) => (
          <article
            key={item.id}
            className={`rounded-2xl border p-4 ${
              dark
                ? 'border-[#695D52] bg-[#261B15] text-[#FFFCF5]'
                : 'border-[#DED7C9] bg-[#FFFCF5] text-[#302218]'
            }`}
          >
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                {item.kind === 'formula' && <Sigma className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />}
                {item.kind === 'code' && <Code2 className="h-4 w-4 text-[#19794B]" aria-hidden="true" />}
                {item.kind === 'definition' && <BookOpen className="h-4 w-4 text-[#3999D1]" aria-hidden="true" />}
                {item.kind === 'diagram' && <Compass className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />}
                <h3 className="font-sans text-sm font-bold">{item.title}</h3>
              </div>
              <span className="rounded-full bg-[#F8CF35]/30 px-2.5 py-0.5 font-mono text-[11px] font-semibold text-[#302218]">
                Turn #{item.turnId}
              </span>
            </div>

            {item.kind === 'formula' && item.latex && (
              <div className="space-y-2">
                <KatexBlock latex={item.latex} />
                {item.formulaNote && (
                  <p className={`text-xs ${dark ? 'text-[#DED7C9]' : 'text-[#695D52]'}`}>
                    {item.formulaNote}
                  </p>
                )}
              </div>
            )}

            {item.kind === 'code' && item.code && (
              <pre className="overflow-x-auto rounded-xl bg-[#33251D] p-3 font-mono text-xs leading-relaxed text-[#FFFCF5]">
                <code>{item.code}</code>
              </pre>
            )}

            {item.kind === 'definition' && item.definition && (
              <p className="text-sm leading-relaxed">{item.definition}</p>
            )}

            {item.kind === 'diagram' && item.diagramPrimitives && (
              <SafeSvgDiagram
                primitives={item.diagramPrimitives}
                title={item.diagramTitle ?? item.title}
              />
            )}
          </article>
        ))
      )}
    </div>
  );
};

import React, { useRef, useEffect, useState } from 'react';
import { Lang, useTranslation } from '../i18n';

interface ConsolePanelProps {
  lang: Lang;
  logs: string[];
  height: number;
}

function getLogStyle(line: string): React.CSSProperties {
  if (line.startsWith('🟢')) return { color: '#10B981' };
  if (line.startsWith('🟡')) return { color: '#F59E0B' };
  if (line.startsWith('❌') || line.toLowerCase().startsWith('error')) return { color: '#EF4444' };
  if (line.startsWith('[FU]')) return { color: '#3B82F6' };
  if (line.startsWith('[PR]')) return { color: '#06B6D4' };
  if (line.startsWith('Phase') || line.includes('→')) return { color: '#94A3B8' };
  return { color: '#E2E8F0' };
}

export function ConsolePanel({ lang, logs, height }: ConsolePanelProps) {
  const t = useTranslation(lang);
  const bottomRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);
  const [displayLogs, setDisplayLogs] = useState<string[]>([]);

  useEffect(() => {
    setDisplayLogs(logs);
  }, [logs]);

  useEffect(() => {
    if (autoScroll && bottomRef.current) {
      bottomRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [displayLogs, autoScroll]);

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
    setAutoScroll(atBottom);
  };

  const clearLogs = () => setDisplayLogs([]);

  return (
    <div className="flex flex-col" style={{ height }}>
      {/* Header */}
      <div
        className="flex items-center justify-between px-5 py-2 flex-shrink-0"
        style={{ borderBottom: '1px solid #1A2740', background: '#111B2E' }}
      >
        <span className="text-sm font-semibold tracking-wider" style={{ color: '#64748B' }}>
          {t('console_title')}
        </span>
        <div className="flex items-center gap-3">
          <span className="text-sm" style={{ color: '#64748B' }}>{displayLogs.length} lines</span>
          <button
            onClick={clearLogs}
            className="text-sm transition-colors"
            style={{ color: '#64748B' }}
            onMouseEnter={e => (e.currentTarget.style.color = '#E2E8F0')}
            onMouseLeave={e => (e.currentTarget.style.color = '#64748B')}
          >
            {t('clear_console')}
          </button>
        </div>
      </div>

      {/* Log content */}
      <div
        className="flex-1 overflow-y-auto font-mono px-5 pt-3 pb-4 pr-2"
        style={{ background: '#0B1120', fontSize: 14 }}
        onScroll={handleScroll}
      >
        {displayLogs.length === 0 ? (
          <p className="leading-relaxed" style={{ color: '#64748B' }}>// Waiting for output...</p>
        ) : (
          displayLogs.map((line, i) => (
            <div
              key={i}
              className="leading-relaxed hover:bg-white hover:bg-opacity-5 px-1 rounded"
              style={getLogStyle(line)}
            >
              {line || '\u00A0'}
            </div>
          ))
        )}
        <div ref={bottomRef} />
      </div>

      {/* Auto-scroll indicator */}
      {!autoScroll && (
        <div
          className="px-5 py-1.5 text-xs cursor-pointer flex items-center justify-center gap-1"
          style={{ background: '#162033', color: '#64748B', borderTop: '1px solid #1A2740' }}
          onClick={() => {
            setAutoScroll(true);
            bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
          }}
        >
          ↓ Resume auto-scroll
        </div>
      )}
    </div>
  );
}

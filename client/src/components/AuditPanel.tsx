import React from 'react';
import { Lang, useTranslation } from '../i18n';
import { AuditEvent } from '../types';

interface AuditPanelProps {
  lang: Lang;
  events: AuditEvent[];
  height: number;
}

const TYPE_COLORS: Record<string, string> = {
  upload: '#3B82F6',
  start: '#10B981',
  complete: '#10B981',
  error: '#EF4444',
  cancel: '#F59E0B',
  followup: '#06B6D4',
  download: '#10B981',
  phase: '#94A3B8',
};

const TYPE_ICONS: Record<string, string> = {
  upload: '↑',
  start: '▶',
  complete: '✓',
  error: '✗',
  cancel: '■',
  followup: '✦',
  download: '↓',
  phase: '→',
};

export function AuditPanel({ lang, events, height }: AuditPanelProps) {
  const t = useTranslation(lang);

  return (
    <div className="flex flex-col" style={{ height }}>
      {/* Header */}
      <div
        className="flex items-center justify-between px-5 py-2 flex-shrink-0"
        style={{ borderBottom: '1px solid #1A2740', background: '#111B2E' }}
      >
        <span className="text-sm font-semibold tracking-wider" style={{ color: '#64748B' }}>
          {t('audit_title')}
        </span>
        <span className="text-sm" style={{ color: '#64748B' }}>{events.length}</span>
      </div>

      {/* Events list */}
      <div className="flex-1 overflow-y-auto px-4 py-2 pr-2" style={{ background: '#0B1120' }}>
        {events.length === 0 ? (
          <p className="text-xs px-1 py-3" style={{ color: '#64748B' }}>No events yet...</p>
        ) : (
          <div className="flex flex-col gap-2">
            {[...events].reverse().map((ev) => (
              <div
                key={ev.id}
                className="flex items-start gap-2.5 px-3 py-2.5 rounded"
                style={{ background: '#111B2E', border: '1px solid #1A2740' }}
              >
                <span
                  className="w-5 h-5 rounded-full flex items-center justify-center text-xs flex-shrink-0 font-bold mt-0.5"
                  style={{
                    background: (TYPE_COLORS[ev.type] || '#64748B') + '22',
                    color: TYPE_COLORS[ev.type] || '#64748B',
                    fontSize: 10,
                  }}
                >
                  {TYPE_ICONS[ev.type] || '·'}
                </span>
                <div className="flex-1 min-w-0">
                  <p className="text-base leading-relaxed" style={{ color: '#E2E8F0' }}>{ev.message}</p>
                  {ev.detail && (
                    <p className="text-sm mt-0.5 truncate" style={{ color: '#64748B' }}>{ev.detail}</p>
                  )}
                </div>
                <span className="text-xs flex-shrink-0 mt-0.5" style={{ color: '#64748B' }}>{ev.timestamp}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

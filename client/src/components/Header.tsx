import React from 'react';
import { Lang } from '../i18n';

interface HeaderProps {
  lang: Lang;
  setLang: (l: Lang) => void;
  embedded?: boolean;
}

export function Header({ lang, setLang, embedded }: HeaderProps) {
  if (embedded) return null;

  return (
    <header
      style={{ height: 48, background: '#111B2E', borderBottom: '1px solid #1A2740' }}
      className="flex items-center justify-between px-6 flex-shrink-0 z-10"
    >
      <div className="flex items-center gap-4">
        <div
          className="w-7 h-7 rounded flex items-center justify-center text-sm font-bold"
          style={{ background: '#1A2740', color: '#10B981' }}
        >
          CC
        </div>
        <span className="font-semibold text-lg" style={{ color: '#E2E8F0' }}>
          Customs Classifier
        </span>
        <span
          className="text-xs px-2 py-0.5 rounded-full"
          style={{ background: '#162033', color: '#64748B', border: '1px solid #1A2740' }}
        >
          v3
        </span>
      </div>

      <div className="flex items-center gap-4">
        {/* Lang toggle */}
        <div
          className="flex rounded overflow-hidden"
          style={{ border: '1px solid #1A2740' }}
        >
          {(['en', 'ru'] as Lang[]).map((l) => (
            <button
              key={l}
              onClick={() => setLang(l)}
              className="px-2.5 py-1 text-xs font-medium transition-colors"
              style={{
                background: lang === l ? '#1A2740' : 'transparent',
                color: lang === l ? '#E2E8F0' : '#64748B',
              }}
            >
              {l.toUpperCase()}
            </button>
          ))}
        </div>

        {/* Status indicator */}
        <div className="flex items-center gap-1.5 px-2 py-1 rounded" style={{ background: '#162033' }}>
          <div className="w-1.5 h-1.5 rounded-full pulse-dot" style={{ background: '#10B981' }} />
          <span className="text-xs" style={{ color: '#64748B' }}>Live</span>
        </div>
      </div>
    </header>
  );
}

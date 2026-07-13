import React, { useRef } from 'react';
import { Lang, useTranslation } from '../i18n';

interface PreRunPopupProps {
  lang: Lang;
  preRunInstruction: string;
  setPreRunInstruction: (v: string) => void;
  customFilename: string;
  setCustomFilename: (v: string) => void;
  onConfirm: (instruction: string) => void;
  onCancel: () => void;
  filename?: string;
}

const STEPS = ['prerun_step1', 'prerun_step2', 'prerun_step3', 'prerun_step4', 'prerun_step5'];

export function PreRunPopup({
  lang, preRunInstruction, setPreRunInstruction, customFilename, setCustomFilename,
  onConfirm, onCancel, filename,
}: PreRunPopupProps) {
  const t = useTranslation(lang);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const handleConfirm = () => {
    onConfirm(preRunInstruction);
  };

  return (
    <div
      className="fixed inset-0 flex items-center justify-center z-50 fade-in"
      style={{ background: 'rgba(11, 17, 32, 0.85)', backdropFilter: 'blur(4px)' }}
      onClick={(e) => { if (e.target === e.currentTarget) onCancel(); }}
    >
      <div
        className="w-full max-w-xl rounded-card p-5"
        style={{
          background: '#111B2E',
          border: '1px solid #243044',
          maxHeight: '90vh',
          overflowY: 'auto',
        }}
      >
        {/* Header */}
        <div className="flex items-center justify-between mb-4">
          <div>
            <h2 className="text-lg font-semibold" style={{ color: '#E2E8F0' }}>
              {t('prerun_title')}
            </h2>
            {filename && (
              <p className="text-sm mt-0.5 truncate max-w-xs" style={{ color: '#64748B' }}>
                {filename}
              </p>
            )}
          </div>
          <button
            onClick={onCancel}
            className="w-7 h-7 rounded flex items-center justify-center text-sm transition-colors"
            style={{ color: '#64748B', background: '#162033' }}
            onMouseEnter={e => (e.currentTarget.style.color = '#EF4444')}
            onMouseLeave={e => (e.currentTarget.style.color = '#64748B')}
          >
            ×
          </button>
        </div>

        {/* Steps */}
        <div className="mb-4">
          <p className="text-sm mb-3" style={{ color: '#94A3B8' }}>{t('prerun_desc')}</p>
          <div className="flex flex-col gap-2">
            {STEPS.map((key, i) => (
              <div key={key} className="flex items-start gap-3">
                <div
                  className="w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 mt-0.5"
                  style={{ background: '#162033', color: '#10B981', border: '1px solid #1A2740', fontSize: 10 }}
                >
                  {i + 1}
                </div>
                <div className="flex-1">
                  <p className="text-sm" style={{ color: '#E2E8F0' }}>{t(key)}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Output filename */}
        <div className="mb-4">
          <label className="text-sm mb-1.5 block" style={{ color: '#94A3B8' }}>
            {t('controls_filename')} (optional)
          </label>
          <input
            type="text"
            value={customFilename}
            onChange={(e) => setCustomFilename(e.target.value)}
            placeholder="classified_output.xlsx"
            className="w-full text-sm px-3 py-2 rounded-btn"
            style={{
              background: '#162033',
              border: '1px solid #1A2740',
              color: '#E2E8F0',
              outline: 'none',
            }}
            onFocus={e => (e.currentTarget.style.borderColor = '#243044')}
            onBlur={e => (e.currentTarget.style.borderColor = '#1A2740')}
          />
        </div>

        {/* Optional instructions */}
        <div className="mb-4">
          <label className="text-sm mb-1.5 block" style={{ color: '#94A3B8' }}>
            {t('prerun_question')}
          </label>
          <textarea
            ref={inputRef}
            value={preRunInstruction}
            onChange={e => setPreRunInstruction(e.target.value)}
            placeholder={t('prerun_placeholder')}
            rows={3}
            className="w-full text-sm px-3 py-2 rounded-btn"
            style={{
              background: '#162033',
              border: '1px solid #1A2740',
              color: '#E2E8F0',
              outline: 'none',
              resize: 'none',
            }}
            onFocus={e => (e.currentTarget.style.borderColor = '#243044')}
            onBlur={e => (e.currentTarget.style.borderColor = '#1A2740')}
          />
        </div>

        {/* Actions */}
        <div className="flex gap-2">
          <button
            onClick={onCancel}
            className="flex-1 py-2.5 rounded-btn text-sm font-medium transition-colors px-6"
            style={{ background: '#162033', color: '#94A3B8', border: '1px solid #1A2740' }}
            onMouseEnter={e => (e.currentTarget.style.color = '#E2E8F0')}
            onMouseLeave={e => (e.currentTarget.style.color = '#94A3B8')}
          >
            {t('prerun_cancel')}
          </button>
          <button
            onClick={handleConfirm}
            className="flex-1 py-2.5 rounded-btn text-sm font-medium transition-colors px-6"
            style={{ background: '#065F46', color: '#10B981', border: '1px solid #10B98133' }}
            onMouseEnter={e => (e.currentTarget.style.background = '#047857')}
            onMouseLeave={e => (e.currentTarget.style.background = '#065F46')}
          >
            {t('prerun_run')}
          </button>
        </div>
      </div>
    </div>
  );
}

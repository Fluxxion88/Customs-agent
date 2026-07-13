import React from 'react';
import { Lang, useTranslation } from '../i18n';
import { TaskData, PHASE_RANGES } from '../types';
import { getDownloadUrl, getDownloadVersionUrl } from '../services/api';
import { EditableResultsTable } from './EditableResultsTable';

export interface PreviewData {
  headers: string[];
  rows: Record<string, string>[];
  version: number;
  filename?: string;
}

interface CenterPanelProps {
  lang: Lang;
  task: TaskData | null;
  onClassify: () => void;
  onStop: () => void;
  onReset: () => void;
  previewData?: PreviewData | null;
  runId?: number | null;
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
}

function getPhaseProgress(task: TaskData): number {
  const phaseNum = task.phase || '';
  const range = PHASE_RANGES[phaseNum];
  if (!range) return 0;
  const [start, end] = range;
  if (task.progress_total && task.progress_total > 0) {
    const ratio = (task.progress_current || 0) / task.progress_total;
    return start + (end - start) * ratio;
  }
  return start;
}

function EmptyState({ lang }: { lang: Lang }) {
  const t = useTranslation(lang);
  return (
    <div className="flex-1 flex flex-col items-center justify-center gap-6 p-10">
      <div className="w-16 h-16 rounded-xl flex items-center justify-center text-3xl"
        style={{ background: '#162033', border: '1px solid #1A2740' }}>
        📦
      </div>
      <div className="text-center max-w-xs">
        <h2 className="text-2xl font-semibold mb-3" style={{ color: '#E2E8F0' }}>
          {t('empty_title')}
        </h2>
        <div className="flex flex-col gap-3 mt-4">
          {(['empty_step1', 'empty_step2', 'empty_step3'] as const).map((key, i) => (
            <div key={key} className="flex items-center gap-3">
              <div className="w-7 h-7 rounded-full flex items-center justify-center text-sm font-bold flex-shrink-0"
                style={{ background: '#1A2740', color: '#10B981' }}>{i + 1}</div>
              <p className="text-base text-left leading-relaxed" style={{ color: '#94A3B8' }}>{t(key)}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ProgressBar({ pct, phase }: { pct: number; phase: string }) {
  return (
    <div className="px-5 py-2.5" style={{ borderBottom: '1px solid #1A2740' }}>
      <div className="flex items-center justify-between mb-1.5">
        <span className="text-sm" style={{ color: '#94A3B8' }}>Phase {phase}</span>
        <span className="text-sm font-mono" style={{ color: '#10B981' }}>{pct.toFixed(1)}%</span>
      </div>
      <div className="rounded-full overflow-hidden" style={{ height: 4, background: '#162033' }}>
        <div className="h-full progress-shimmer rounded-full transition-all duration-500"
          style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

/** Google Sheets–style table showing real xlsx data */
function SheetsTable({ data, taskFilename }: { data: PreviewData; taskFilename?: string }) {
  // Filter out internal fields from display headers
  const headers = data.headers.filter(h => !h.startsWith('_'));
  const statusKey = headers.find(h => /^(status|статус)$/i.test(h.trim())) ?? '';
  const codeKey = headers.find(h => /tnved|тн.?вэд|hs.?code|^код/i.test(h.trim())) ?? '';
  const displayFilename = data.filename || taskFilename || '';

  const rowBg = (color: string) =>
    color === 'green' ? '#e6f4ea' : color === 'yellow' ? '#fef7e0' : '#ffffff';
  const rowBgAlt = (color: string) =>
    color === 'green' ? '#e6f4ea' : color === 'yellow' ? '#fef7e0' : '#fafafa';

  return (
    <div className="flex-1 flex flex-col min-h-0 overflow-hidden bg-white">
      {/* Info bar */}
      <div
        className="flex items-center gap-3 px-4 py-2 shrink-0 text-sm"
        style={{
          background: '#f8f9fa',
          borderBottom: '1px solid #e0e0e0',
          color: '#5f6368',
        }}
      >
        {displayFilename && (
          <span className="font-medium truncate max-w-xs" style={{ color: '#202124' }} title={displayFilename}>
            {displayFilename}
          </span>
        )}
        {displayFilename && <span style={{ color: '#bdbdbd' }}>•</span>}
        <span>{data.rows.length} rows</span>
        <span style={{ color: '#bdbdbd' }}>×</span>
        <span>{headers.length} columns</span>
        {data.version > 1 && (
          <span
            className="ml-auto text-xs font-semibold px-2 py-0.5 rounded"
            style={{ background: '#e8f0fe', color: '#1a73e8' }}
          >
            v{data.version} — edited by Follow-Up
          </span>
        )}
      </div>

      {/* Table */}
      <div className="flex-1 overflow-auto">
        <table className="w-full border-collapse text-sm" style={{ minWidth: '600px' }}>
          <thead className="sticky top-0 z-10">
            <tr style={{ background: '#f8f9fa', borderBottom: '2px solid #e0e0e0' }}>
              <th
                className="px-3 py-2.5 text-left w-10 shrink-0"
                style={{ color: '#5f6368', fontSize: 11, fontWeight: 600, borderRight: '1px solid #e0e0e0' }}
              >#</th>
              {headers.map(h => (
                <th
                  key={h}
                  className="px-3 py-2.5 text-left whitespace-nowrap"
                  style={{
                    color: '#5f6368',
                    fontSize: 11,
                    fontWeight: 600,
                    borderRight: '1px solid #e0e0e0',
                  }}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((row, i) => {
              const color = (row['_row_color'] as string) || 'white';
              const bg = i % 2 === 0 ? rowBg(color) : rowBgAlt(color);
              return (
                <tr
                  key={i}
                  style={{ borderBottom: '1px solid #e0e0e0', background: bg, cursor: 'default' }}
                  onMouseEnter={e => (e.currentTarget.style.background = '#f1f3f4')}
                  onMouseLeave={e => (e.currentTarget.style.background = bg)}
                >
                  <td
                    className="px-3 py-2 text-center shrink-0"
                    style={{ color: '#9e9e9e', fontSize: 11, background: '#f8f9fa', borderRight: '1px solid #e0e0e0', userSelect: 'none' }}
                  >{i + 1}</td>
                  {headers.map(h => {
                    const val = row[h] ?? '';
                    const isCode = h === codeKey;
                    const isStatus = h === statusKey;
                    return (
                      <td
                        key={h}
                        className="px-3 py-2"
                        style={{
                          color: '#202124',
                          fontSize: 13,
                          borderRight: '1px solid #e0e0e0',
                          maxWidth: 220,
                          overflow: 'hidden',
                        }}
                        title={val}
                      >
                        {isStatus ? (
                          <span className="flex items-center gap-1.5">
                            <span
                              className="w-2 h-2 rounded-full inline-block shrink-0"
                              style={{
                                background: val === 'VERIFIED' ? '#34a853'
                                  : val === 'CONFLICT' ? '#fbbc04'
                                  : '#9e9e9e',
                              }}
                            />
                            <span style={{ fontSize: 11, color: '#5f6368' }}>{val}</span>
                          </span>
                        ) : (
                          <span
                            className="block truncate"
                            style={{
                              fontFamily: isCode ? 'monospace' : undefined,
                              color: isCode ? '#1a73e8' : '#202124',
                              fontWeight: isCode ? 500 : 400,
                            }}
                          >{val}</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function StatusDot({ status }: { status: string }) {
  const color = status === 'VERIFIED' ? '#10B981' : '#F59E0B';
  return (
    <span style={{ display: 'inline-block', width: 14, height: 14, borderRadius: '50%', background: color, flexShrink: 0 }} />
  );
}

export function CenterPanel({ lang, task, onClassify, onStop, onReset, previewData, runId, isFullscreen, onToggleFullscreen }: CenterPanelProps) {
  const t = useTranslation(lang);

  const progressPct = task ? (task.status === 'completed' ? 100 : getPhaseProgress(task)) : 0;
  const isProcessing = task?.status === 'processing' || task?.status === 'queued';
  const isCompleted = task?.status === 'completed';
  const canClassify = task && (task.status === 'uploaded' || task.status === 'failed' || task.status === 'cancelled');

  return (
    <div className="flex flex-col h-full" style={{ background: '#0B1120' }}>
      {/* Action bar */}
      <div
        className="flex items-center justify-between px-5 flex-shrink-0"
        style={{ height: 68, borderBottom: '1px solid #1A2740', background: '#111B2E' }}
      >
        <div className="flex items-center gap-3">
          {task ? (
            <>
              <span className="text-base font-medium truncate max-w-xs" style={{ color: '#E2E8F0' }}>
                {task.filename}
              </span>
              {isCompleted && (
                <div className="flex items-center gap-3 text-base">
                  <span className="flex items-center gap-1.5" style={{ color: '#10B981' }}>
                    <StatusDot status="VERIFIED" />{task.verified}
                  </span>
                  <span className="flex items-center gap-1.5" style={{ color: '#F59E0B' }}>
                    <StatusDot status="CONFLICT" />{task.flagged}
                  </span>
                </div>
              )}
            </>
          ) : (
            <span className="text-base" style={{ color: '#64748B' }}>Customs Classifier</span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {canClassify && (
            <button onClick={onClassify}
              className="px-8 py-3.5 rounded-btn text-lg font-medium transition-colors"
              style={{ background: '#065F46', color: '#10B981', border: '1px solid #10B98133' }}
              onMouseEnter={e => (e.currentTarget.style.background = '#047857')}
              onMouseLeave={e => (e.currentTarget.style.background = '#065F46')}>
              {t('classify_btn')}
            </button>
          )}
          {isProcessing && (
            <button onClick={onStop}
              className="px-8 py-3.5 rounded-btn text-lg font-medium transition-colors"
              style={{ background: '#7F1D1D', color: '#EF4444', border: '1px solid #EF444433' }}
              onMouseEnter={e => (e.currentTarget.style.background = '#991B1B')}
              onMouseLeave={e => (e.currentTarget.style.background = '#7F1D1D')}>
              {t('stop_btn')}
            </button>
          )}
          {isCompleted && task && (() => {
            const dlVersion = previewData?.version ?? 0;
            const dlHref = runId
              ? `/api/runs/${runId}/download/edited`
              : dlVersion > 1
                ? getDownloadVersionUrl(task.task_id, dlVersion)
                : getDownloadUrl(task.task_id);
            return (
              <a href={dlHref} download
                className="px-8 py-3.5 rounded-btn text-lg font-medium transition-colors inline-flex items-center gap-1.5"
                style={{ background: '#065F46', color: '#10B981', border: '1px solid #10B98133', textDecoration: 'none' }}>
                ↓ {t('download_btn')}{!runId && dlVersion > 1 ? ` v${dlVersion}` : ''}
              </a>
            );
          })()}
          {task && !isProcessing && (
            <button onClick={onReset}
              className="px-4 py-2.5 rounded-btn text-sm transition-colors"
              style={{ background: 'transparent', color: '#64748B', border: '1px solid #1A2740' }}
              onMouseEnter={e => (e.currentTarget.style.color = '#E2E8F0')}
              onMouseLeave={e => (e.currentTarget.style.color = '#64748B')}>
              {t('reset_btn')}
            </button>
          )}
        </div>
      </div>

      {/* Progress bar */}
      {isProcessing && <ProgressBar pct={progressPct} phase={task?.phase || '1'} />}

      {/* Content */}
      {!task ? (
        <EmptyState lang={lang} />
      ) : isCompleted && runId ? (
        <EditableResultsTable runId={runId} isFullscreen={isFullscreen} onToggleFullscreen={onToggleFullscreen} />
      ) : previewData && previewData.rows.length > 0 ? (
        <SheetsTable data={previewData} taskFilename={task.filename} />
      ) : (
        <div className="flex-1 flex flex-col items-center justify-center gap-4 p-8">
          {isProcessing ? (
            <>
              <div className="w-10 h-10 rounded-full"
                style={{ border: '2px solid #10B981', borderTopColor: 'transparent', animation: 'spin 1s linear infinite' }} />
              <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
              <p className="text-sm" style={{ color: '#94A3B8' }}>{t('status_processing')}...</p>
            </>
          ) : isCompleted ? (
            /* Completed but preview not loaded yet */
            <div className="flex flex-col items-center gap-3">
              <div className="w-8 h-8 rounded-full"
                style={{ border: '2px solid #64748B', borderTopColor: 'transparent', animation: 'spin 1s linear infinite' }} />
              <p className="text-sm" style={{ color: '#64748B' }}>Loading results...</p>
            </div>
          ) : task.status === 'failed' ? (
            <>
              <div className="text-2xl">❌</div>
              <p className="text-sm text-center" style={{ color: '#EF4444' }}>{task.error || 'Processing failed'}</p>
            </>
          ) : task.status === 'cancelled' ? (
            <p className="text-sm" style={{ color: '#64748B' }}>{t('status_cancelled')}</p>
          ) : (
            <EmptyState lang={lang} />
          )}
        </div>
      )}
    </div>
  );
}

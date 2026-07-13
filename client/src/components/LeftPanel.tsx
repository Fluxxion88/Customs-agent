import React, { useRef, useCallback, useState } from 'react';
import { Lang, useTranslation } from '../i18n';
import { TaskData, VersionInfo, COUNTRIES, getKBFiles } from '../types';
import { uploadFile, getDownloadVersionUrl } from '../services/api';

interface LeftPanelProps {
  lang: Lang;
  tasks: Record<string, TaskData>;
  activeTaskId: string | null;
  setActiveTaskId: (id: string) => void;
  onTaskAdded: (task: TaskData & { task_id: string; filename: string; total_rows: number; has_codes: boolean }) => void;
  onRemoveTask: (id: string) => void;
  onStartTask: (id: string) => void;
  currentCountry: string;
  setCurrentCountry: (c: string) => void;
  currentCodeBase: string;
  setCurrentCodeBase: (b: string) => void;
  taskVersions: Record<string, VersionInfo[]>;
  onSelectVersion: (taskId: string, version: number) => void;
  selectedVersion?: { taskId: string; version: number } | null;
}

const STATUS_COLOR: Record<string, string> = {
  uploaded:   '#3B82F6',
  queued:     '#F59E0B',
  processing: '#06B6D4',
  completed:  '#10B981',
  failed:     '#EF4444',
  cancelled:  '#64748B',
};

function statusDot(status: TaskData['status']) {
  const color = STATUS_COLOR[status] ?? '#64748B';
  const pulse = status === 'processing';
  return (
    <span
      className={`w-2.5 h-2.5 rounded-full shrink-0 inline-block${pulse ? ' animate-pulse' : ''}`}
      style={{ background: color }}
    />
  );
}

export function LeftPanel({
  lang, tasks, activeTaskId, setActiveTaskId,
  onTaskAdded, onRemoveTask, onStartTask,
  currentCountry, setCurrentCountry, currentCodeBase, setCurrentCodeBase,
  taskVersions, onSelectVersion, selectedVersion,
}: LeftPanelProps) {
  const t = useTranslation(lang);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dropRef = useRef<HTMLDivElement>(null);
  const [expandedTasks, setExpandedTasks] = useState<Record<string, boolean>>({});

  const toggleExpand = (id: string) =>
    setExpandedTasks(prev => ({ ...prev, [id]: !prev[id] }));

  const handleUpload = useCallback(async (file: File) => {
    try {
      const result = await uploadFile(file, '', currentCodeBase);
      const newId = result.task_id;
      onTaskAdded({
        task_id: newId,
        filename: result.filename || file.name,
        status: 'uploaded',
        total_rows: result.row_count || 0,
        processed_rows: 0,
        verified: 0,
        flagged: 0,
        elapsed_seconds: 0,
        code_base: currentCodeBase,
        phase: '',
        error: '',
        logs: [],
        has_codes: result.has_codes,
      });
      setExpandedTasks(prev => ({ ...prev, [newId]: true }));
    } catch (err) {
      console.error('Upload failed:', err);
    }
  }, [currentCodeBase, onTaskAdded]);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    dropRef.current?.classList.remove('border-dr-accent-blue');
    const file = e.dataTransfer.files[0];
    if (file && file.name.endsWith('.xlsx')) handleUpload(file);
  }, [handleUpload]);

  const taskList = Object.values(tasks);
  const topCountries = COUNTRIES.slice(0, 10);

  return (
    <div className="flex flex-col h-full overflow-hidden" style={{ background: '#111B2E' }}>
      {/* FILES section */}
      <div className="flex flex-col flex-1 min-h-0 pt-4 px-4">
        <div className="flex items-center justify-between mb-3 px-0">
          <span className="text-sm font-semibold tracking-wider" style={{ color: '#64748B' }}>
            {t('files_title')}
          </span>
          <span className="text-sm" style={{ color: '#64748B' }}>{taskList.length}/3</span>
        </div>

        {/* Project list */}
        <div className="flex flex-col flex-1 overflow-y-auto mb-3 -mx-1">
          {taskList.length === 0 ? (
            <p className="text-xs text-center py-3 px-1" style={{ color: '#64748B' }}>{t('no_files')}</p>
          ) : (
            taskList.map(task => {
              const isActive = activeTaskId === task.task_id;
              const isExpanded = !!expandedTasks[task.task_id];
              const versions = taskVersions[task.task_id] || [];
              const latestVersion = Math.max(0, ...versions.map(v => v.version));

              return (
                <div key={task.task_id} className="mb-0.5">
                  {/* Project header row */}
                  <div
                    className="flex items-center gap-2 px-3 py-2.5 cursor-pointer rounded transition-all select-none"
                    style={{
                      background: isActive ? '#1A2740' : 'transparent',
                      borderLeft: `2px solid ${isActive ? '#3B82F6' : 'transparent'}`,
                    }}
                    onClick={() => {
                      setActiveTaskId(task.task_id);
                      toggleExpand(task.task_id);
                    }}
                  >
                    {/* Expand arrow */}
                    <span
                      className="text-xs flex-shrink-0 transition-transform duration-150"
                      style={{
                        color: '#64748B',
                        transform: isExpanded ? 'rotate(0deg)' : 'rotate(-90deg)',
                        display: 'inline-block',
                      }}
                    >▼</span>

                    {/* Status dot */}
                    {statusDot(task.status)}

                    {/* Name + meta */}
                    <div className="flex-1 min-w-0">
                      <div
                        className="truncate text-sm font-medium"
                        style={{ color: isActive ? '#E2E8F0' : '#94A3B8' }}
                        title={task.filename}
                      >
                        {task.filename}
                      </div>
                      <div className="flex items-center gap-2 mt-0.5">
                        <span className="text-xs" style={{ color: '#64748B' }}>
                          {task.total_rows} rows
                        </span>
                        {task.status === 'completed' && (
                          <>
                            <span className="text-xs" style={{ color: '#10B981' }}>{task.verified}✓</span>
                            <span className="text-xs" style={{ color: '#F59E0B' }}>{task.flagged}!</span>
                          </>
                        )}
                      </div>
                    </div>

                    {/* Status badge */}
                    <span
                      className="text-[10px] font-semibold px-1.5 py-0.5 rounded-full shrink-0"
                      style={{
                        background: (STATUS_COLOR[task.status] ?? '#64748B') + '22',
                        color: STATUS_COLOR[task.status] ?? '#64748B',
                      }}
                    >
                      {t(`status_${task.status}`)}
                    </span>

                    {/* Delete button */}
                    <button
                      onClick={e => { e.stopPropagation(); onRemoveTask(task.task_id); }}
                      className="text-xs px-1 py-0.5 rounded flex-shrink-0 transition-colors"
                      style={{ color: '#64748B', background: 'transparent' }}
                      onMouseEnter={e => (e.currentTarget.style.color = '#EF4444')}
                      onMouseLeave={e => (e.currentTarget.style.color = '#64748B')}
                      title="Remove"
                    >✕</button>
                  </div>

                  {/* Expanded file list */}
                  {isExpanded && (
                    <div className="pl-6 pr-2 pb-1.5 space-y-0.5">
                      {/* Input file */}
                      <div
                        className="flex items-center gap-2 px-2 py-1 rounded text-xs"
                        style={{ color: '#64748B' }}
                      >
                        <span>📥</span>
                        <span className="truncate flex-1" title={task.filename}>{task.filename}</span>
                        <span className="flex-shrink-0 text-[10px]" style={{ color: '#64748B' }}>input</span>
                      </div>

                      {/* Processing progress bar */}
                      {task.status === 'processing' && (
                        <div className="px-2 py-1">
                          <div className="rounded-full overflow-hidden" style={{ height: 2, background: '#1A2740' }}>
                            <div
                              className="h-full progress-shimmer rounded-full"
                              style={{
                                width: task.progress_total
                                  ? `${((task.progress_current ?? 0) / task.progress_total) * 100}%`
                                  : '30%',
                              }}
                            />
                          </div>
                        </div>
                      )}

                      {/* Output versions */}
                      {versions.map(v => {
                        const isLatest = v.version === latestVersion;
                        const isSelected = selectedVersion?.taskId === task.task_id &&
                          selectedVersion?.version === v.version;
                        return (
                          <button
                            key={v.version}
                            onClick={e => { e.stopPropagation(); onSelectVersion(task.task_id, v.version); }}
                            className="w-full flex items-center gap-2 px-2 py-1 rounded text-xs text-left transition-all"
                            style={{
                              background: isSelected ? '#1A2E4A' : isLatest ? '#162033' : 'transparent',
                              border: isSelected ? '1px solid #3B82F6' : isLatest ? '1px solid #243044' : '1px solid transparent',
                              color: isSelected ? '#E2E8F0' : isLatest ? '#94A3B8' : '#64748B',
                            }}
                            title={v.change || v.filename}
                          >
                            <span>📄</span>
                            <span className="truncate flex-1">{v.filename}</span>
                            {isLatest ? (
                              <span
                                className="flex-shrink-0 text-[10px] font-bold px-1.5 py-0.5 rounded"
                                style={{ background: '#1D4ED822', color: '#3B82F6' }}
                              >
                                LATEST
                              </span>
                            ) : (
                              <span className="flex-shrink-0 text-[10px]" style={{ color: '#64748B' }}>
                                v{v.version}
                              </span>
                            )}
                            <a
                              href={getDownloadVersionUrl(task.task_id, v.version)}
                              download
                              onClick={e => e.stopPropagation()}
                              className="flex-shrink-0 text-[10px] px-1 rounded transition-colors"
                              style={{ color: '#64748B', textDecoration: 'none' }}
                              onMouseEnter={e => (e.currentTarget.style.color = '#10B981')}
                              onMouseLeave={e => (e.currentTarget.style.color = '#64748B')}
                              title={`Download v${v.version}`}
                            >↓</a>
                          </button>
                        );
                      })}

                      {/* Classify button if uploaded */}
                      {(task.status === 'uploaded' || task.status === 'failed' || task.status === 'cancelled') && (
                        <button
                          onClick={e => { e.stopPropagation(); onStartTask(task.task_id); }}
                          className="w-full text-xs py-1.5 rounded mt-0.5 transition-colors font-medium"
                          style={{
                            background: '#065F4611',
                            color: '#10B981',
                            border: '1px solid #10B98133',
                          }}
                          onMouseEnter={e => (e.currentTarget.style.background = '#065F4622')}
                          onMouseLeave={e => (e.currentTarget.style.background = '#065F4611')}
                        >
                          ▷ {t('classify_btn')}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>

        {/* Drop zone */}
        {taskList.length < 3 && (
          <div
            ref={dropRef}
            onClick={() => fileInputRef.current?.click()}
            onDrop={handleDrop}
            onDragOver={e => { e.preventDefault(); dropRef.current && (dropRef.current.style.borderColor = '#3B82F6'); }}
            onDragLeave={() => { dropRef.current && (dropRef.current.style.borderColor = '#243044'); }}
            className="rounded-btn flex flex-col items-center justify-center cursor-pointer transition-all py-5 px-2 text-center mb-4"
            style={{ border: '1px dashed #243044', minHeight: 64 }}
          >
            <div className="text-xl mb-1">+</div>
            <p className="text-xs" style={{ color: '#64748B' }}>{t('drop_xlsx')}</p>
          </div>
        )}
        <input
          ref={fileInputRef}
          type="file"
          accept=".xlsx"
          className="hidden"
          onChange={e => {
            const file = e.target.files?.[0];
            if (file) handleUpload(file);
            e.target.value = '';
          }}
        />
      </div>

      {/* Divider */}
      <div style={{ height: 1, background: '#1A2740', margin: '0 16px' }} />

      {/* KNOWLEDGE BASE */}
      <div className="p-4">
        <p className="text-sm font-semibold tracking-wider mb-3" style={{ color: '#64748B' }}>
          {t('kb_title')}
        </p>
        <div className="flex flex-col gap-2">
          {getKBFiles(currentCodeBase).map(f => (
            <div
              key={f.name}
              className="flex items-center justify-between px-3 py-2 rounded"
              style={{ background: '#162033', border: '1px solid #1A2740' }}
            >
              <div className="flex items-center gap-2 min-w-0">
                <span style={{ color: '#06B6D4', fontSize: 12 }}>■</span>
                <span className="text-base truncate" style={{ color: '#94A3B8' }}>{f.name}</span>
              </div>
              {f.size && <span className="text-sm flex-shrink-0" style={{ color: '#64748B' }}>{f.size}</span>}
            </div>
          ))}
        </div>
      </div>

      {/* Divider */}
      <div style={{ height: 1, background: '#1A2740', margin: '0 16px' }} />

      {/* CONTROLS */}
      <div className="p-4">
        <p className="text-sm font-semibold tracking-wider mb-3" style={{ color: '#64748B' }}>
          {t('controls_title')}
        </p>
        <div className="mb-3">
          <p className="text-sm mb-2" style={{ color: '#64748B' }}>{t('controls_country')}</p>
          <div className="flex flex-wrap gap-1.5">
            {topCountries.map(c => (
              <div key={c.code} className="tooltip">
                <button
                  onClick={() => { if (c.supported) { setCurrentCountry(c.code); setCurrentCodeBase(c.base); } }}
                  disabled={!c.supported}
                  className="px-3 py-2 rounded text-base transition-colors"
                  style={{
                    background: currentCountry === c.code ? '#1A2740' : 'transparent',
                    color: currentCountry === c.code ? '#E2E8F0' : c.supported ? '#94A3B8' : '#64748B',
                    border: `1px solid ${currentCountry === c.code ? '#243044' : '#1A2740'}`,
                    opacity: c.supported ? 1 : 0.5,
                    cursor: c.supported ? 'pointer' : 'not-allowed',
                  }}
                >
                  {c.flag} {c.code}
                </button>
                {!c.supported && <span className="tooltip-text">{t('country_coming_soon')}</span>}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

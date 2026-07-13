import React, { useState, useCallback, useEffect, useRef } from 'react';
import { Lang } from './i18n';
import { TaskData, AuditEvent, Message, COUNTRIES } from './types';
import { Header } from './components/Header';
import { LeftPanel } from './components/LeftPanel';
import { CenterPanel } from './components/CenterPanel';
import { RightPanel } from './components/RightPanel';
import { PreRunPopup } from './components/PreRunPopup';
import { useSSE } from './hooks/useSSE';
import { useResize } from './hooks/useResize';
import { startTask, cancelTask, deleteTask, previewFile, getTaskVersions, listTasks } from './services/api';
import { VersionInfo } from './types';
import { PreviewData } from './components/CenterPanel';

// Access control
const ACCESS_KEY = 'dr-access-2026';

function checkAccess(): boolean {
  const params = new URLSearchParams(window.location.search);
  return params.get('key') === ACCESS_KEY;
}

function isEmbedded(): boolean {
  const params = new URLSearchParams(window.location.search);
  return params.get('embedded') === 'true';
}

function newAuditId() {
  return `ev_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
}

function nowTimestamp() {
  return new Date().toLocaleTimeString();
}

function AccessDenied() {
  return (
    <div
      className="flex items-center justify-center h-full"
      style={{ background: '#0B1120', color: '#94A3B8' }}
    >
      <div className="text-center">
        <div className="text-4xl mb-4">🔒</div>
        <p className="text-lg font-semibold mb-2" style={{ color: '#E2E8F0' }}>
          Access Restricted
        </p>
        <p className="text-sm" style={{ color: '#94A3B8' }}>
          Access this service through the portal
        </p>
      </div>
    </div>
  );
}

const SESSION_ID = `session_${Date.now()}`;

export default function App() {
  const hasAccess = checkAccess();
  const embedded = isEmbedded();

  // Tasks
  const [tasks, setTasks] = useState<Record<string, TaskData>>({});
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);

  const fetchLatestRunId = useCallback(() => {
    fetch('/api/runs/latest')
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data?.run_id) setLatestRunId(data.run_id);
      })
      .catch(() => {});
  }, []);

  const handleSetActiveTaskId = useCallback((id: string) => {
    setActiveTaskId(id);
    // Clear preview and runId when switching tasks so stale data isn't shown
    setPreviewData(null);
    setLatestRunId(null);
    // Auto-load preview if the task is already completed
    setTasks(prev => {
      const task = prev[id];
      if (task?.status === 'completed') {
        previewFile(id, 0).then(preview =>
          setPreviewData({ headers: preview.headers, rows: preview.rows, version: preview.version, filename: preview.filename })
        ).catch(console.error);
        if (task.run_id) {
          setLatestRunId(task.run_id);
        } else {
          fetchLatestRunId();
        }
      }
      return prev;
    });
  }, [fetchLatestRunId]);

  // Panel sizes
  const [leftWidth, setLeftWidth] = useState(280);
  const [rightWidth, setRightWidth] = useState(340);

  // UI state
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [showPreRunPopup, setShowPreRunPopup] = useState(false);
  const [lang, setLang] = useState<Lang>(() => {
    const p = new URLSearchParams(window.location.search).get('lang');
    return p === 'ru' || p === 'en' ? p : 'en';
  });
  const [currentCountry, setCurrentCountry] = useState('LT');
  const [currentCodeBase, setCurrentCodeBase] = useState('eu');
  const [customFilename, setCustomFilename] = useState('');
  const [preRunInstruction, setPreRunInstruction] = useState('');

  // Follow-up
  const [followupMessages, setFollowupMessages] = useState<Message[]>([]);
  const [followupInput, setFollowupInput] = useState('');
  const [isFollowupProcessing, setIsFollowupProcessing] = useState(false);

  // Project versions (from SessionManager, populated after task completes or followup edits)
  const [taskVersions, setTaskVersions] = useState<Record<string, VersionInfo[]>>({});

  // Preview data for the center table (loaded from /api/preview after followup edits)
  const [previewData, setPreviewData] = useState<PreviewData | null>(null);

  // DB run_id for the latest completed pipeline run (enables editable table)
  const [latestRunId, setLatestRunId] = useState<number | null>(null);

  // Audit trail
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);

  // Polling intervals for processing tasks (SSE backup)
  const pollingRef = useRef<Record<string, ReturnType<typeof setInterval>>>({});

  const addAudit = useCallback((type: AuditEvent['type'], message: string, detail?: string, taskId?: string) => {
    setAuditEvents(prev => [...prev, {
      id: newAuditId(),
      timestamp: nowTimestamp(),
      type,
      message,
      detail,
      taskId,
    }]);
  }, []);

  // ── Polling helpers ──────────────────────────────────────────────

  const stopPolling = useCallback((taskId: string) => {
    if (pollingRef.current[taskId]) {
      clearInterval(pollingRef.current[taskId]);
      delete pollingRef.current[taskId];
    }
  }, []);

  const startPolling = useCallback((taskId: string) => {
    if (pollingRef.current[taskId]) return; // already running
    pollingRef.current[taskId] = setInterval(async () => {
      try {
        const all = await listTasks();
        const t = all.find((x: any) => x.task_id === taskId);
        if (!t) { stopPolling(taskId); return; }

        setTasks(prev => {
          const existing = prev[taskId];
          if (!existing) return prev;
          return {
            ...prev,
            [taskId]: {
              ...existing,
              status: t.status,
              verified: t.verified ?? existing.verified,
              flagged: t.flagged ?? existing.flagged,
              total_rows: t.total_rows ?? existing.total_rows,
              progress_current: t.progress?.current ?? existing.progress_current,
              progress_total: t.progress?.total ?? existing.progress_total,
              phase: t.phase ?? existing.phase,
              run_id: t.run_id ?? existing.run_id,
            },
          };
        });

        if (t.versions?.length) {
          setTaskVersions(prev => ({ ...prev, [taskId]: t.versions }));
        }

        if (t.status === 'completed' || t.status === 'failed' || t.status === 'cancelled') {
          stopPolling(taskId);
          if (t.status === 'completed' && t.has_output) {
            previewFile(taskId, 0).then(preview =>
              setPreviewData({ headers: preview.headers, rows: preview.rows, version: preview.version, filename: preview.filename })
            ).catch(console.error);
            if (t.run_id) {
              setLatestRunId(t.run_id);
            } else {
              fetchLatestRunId();
            }
          }
        }
      } catch { /* network error — keep polling */ }
    }, 10000);
  }, [stopPolling]);

  // ── Restore tasks from backend on mount ──────────────────────────

  useEffect(() => {
    listTasks().then((all: any[]) => {
      if (!all.length) return;
      const restored: Record<string, TaskData> = {};
      let firstId: string | null = null;
      let firstProcessingId: string | null = null;

      for (const t of all) {
        restored[t.task_id] = {
          task_id: t.task_id,
          filename: t.filename,
          status: t.status,
          total_rows: t.total_rows ?? 0,
          processed_rows: t.processed_rows ?? 0,
          verified: t.verified ?? 0,
          flagged: t.flagged ?? 0,
          elapsed_seconds: t.elapsed_seconds ?? 0,
          code_base: t.code_base ?? 'eu',
          phase: t.phase ?? '',
          error: t.error ?? '',
          logs: t.last_logs ?? [],
          progress_current: t.progress?.current,
          progress_total: t.progress?.total,
          has_codes: false,
          run_id: t.run_id ?? null,
        };
        if (!firstId) firstId = t.task_id;
        if (!firstProcessingId && t.status === 'processing') firstProcessingId = t.task_id;

        if (t.versions?.length) {
          setTaskVersions(prev => ({ ...prev, [t.task_id]: t.versions }));
        }
        if (t.status === 'processing') startPolling(t.task_id);
      }

      setTasks(restored);

      // Activate first processing task, otherwise first task
      const activateId = firstProcessingId ?? firstId;
      if (activateId) {
        setActiveTaskId(activateId);
        const activatedTask = restored[activateId];
        if (activatedTask?.status === 'completed') {
          previewFile(activateId, 0).then(preview =>
            setPreviewData({ headers: preview.headers, rows: preview.rows, version: preview.version, filename: preview.filename })
          ).catch(console.error);
          if (activatedTask.run_id) {
            setLatestRunId(activatedTask.run_id);
          } else {
            fetchLatestRunId();
          }
        }
      }
    }).catch(console.error);

    // Cleanup polling on unmount
    return () => {
      Object.keys(pollingRef.current).forEach(id => clearInterval(pollingRef.current[id]));
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Resize handles
  const leftResize = useResize({
    min: 220,
    max: 400,
    onResize: setLeftWidth,
  });

  const rightResize = useResize({
    min: 200,
    max: 450,
    onResize: (size) => setRightWidth(size),
  });

  const activeTask = activeTaskId ? tasks[activeTaskId] ?? null : null;

  useEffect(() => {
    const handler = (e: MessageEvent) => {
      if (e.data?.type === 'dr-set-lang' && (e.data.lang === 'en' || e.data.lang === 'ru')) {
        setLang(e.data.lang);
      }
    };
    window.addEventListener('message', handler);
    return () => window.removeEventListener('message', handler);
  }, []);

  // Handle country change
  const handleCountryChange = useCallback((code: string) => {
    const country = COUNTRIES.find(c => c.code === code);
    if (country) {
      setCurrentCountry(code);
      setCurrentCodeBase(country.base);
    }
  }, []);

  // Handle task added (after upload)
  const handleTaskAdded = useCallback((task: TaskData) => {
    setTasks(prev => ({ ...prev, [task.task_id]: task }));
    setActiveTaskId(task.task_id);
    addAudit('upload', `Uploaded: ${task.filename}`, `${task.total_rows} rows`, task.task_id);
  }, [addAudit]);

  // Remove task
  const handleRemoveTask = useCallback(async (id: string) => {
    try {
      await deleteTask(id);
    } catch {}
    setTasks(prev => {
      const next = { ...prev };
      delete next[id];
      return next;
    });
    if (activeTaskId === id) {
      setActiveTaskId(null);
    }
  }, [activeTaskId]);

  // Start classification - shows pre-run popup
  const handleStartTask = useCallback((id: string) => {
    setActiveTaskId(id);
    setShowPreRunPopup(true);
  }, []);

  // Confirm start after pre-run popup
  const handleConfirmStart = useCallback(async (instruction: string) => {
    setShowPreRunPopup(false);
    if (!activeTaskId) return;

    // Reset stale preview when starting fresh classification
    setPreviewData(null);

    try {
      await startTask(activeTaskId, instruction || undefined, customFilename || undefined);
      setTasks(prev => ({
        ...prev,
        [activeTaskId]: { ...prev[activeTaskId], status: 'processing', logs: [] },
      }));
      addAudit('start', `Started classification`, instruction || undefined, activeTaskId);
      startPolling(activeTaskId);
    } catch (err) {
      console.error('Start failed:', err);
    }
  }, [activeTaskId, addAudit, customFilename]);

  // Load versions from SessionManager for a task
  const loadTaskVersions = useCallback(async (taskId: string) => {
    if (!taskId) return;
    try {
      const ctx = await getTaskVersions(taskId);
      setTaskVersions(prev => ({ ...prev, [taskId]: ctx.versions ?? [] }));
    } catch (e) {
      console.error('Failed to load versions:', e);
    }
  }, []);

  // Called by FollowUpPanel when a skill successfully edits the file
  const handleFollowupFileUpdate = useCallback(async (taskId: string, _newVersion: number) => {
    if (!taskId) return;
    try {
      // Refresh versions list — always update, even if empty
      const ctx = await getTaskVersions(taskId);
      setTaskVersions(prev => ({ ...prev, [taskId]: ctx.versions ?? [] }));
      // Refresh table preview (load latest version)
      const preview = await previewFile(taskId, 0);
      setPreviewData({ headers: preview.headers, rows: preview.rows, version: preview.version, filename: preview.filename });
    } catch (e) {
      console.error('File update refresh failed:', e);
    }
  }, []);

  // Stop task
  const handleStop = useCallback(async () => {
    if (!activeTaskId) return;
    try {
      await cancelTask(activeTaskId);
      setTasks(prev => ({
        ...prev,
        [activeTaskId]: { ...prev[activeTaskId], status: 'cancelled' },
      }));
      stopPolling(activeTaskId);
      addAudit('cancel', 'Processing stopped by user', undefined, activeTaskId);
    } catch (err) {
      console.error('Cancel failed:', err);
    }
  }, [activeTaskId, addAudit]);

  // Reset task (set back to uploaded)
  const handleReset = useCallback(() => {
    if (!activeTaskId) return;
    setLatestRunId(null);
    setTasks(prev => ({
      ...prev,
      [activeTaskId]: {
        ...prev[activeTaskId],
        status: 'uploaded',
        logs: [],
        verified: 0,
        flagged: 0,
        processed_rows: 0,
        progress_current: 0,
        progress_total: 0,
        error: '',
        elapsed_seconds: 0,
        phase: '',
      },
    }));
  }, [activeTaskId]);

  // SSE connection for active task
  useSSE(
    activeTask?.status === 'processing' || activeTask?.status === 'queued' ? activeTaskId : null,
    {
      onLog: (line) => {
        if (!activeTaskId) return;
        setTasks(prev => {
          const task = prev[activeTaskId];
          if (!task) return prev;
          return { ...prev, [activeTaskId]: { ...task, logs: [...task.logs, line] } };
        });
      },
      onProgress: (data) => {
        if (!activeTaskId) return;
        setTasks(prev => {
          const task = prev[activeTaskId];
          if (!task) return prev;
          return {
            ...prev,
            [activeTaskId]: {
              ...task,
              progress_current: data.current,
              progress_total: data.total,
              verified: data.verified ?? task.verified,
              flagged: data.flagged ?? task.flagged,
              phase: data.phase ?? task.phase,
            },
          };
        });
      },
      onComplete: (data) => {
        if (!activeTaskId) return;
        const completedRunId: number | null = data.run_id ?? null;
        setTasks(prev => {
          const task = prev[activeTaskId];
          if (!task) return prev;
          return {
            ...prev,
            [activeTaskId]: {
              ...task,
              status: 'completed',
              verified: data.verified,
              flagged: data.flagged,
              elapsed_seconds: data.elapsed_seconds,
              total_rows: data.total,
              run_id: completedRunId,
            },
          };
        });
        addAudit('complete', `Classification complete`, `${data.verified} verified, ${data.flagged} flagged`, activeTaskId);
        stopPolling(activeTaskId);
        // Load version 1 from SessionManager with a short delay so backend has time to write it
        setTimeout(() => {
          loadTaskVersions(activeTaskId);
          previewFile(activeTaskId, 0).then(preview =>
            setPreviewData({ headers: preview.headers, rows: preview.rows, version: preview.version, filename: preview.filename })
          ).catch(console.error);
          if (completedRunId) {
            setLatestRunId(completedRunId);
          } else {
            fetchLatestRunId();
          }
        }, 1500);
      },
      onError: (line) => {
        if (!activeTaskId) return;
        setTasks(prev => {
          const task = prev[activeTaskId];
          if (!task) return prev;
          const isCancelled = line.includes('stopped') || line.includes('cancel');
          return {
            ...prev,
            [activeTaskId]: {
              ...task,
              status: isCancelled ? 'cancelled' : 'failed',
              error: line,
            },
          };
        });
        stopPolling(activeTaskId);
        addAudit('error', line, undefined, activeTaskId);
      },
    }
  );

  // Timer for elapsed_seconds during processing
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  useEffect(() => {
    if (activeTask?.status === 'processing') {
      const start = Date.now() - (activeTask.elapsed_seconds || 0) * 1000;
      timerRef.current = setInterval(() => {
        setTasks(prev => {
          if (!activeTaskId) return prev;
          const task = prev[activeTaskId];
          if (!task || task.status !== 'processing') return prev;
          return { ...prev, [activeTaskId]: { ...task, elapsed_seconds: (Date.now() - start) / 1000 } };
        });
      }, 1000);
    } else {
      if (timerRef.current) clearInterval(timerRef.current);
    }
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, [activeTask?.status, activeTaskId]);

  if (!hasAccess) {
    return <AccessDenied />;
  }

  return (
    <div className="flex flex-col h-full" style={{ background: '#0B1120' }}>
      <Header lang={lang} setLang={setLang} embedded={embedded} />

      {/* 3-column layout */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        {/* Left panel — hidden in fullscreen */}
        {!isFullscreen && (
          <>
            <div
              className="flex-shrink-0 overflow-hidden"
              style={{ width: leftWidth, borderRight: '1px solid #1A2740' }}
            >
              <LeftPanel
                lang={lang}
                tasks={tasks}
                activeTaskId={activeTaskId}
                setActiveTaskId={handleSetActiveTaskId}
                onTaskAdded={handleTaskAdded}
                onRemoveTask={handleRemoveTask}
                onStartTask={handleStartTask}
                currentCountry={currentCountry}
                setCurrentCountry={handleCountryChange}
                currentCodeBase={currentCodeBase}
                setCurrentCodeBase={setCurrentCodeBase}
                taskVersions={taskVersions}
                selectedVersion={
                  previewData && activeTaskId && previewData.version > 0
                    ? { taskId: activeTaskId, version: previewData.version }
                    : null
                }
                onSelectVersion={async (_taskId, _version) => {
                  if (_taskId !== activeTaskId) {
                    setActiveTaskId(_taskId);
                    setPreviewData(null);
                  }
                  try {
                    const preview = await previewFile(_taskId, _version);
                    setPreviewData({ headers: preview.headers, rows: preview.rows, version: preview.version, filename: preview.filename });
                  } catch (e) {
                    console.error('Version preview load failed:', e);
                  }
                }}
              />
            </div>

            {/* Drag handle: left / center */}
            <div
              className="drag-handle flex-shrink-0"
              style={{ width: 3 }}
              onMouseDown={(e) => leftResize.onMouseDown(e, leftWidth)}
            />
          </>
        )}

        {/* Center panel */}
        <div className="flex-1 min-w-0 overflow-hidden">
          <CenterPanel
            lang={lang}
            task={activeTask}
            onClassify={() => activeTaskId && handleStartTask(activeTaskId)}
            onStop={handleStop}
            onReset={handleReset}
            previewData={previewData}
            runId={latestRunId}
            isFullscreen={isFullscreen}
            onToggleFullscreen={() => setIsFullscreen(v => !v)}
          />
        </div>

        {/* Right panel — hidden in fullscreen */}
        {!isFullscreen && (
          <>
            {/* Drag handle: center / right */}
            <div
              className="drag-handle flex-shrink-0"
              style={{ width: 3 }}
              onMouseDown={(e) => rightResize.onMouseDown(e, rightWidth)}
            />

            <div
              className="flex-shrink-0 overflow-hidden"
              style={{ width: rightWidth, borderLeft: '1px solid #1A2740' }}
            >
              <RightPanel
                lang={lang}
                task={activeTask}
                tasks={tasks}
                activeTaskId={activeTaskId}
                auditEvents={auditEvents}
                messages={followupMessages}
                setMessages={setFollowupMessages}
                followupInput={followupInput}
                setFollowupInput={setFollowupInput}
                isFollowupProcessing={isFollowupProcessing}
                setIsFollowupProcessing={setIsFollowupProcessing}
                sessionId={activeTaskId || SESSION_ID}
                onFileUpdated={handleFollowupFileUpdate}
                runId={latestRunId}
              />
            </div>
          </>
        )}
      </div>

      {/* Pre-Run Popup */}
      {showPreRunPopup && (
        <PreRunPopup
          lang={lang}
          preRunInstruction={preRunInstruction}
          setPreRunInstruction={setPreRunInstruction}
          customFilename={customFilename}
          setCustomFilename={setCustomFilename}
          onConfirm={handleConfirmStart}
          onCancel={() => setShowPreRunPopup(false)}
          filename={activeTask?.filename}
        />
      )}
    </div>
  );
}

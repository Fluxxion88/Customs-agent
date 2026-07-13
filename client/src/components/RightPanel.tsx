import React, { useRef, useState, useCallback, useEffect } from 'react';
import { Lang, useTranslation } from '../i18n';
import { TaskData, AuditEvent, Message } from '../types';
import { ConsolePanel } from './ConsolePanel';
import { AuditPanel } from './AuditPanel';
import { ExpertFeedbackPanel } from './ExpertFeedbackPanel';
import { LearningMetrics } from './LearningMetrics';
import { CorrectionsUpload } from './CorrectionsUpload';
import { getDownloadUrl } from '../services/api';

interface RightPanelProps {
  lang: Lang;
  task: TaskData | null;
  tasks: Record<string, TaskData>;
  activeTaskId: string | null;
  auditEvents: AuditEvent[];
  messages: Message[];
  setMessages: React.Dispatch<React.SetStateAction<Message[]>>;
  followupInput: string;
  setFollowupInput: (v: string) => void;
  isFollowupProcessing: boolean;
  setIsFollowupProcessing: (v: boolean) => void;
  sessionId: string;
  onFileUpdated?: (taskId: string, newVersion: number) => void;
  runId: number | null;
}

function StatsBlock({ tasks, task }: { tasks: Record<string, TaskData>; task: TaskData | null }) {
  const allTasksList = Object.values(tasks);
  const totalRows = allTasksList.reduce((s, t) => s + (t.total_rows || 0), 0);
  const totalVerified = allTasksList.reduce((s, t) => s + (t.verified || 0), 0);
  const totalFlagged = allTasksList.reduce((s, t) => s + (t.flagged || 0), 0);
  const totalDone = allTasksList.filter(t => t.status === 'completed').length;
  const totalPct = allTasksList.length > 0 ? Math.round((totalDone / allTasksList.length) * 100) : 0;
  const totalCount = totalVerified + totalFlagged;
  const totalVPct = totalCount > 0 ? (totalVerified / totalCount) * 100 : 0;
  const totalFPct = totalCount > 0 ? (totalFlagged / totalCount) * 100 : 0;

  const curRows = task?.total_rows || 0;
  const curVerified = task?.verified || 0;
  const curFlagged = task?.flagged || 0;
  const curPct = task?.status === 'completed' ? 100 :
    (task?.progress_total && task.progress_total > 0
      ? Math.round(((task.progress_current || 0) / task.progress_total) * 100) : 0);
  const curCount = curVerified + curFlagged;
  const curVPct = curCount > 0 ? (curVerified / curCount) * 100 : 0;
  const curFPct = curCount > 0 ? (curFlagged / curCount) * 100 : 0;

  return (
    <div
      className="flex-shrink-0 px-5 py-3"
      style={{ borderBottom: '1px solid #1A2740', background: '#111B2E' }}
    >
      <div className="grid grid-cols-2 gap-4">
        {/* TOTAL */}
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider mb-1" style={{ color: '#64748B' }}>Total</div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold" style={{ color: '#E2E8F0' }}>{totalRows}</span>
            <span className="text-sm font-bold" style={{ color: '#10B981' }}>{totalPct}%</span>
          </div>
          <div className="flex gap-3 text-sm mt-1">
            <span style={{ color: '#10B981' }}>● {totalVerified}</span>
            <span style={{ color: '#F59E0B' }}>● {totalFlagged}</span>
          </div>
          <div className="h-1.5 rounded-full overflow-hidden flex mt-2" style={{ background: '#1A2740' }}>
            <div style={{ width: `${totalVPct}%`, background: '#10B981' }} />
            <div style={{ width: `${totalFPct}%`, background: '#F59E0B' }} />
          </div>
        </div>

        {/* CURRENT FILE */}
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider mb-1" style={{ color: '#64748B' }}>Current File</div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold" style={{ color: '#E2E8F0' }}>{curRows}</span>
            <span className="text-sm font-bold" style={{ color: '#10B981' }}>{curPct}%</span>
          </div>
          <div className="flex gap-3 text-sm mt-1">
            <span style={{ color: '#10B981' }}>● {curVerified}</span>
            <span style={{ color: '#F59E0B' }}>● {curFlagged}</span>
          </div>
          <div className="h-1.5 rounded-full overflow-hidden flex mt-2" style={{ background: '#1A2740' }}>
            <div style={{ width: `${curVPct}%`, background: '#10B981' }} />
            <div style={{ width: `${curFPct}%`, background: '#F59E0B' }} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function RightPanel({
  lang, task, tasks, activeTaskId, auditEvents,
  messages, setMessages, followupInput, setFollowupInput,
  isFollowupProcessing, setIsFollowupProcessing, sessionId,
  onFileUpdated, runId,
}: RightPanelProps) {
  const t = useTranslation(lang);
  const containerRef = useRef<HTMLDivElement>(null);
  const topRef = useRef<HTMLDivElement>(null);
  const [totalH, setTotalH] = useState(0);
  const [topH, setTopH] = useState(130);

  const [ratios, setRatios] = useState({ a: 0.5, b: 0.5 });
  const [feedbackExpanded, setFeedbackExpanded] = useState(false);
  const FEEDBACK_COMPACT_H = 100;

  // Click outside overlay collapses it
  useEffect(() => {
    if (!feedbackExpanded) return;
    function onMouseDown(e: MouseEvent) {
      const target = e.target as Node;
      // Any element marked data-feedback-area is inside the feedback UI
      const feedbackEls = document.querySelectorAll('[data-feedback-area]');
      for (const el of feedbackEls) {
        if (el.contains(target)) return;
      }
      setFeedbackExpanded(false);
    }
    const timer = setTimeout(() => {
      document.addEventListener('mousedown', onMouseDown);
    }, 100);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', onMouseDown);
    };
  }, [feedbackExpanded]);

  // Esc collapses overlay
  useEffect(() => {
    if (!feedbackExpanded) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setFeedbackExpanded(false);
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [feedbackExpanded]);

  useEffect(() => {
    const obs = new ResizeObserver(entries => {
      for (const entry of entries) {
        setTotalH(entry.contentRect.height);
      }
    });
    if (containerRef.current) obs.observe(containerRef.current);
    return () => obs.disconnect();
  }, []);

  useEffect(() => {
    const obs = new ResizeObserver(entries => {
      for (const entry of entries) {
        setTopH(entry.contentRect.height);
      }
    });
    if (topRef.current) obs.observe(topRef.current);
    return () => obs.disconnect();
  }, []);

  const startDrag = useCallback(() => (e: React.MouseEvent) => {
    e.preventDefault();
    const startY = e.clientY;
    const startRatios = { ...ratios };

    const onMove = (ev: MouseEvent) => {
      if (!containerRef.current) return;
      const h = containerRef.current.getBoundingClientRect().height;
      if (h === 0) return;
      const delta = (ev.clientY - startY) / h;
      const MIN = 0.10;
      setRatios(() => {
        const newA = Math.max(MIN, Math.min(1 - MIN, startRatios.a + delta));
        return { a: newA, b: 1 - newA };
      });
    };

    const onUp = () => {
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
    };

    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
  }, [ratios]);

  const STATS_H = topH;
  const logs = task?.logs || [];
  const HANDLE_H = 3;
  const EXPORT_H = task?.status === 'completed' ? 54 : 0;

  // Console + Audit share everything above the fixed feedback compact strip
  const available = Math.max(0, totalH - STATS_H - HANDLE_H - EXPORT_H - FEEDBACK_COMPACT_H);
  const hConsole = Math.round(available * ratios.a);
  const hAudit = Math.max(80, available - hConsole);

  return (
    <div
      ref={containerRef}
      className="flex flex-col h-full overflow-hidden"
      style={{ background: '#111B2E', position: 'relative' }}
    >
      {/* Stats / Learning metrics (measured together for dynamic height) */}
      <div ref={topRef} className="flex-shrink-0">
        <LearningMetrics currentRunId={runId ?? null} />
        {false && (
          <div style={{ borderTop: '1px solid #1A2740' }}>
            <CorrectionsUpload />
          </div>
        )}
      </div>

      {/* Console */}
      <ConsolePanel lang={lang} logs={logs} height={hConsole} />

      {/* Drag handle: console / audit */}
      <div
        className="drag-handle drag-handle-v flex-shrink-0"
        style={{ height: HANDLE_H, cursor: 'row-resize' }}
        onMouseDown={startDrag()}
      />

      {/* Audit */}
      <AuditPanel lang={lang} events={auditEvents} height={hAudit} />

      {/* Feedback compact strip (always visible, fixed height) */}
      <div data-feedback-area style={{ position: 'relative', flexShrink: 0, visibility: feedbackExpanded ? 'hidden' : 'visible' }}>
        <ExpertFeedbackPanel
          mode="compact"
          onFocusInput={() => setFeedbackExpanded(true)}
        />
      </div>

      {/* Feedback overlay (expanded, absolute over console/audit) */}
      {feedbackExpanded && (
        <div
          data-feedback-area
          style={{
            position: 'absolute',
            top: STATS_H,
            bottom: EXPORT_H,
            left: 0,
            right: 0,
            background: '#0B1120',
            borderTop: '1px solid #1A2740',
            borderBottom: '1px solid #1A2740',
            boxShadow: '0 -4px 20px rgba(0,0,0,0.4)',
            zIndex: 20,
            display: 'flex',
            flexDirection: 'column',
          }}
        >
          <ExpertFeedbackPanel mode="expanded" />
        </div>
      )}

      {/* Export button */}
      {task?.status === 'completed' && (
        <div
          className="px-4 py-3 flex-shrink-0"
          style={{ borderTop: '1px solid #1A2740' }}
        >
          <a
            href={runId ? `/api/runs/${runId}/download/edited` : getDownloadUrl(task.task_id)}
            download
            className="flex items-center justify-center gap-2 w-full py-2 rounded-btn text-base font-medium transition-colors"
            style={{
              background: '#065F46',
              color: '#10B981',
              border: '1px solid #10B98133',
              textDecoration: 'none',
            }}
            onMouseEnter={e => ((e.currentTarget as HTMLAnchorElement).style.background = '#047857')}
            onMouseLeave={e => ((e.currentTarget as HTMLAnchorElement).style.background = '#065F46')}
          >
            ↓ {t('export_btn')} XLSX
          </a>
        </div>
      )}
    </div>
  );
}

import React, { useRef, useEffect } from 'react';
import { Lang, useTranslation } from '../i18n';
import { Message, Plan } from '../types';
import { followupChat, approvePlan } from '../services/api';

interface FollowUpPanelProps {
  lang: Lang;
  height: number;
  messages: Message[];
  setMessages: React.Dispatch<React.SetStateAction<Message[]>>;
  input: string;
  setInput: (v: string) => void;
  isProcessing: boolean;
  setIsProcessing: (v: boolean) => void;
  taskId: string | null;
  sessionId: string;
  onDownloadVersion?: (version: number) => void;
  onExpand?: () => void;
  onCollapse?: () => void;
  onFileUpdated?: (taskId: string, newVersion: number) => void;
}

function MessageBubble({
  msg,
  lang,
  sessionId,
  onPlanAction,
}: {
  msg: Message;
  lang: Lang;
  sessionId: string;
  onPlanAction: (planId: string, approved: boolean) => void;
}) {
  const t = useTranslation(lang);
  const isUser = msg.role === 'user';

  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div
        className="max-w-full rounded-btn px-4 py-3"
        style={{
          background: isUser ? '#1A2740' : '#162033',
          border: `1px solid ${isUser ? '#243044' : '#1A2740'}`,
          maxWidth: '88%',
        }}
      >
        {msg.isPrerun && (
          <div className="text-xs mb-1.5 font-medium" style={{ color: '#06B6D4' }}>[Pre-run]</div>
        )}
        <p className="text-base leading-relaxed" style={{ color: '#E2E8F0', whiteSpace: 'pre-wrap' }}>
          {msg.content}
        </p>

        {/* Plan block */}
        {msg.plan && msg.plan.approved === undefined && (
          <div
            className="mt-3 rounded p-3"
            style={{ background: '#0B1120', border: '1px solid #243044' }}
          >
            <p className="text-xs font-medium mb-2" style={{ color: '#94A3B8' }}>
              {t('followup_plan_title')}
            </p>
            <div className="flex flex-col gap-1.5 mb-3">
              {msg.plan.steps.map((step, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="text-xs font-bold flex-shrink-0" style={{ color: '#3B82F6' }}>{i + 1}.</span>
                  <span className="text-xs leading-relaxed" style={{ color: '#94A3B8' }}>
                    {typeof step === 'string' ? step : (step as any).description || JSON.stringify(step)}
                  </span>
                </div>
              ))}
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => onPlanAction(msg.plan!.plan_id, true)}
                className="flex-1 py-1.5 rounded text-xs font-medium transition-colors"
                style={{ background: '#065F46', color: '#10B981' }}
              >
                {t('followup_confirm')}
              </button>
              <button
                onClick={() => onPlanAction(msg.plan!.plan_id, false)}
                className="flex-1 py-1.5 rounded text-xs transition-colors"
                style={{ background: '#1A2740', color: '#64748B' }}
              >
                {t('followup_cancel')}
              </button>
            </div>
          </div>
        )}

        {msg.plan?.approved !== undefined && (
          <div className="mt-2">
            <span
              className="text-xs px-2 py-0.5 rounded"
              style={{
                background: msg.plan.approved ? '#065F46' : '#1A2740',
                color: msg.plan.approved ? '#10B981' : '#64748B',
              }}
            >
              {msg.plan.approved ? '✓ Applied' : '✗ Rejected'}
            </span>
          </div>
        )}

        <p className="text-xs mt-1.5" style={{ color: '#64748B' }}>{msg.timestamp}</p>
      </div>
    </div>
  );
}

export function FollowUpPanel({
  lang, height, messages, setMessages, input, setInput,
  isProcessing, setIsProcessing, taskId, sessionId,
  onExpand, onCollapse, onFileUpdated,
}: FollowUpPanelProps) {
  const t = useTranslation(lang);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSend = async () => {
    if (!input.trim() || isProcessing) return;
    const userMsg: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: input.trim(),
      timestamp: new Date().toLocaleTimeString(),
    };
    setMessages(prev => [...prev, userMsg]);
    // Bug 1 fix: expand follow-up section on first/collapsed message
    onExpand?.();
    setInput('');
    setIsProcessing(true);

    try {
      const response = await followupChat(sessionId, userMsg.content, taskId || undefined);
      const assistantMsg: Message = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: response.message || response.reply || 'OK',
        timestamp: new Date().toLocaleTimeString(),
        plan: response.plan || (response.action?.plan ?? undefined),
      };
      setMessages(prev => [...prev, assistantMsg]);

      // Notify parent when a skill was successfully executed (file changed)
      // Use taskId if available, fall back to sessionId (both should be the active task ID)
      const effectiveTaskId = taskId || sessionId;
      if (
        response.action?.type === 'executed' &&
        response.action?.result?.success &&
        effectiveTaskId
      ) {
        const newVersion = response.action.result.new_version;
        onFileUpdated?.(effectiveTaskId, newVersion ?? 0);
      }
    } catch (err) {
      setMessages(prev => [...prev, {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: `Error: ${err instanceof Error ? err.message : 'Unknown error'}`,
        timestamp: new Date().toLocaleTimeString(),
      }]);
    } finally {
      setIsProcessing(false);
    }
  };

  const handlePlanAction = async (planId: string, approved: boolean) => {
    // Mark plan as approved/cancelled in UI immediately
    setMessages(prev => prev.map(m =>
      m.plan?.plan_id === planId
        ? { ...m, plan: { ...m.plan!, approved } }
        : m
    ));
    try {
      const result = await approvePlan(sessionId, planId, approved);
      // Bug 3 fix: show actual result from skill execution after plan approval
      if (approved) {
        const r = result?.result;
        const content = r
          ? (r.success
              ? `✅ ${r.changes_summary} (v${r.new_version})`
              : `❌ ${r.error || 'Execution failed'}`)
          : (result?.message || '✅ Applied');
        setMessages(prev => [...prev, {
          id: Date.now().toString(),
          role: 'assistant' as const,
          content,
          timestamp: new Date().toLocaleTimeString(),
        }]);
        // Refresh versions list and preview table after successful plan execution
        if (r?.success) {
          const effectiveTaskId = taskId || sessionId;
          if (effectiveTaskId) {
            onFileUpdated?.(effectiveTaskId, r.new_version ?? 0);
          }
        }
      }
    } catch (err) {
      console.error('Plan action failed:', err);
      setMessages(prev => [...prev, {
        id: Date.now().toString(),
        role: 'assistant' as const,
        content: `❌ Plan execution error: ${err instanceof Error ? err.message : 'Unknown error'}`,
        timestamp: new Date().toLocaleTimeString(),
      }]);
    }
  };

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="flex flex-col overflow-hidden" style={{ height }}>
      {/* Header */}
      <div
        className="flex items-center justify-between px-5 py-2 flex-shrink-0"
        style={{ borderBottom: '1px solid #1A2740', background: '#111B2E' }}
      >
        <span className="text-sm font-semibold tracking-wider" style={{ color: '#64748B' }}>
          {t('followup_title')}
        </span>
        <div className="flex items-center gap-2">
          {isProcessing && (
            <span className="text-sm pulse-dot" style={{ color: '#06B6D4' }}>{t('followup_processing')}</span>
          )}
          <button
            onClick={() => onCollapse?.()}
            title="Collapse"
            className="text-xs px-1.5 py-0.5 rounded transition-colors"
            style={{ color: '#64748B', background: 'transparent' }}
            onMouseEnter={e => ((e.currentTarget as HTMLButtonElement).style.color = '#94A3B8')}
            onMouseLeave={e => ((e.currentTarget as HTMLButtonElement).style.color = '#64748B')}
          >▼</button>
        </div>
      </div>

      {/* Messages — Bug 2 fix: min-h-0 required for flex-1 to constrain height */}
      <div
        className="flex-1 overflow-y-auto min-h-0 px-4 py-3 pr-2"
        style={{ background: '#0B1120' }}
      >
        {messages.length === 0 ? (
          <p className="text-sm text-center py-3" style={{ color: '#64748B' }}>
            Ask about classification results or request changes...
          </p>
        ) : (
          <div className="flex flex-col gap-4 mt-1">
            {messages.map(msg => (
              <MessageBubble
                key={msg.id}
                msg={msg}
                lang={lang}
                sessionId={sessionId}
                onPlanAction={handlePlanAction}
              />
            ))}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div
        className="px-4 py-3 flex-shrink-0"
        style={{ borderTop: '1px solid #1A2740', background: '#111B2E' }}
      >
        <div className="flex gap-2 items-end">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKey}
            placeholder={t('followup_placeholder')}
            disabled={isProcessing}
            rows={1}
            className="flex-1 text-base px-3 py-2 rounded-btn"
            style={{
              background: '#162033',
              border: '1px solid #1A2740',
              color: '#E2E8F0',
              outline: 'none',
              minHeight: 36,
              maxHeight: 80,
              resize: 'none',
            }}
            onFocus={e => (e.currentTarget.style.borderColor = '#243044')}
            onBlur={e => (e.currentTarget.style.borderColor = '#1A2740')}
          />
          <button
            onClick={handleSend}
            disabled={isProcessing || !input.trim()}
            className="px-3 py-2 rounded-btn text-base font-medium transition-colors flex-shrink-0"
            style={{
              background: input.trim() && !isProcessing ? '#065F46' : '#0B1120',
              color: input.trim() && !isProcessing ? '#10B981' : '#64748B',
              border: '1px solid #1A2740',
              cursor: input.trim() && !isProcessing ? 'pointer' : 'not-allowed',
              minHeight: 36,
            }}
          >
            →
          </button>
        </div>
      </div>
    </div>
  );
}

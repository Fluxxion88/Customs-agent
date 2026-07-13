import React, { useEffect, useRef, useState, useCallback } from 'react';

interface FeedbackFile {
  id: number;
  filename: string;
  file_size: number | null;
}

interface FeedbackItem {
  id: number;
  note: string;
  created_at: string | null;
  files: FeedbackFile[];
}

interface ExpertFeedbackPanelProps {
  mode: 'compact' | 'expanded';
  onFocusInput?: () => void;
}

function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

export function ExpertFeedbackPanel({ mode, onFocusInput }: ExpertFeedbackPanelProps) {
  const [items, setItems] = useState<FeedbackItem[]>([]);
  const [note, setNote] = useState('');
  const [status, setStatus] = useState('');
  const [statusOk, setStatusOk] = useState(true);
  const [sending, setSending] = useState(false);
  const [fileCount, setFileCount] = useState(0);
  const [fileBtnHover, setFileBtnHover] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const filesRef = useRef<HTMLInputElement>(null);
  const listEndRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const res = await fetch('/api/feedback');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: FeedbackItem[] = await res.json();
      setItems(data.slice(0, 5).reverse());
    } catch {
      // silent — stale list is fine
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 30000);
    return () => clearInterval(id);
  }, [load]);

  useEffect(() => {
    listEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [items]);

  // Auto-grow textarea
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 200) + 'px';
  }, [note]);

  // Auto-focus when switching to expanded
  useEffect(() => {
    if (mode === 'expanded') {
      const el = textareaRef.current;
      if (el) {
        el.focus();
        const v = el.value;
        el.setSelectionRange(v.length, v.length);
      }
    }
  }, [mode]);

  const handleSend = async () => {
    const text = note.trim();
    if (!text) {
      setStatus('Введите текст заметки');
      setStatusOk(false);
      return;
    }
    setSending(true);
    setStatus('Отправляю...');
    setStatusOk(true);
    const fd = new FormData();
    fd.append('note', text);
    const fileInput = filesRef.current;
    if (fileInput?.files) {
      for (const f of Array.from(fileInput.files)) fd.append('files', f);
    }
    try {
      const res = await fetch('/api/feedback', { method: 'POST', body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error((err as any).detail || `HTTP ${res.status}`);
      }
      setNote('');
      if (fileInput) fileInput.value = '';
      setFileCount(0);
      setStatus('✓ Сохранено');
      setStatusOk(true);
      setTimeout(() => setStatus(''), 2000);
      load();
    } catch (e) {
      setStatus(`✗ Ошибка: ${e instanceof Error ? e.message : 'Unknown'}`);
      setStatusOk(false);
    } finally {
      setSending(false);
    }
  };

  const handleDelete = async (id: number) => {
    if (!confirm('Удалить эту заметку?')) return;
    try {
      await fetch(`/api/feedback/${id}`, { method: 'DELETE' });
      load();
    } catch {
      // ignore
    }
  };

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div
      className={`expert-feedback expert-feedback-${mode}`}
      style={
        mode === 'expanded'
          ? { display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }
          : { display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', height: 100, flexShrink: 0, overflow: 'hidden' }
      }
    >
      {/* Header + History — only in expanded */}
      {mode === 'expanded' && (
        <>
          <div
            className="flex items-center px-5 py-2 flex-shrink-0"
            style={{ borderBottom: '1px solid #1A2740', background: '#111B2E' }}
          >
            <span className="text-sm font-semibold tracking-wider" style={{ color: '#64748B' }}>
              📝 Заметки эксперта системе
            </span>
          </div>

          <div
            className="flex-1 overflow-y-auto min-h-0 px-4 py-3 pr-2"
            style={{ background: '#0B1120' }}
          >
            {items.length === 0 ? (
              <p className="text-sm text-center py-3" style={{ color: '#64748B' }}>
                Заметок пока нет
              </p>
            ) : (
              <div className="flex flex-col gap-3 mt-1">
                {items.map(fb => {
                  const dt = fb.created_at ? new Date(fb.created_at) : null;
                  const timeStr = dt
                    ? dt.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
                    : '—';
                  const dateStr = dt
                    ? dt.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })
                    : '—';
                  return (
                    <div
                      key={fb.id}
                      className="rounded-btn px-4 py-3"
                      style={{ background: '#162033', border: '1px solid #1A2740' }}
                    >
                      <div className="flex items-start justify-between gap-2 mb-1">
                        <span className="text-xs" style={{ color: '#64748B' }}>
                          {dateStr} {timeStr}
                        </span>
                        <button
                          onClick={() => handleDelete(fb.id)}
                          title="Удалить"
                          className="text-xs flex-shrink-0"
                          style={{ background: 'none', border: 'none', color: '#EF4444', cursor: 'pointer', padding: 0 }}
                        >
                          ✕
                        </button>
                      </div>
                      <p
                        className="text-base leading-relaxed"
                        style={{ color: '#E2E8F0', whiteSpace: 'pre-wrap', margin: 0 }}
                        dangerouslySetInnerHTML={{ __html: escapeHtml(fb.note) }}
                      />
                      {fb.files.length > 0 && (
                        <div
                          className="mt-2 pt-2 flex flex-wrap gap-2"
                          style={{ borderTop: '1px solid #1A2740' }}
                        >
                          {fb.files.map(f => (
                            <a
                              key={f.id}
                              href={`/api/feedback/${fb.id}/files/${f.id}`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs"
                              style={{ color: '#60A5FA', textDecoration: 'none' }}
                            >
                              📎 {f.filename}
                            </a>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
            <div ref={listEndRef} />
          </div>
        </>
      )}

      {/* Input row — always visible */}
      <div
        className="px-4 py-3 flex-shrink-0"
        style={{ borderTop: mode === 'expanded' ? '1px solid #1A2740' : 'none', background: '#111B2E' }}
      >
        <div className="flex gap-1.5 items-end">
          <input
            ref={filesRef}
            type="file"
            multiple
            style={{ display: 'none' }}
            onChange={e => setFileCount(e.currentTarget.files?.length ?? 0)}
          />

          <button
            type="button"
            title="Прикрепить файлы"
            onClick={() => filesRef.current?.click()}
            onMouseEnter={() => setFileBtnHover(true)}
            onMouseLeave={() => setFileBtnHover(false)}
            style={{
              width: 36,
              minHeight: 38,
              borderRadius: 6,
              background: fileBtnHover ? 'rgba(255,255,255,0.10)' : 'rgba(255,255,255,0.05)',
              border: '1px solid rgba(255,255,255,0.12)',
              color: fileCount > 0 ? '#10B981' : (fileBtnHover ? '#E2E8F0' : '#64748B'),
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 20,
              padding: 0,
              flexShrink: 0,
              transition: 'all 0.15s ease',
            }}
          >
            +
          </button>

          <textarea
            ref={textareaRef}
            value={note}
            onChange={e => setNote(e.target.value)}
            onKeyDown={handleKey}
            placeholder="Опишите наблюдение или ошибку... (Enter — отправить)"
            disabled={sending}
            rows={1}
            className="flex-1 text-base px-3 py-2 rounded-btn"
            style={{
              background: '#162033',
              border: '1px solid #1A2740',
              color: '#E2E8F0',
              outline: 'none',
              minHeight: 38,
              maxHeight: 200,
              resize: 'none',
              overflow: 'hidden',
              lineHeight: '1.4',
            }}
            onFocus={e => {
              e.currentTarget.style.borderColor = '#243044';
              onFocusInput?.();
            }}
            onBlur={e => { e.currentTarget.style.borderColor = '#1A2740'; }}
          />

          <button
            onClick={handleSend}
            disabled={sending || !note.trim()}
            title="Отправить"
            style={{
              width: 36,
              minHeight: 38,
              borderRadius: 6,
              background: note.trim() && !sending ? '#065F46' : '#0B1120',
              color: note.trim() && !sending ? '#10B981' : '#64748B',
              border: '1px solid #1A2740',
              cursor: note.trim() && !sending ? 'pointer' : 'not-allowed',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 18,
              flexShrink: 0,
              padding: 0,
              transition: 'all 0.15s ease',
            }}
          >
            →
          </button>
        </div>

        <div className="flex items-center gap-2 mt-1.5" style={{ minHeight: 16 }}>
          {fileCount > 0 && (
            <span className="text-xs" style={{ color: '#10B981' }}>
              {fileCount} файл(ов)
            </span>
          )}
          {status && (
            <span className="text-xs" style={{ color: statusOk ? '#10B981' : '#EF4444' }}>
              {status}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

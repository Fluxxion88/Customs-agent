import { useEffect, useState, useCallback, useRef, useMemo } from 'react';
import { EditableCell } from './EditableCell';

interface RunMeta {
  id: number;
  source_filename: string;
  items_count: number;
  headers: (string | null)[];
  code_column_index: number | null;
  has_original: boolean;
}

interface ItemRow {
  id: number;
  item_idx: number;
  shipment_id: string | null;
  agent_code: string | null;
  agent_color: string | null;
  raw_data: (string | number | null)[];
  last_edited_at: string | null;
  is_edited: boolean;
  is_reviewed: boolean;
}

interface HistoryEntry {
  itemId: number;
  columnIndex: number;
  oldValue: string;
  newValue: string;
}

interface Props {
  runId: number;
  isFullscreen?: boolean;
  onToggleFullscreen?: () => void;
}

function compareValues(a: unknown, b: unknown): number {
  const aEmpty = a === null || a === undefined || a === '';
  const bEmpty = b === null || b === undefined || b === '';
  if (aEmpty && bEmpty) return 0;
  if (aEmpty) return 1;
  if (bEmpty) return -1;
  const aNum = Number(a);
  const bNum = Number(b);
  if (!isNaN(aNum) && !isNaN(bNum)) return aNum - bNum;
  return String(a).localeCompare(String(b), 'ru');
}

export function EditableResultsTable({ runId, isFullscreen, onToggleFullscreen }: Props) {
  const [meta, setMeta] = useState<RunMeta | null>(null);
  const [items, setItems] = useState<ItemRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [columnWidths, setColumnWidths] = useState<Record<number, number>>({});
  const resizingRef = useRef<{ colIdx: number; startX: number; startWidth: number } | null>(null);

  // Sort
  const [sortKey, setSortKey] = useState<number | null>(null);
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');

  // Search
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [activeMatchIdx, setActiveMatchIdx] = useState(0);
  const searchInputRef = useRef<HTMLInputElement>(null);

  // Undo / Redo
  const [undoStack, setUndoStack] = useState<HistoryEntry[]>([]);
  const [redoStack, setRedoStack] = useState<HistoryEntry[]>([]);

  // ── Data fetch ──────────────────────────────────────────────────
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      fetch(`/api/runs/${runId}`).then(r => r.ok ? r.json() : Promise.reject(new Error(`Run fetch failed: ${r.status}`))),
      fetch(`/api/runs/${runId}/items`).then(r => r.ok ? r.json() : Promise.reject(new Error(`Items fetch failed: ${r.status}`))),
    ])
      .then(([metaResp, itemsResp]) => {
        if (cancelled) return;
        setMeta({
          id: metaResp.id,
          source_filename: metaResp.source_filename,
          items_count: metaResp.items_count,
          headers: metaResp.headers || [],
          code_column_index: metaResp.code_column_index,
          has_original: metaResp.has_original,
        });
        setItems(itemsResp.items || []);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [runId]);

  // ── Column resize ───────────────────────────────────────────────
  useEffect(() => {
    function onMouseMove(e: MouseEvent) {
      if (!resizingRef.current) return;
      const { colIdx, startX, startWidth } = resizingRef.current;
      const delta = e.clientX - startX;
      const newWidth = Math.max(60, startWidth + delta);
      setColumnWidths(prev => ({ ...prev, [colIdx]: newWidth }));
    }
    function onMouseUp() {
      resizingRef.current = null;
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    }
    window.addEventListener('mousemove', onMouseMove);
    window.addEventListener('mouseup', onMouseUp);
    return () => {
      window.removeEventListener('mousemove', onMouseMove);
      window.removeEventListener('mouseup', onMouseUp);
    };
  }, []);

  function startResize(colIdx: number, e: React.MouseEvent<HTMLDivElement>) {
    const th = (e.target as HTMLElement).closest('th');
    if (!th) return;
    resizingRef.current = {
      colIdx,
      startX: e.clientX,
      startWidth: th.getBoundingClientRect().width,
    };
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    e.preventDefault();
    e.stopPropagation();
  }

  // ── Sort ────────────────────────────────────────────────────────
  const displayedItems = useMemo(() => {
    if (sortKey === null) return items;
    return [...items].sort((a, b) => {
      const av = a.raw_data?.[sortKey];
      const bv = b.raw_data?.[sortKey];
      const cmp = compareValues(av, bv);
      return sortDir === 'asc' ? cmp : -cmp;
    });
  }, [items, sortKey, sortDir]);

  // ── Search ──────────────────────────────────────────────────────
  const headers = meta?.headers || [];

  const matches = useMemo(() => {
    if (!searchQuery.trim()) return [];
    const q = searchQuery.toLowerCase();
    const result: { itemId: number; colIdx: number }[] = [];
    for (const item of displayedItems) {
      for (let c = 0; c < headers.length; c++) {
        const v = item.raw_data?.[c];
        if (v != null && String(v).toLowerCase().includes(q)) {
          result.push({ itemId: item.id, colIdx: c });
        }
      }
    }
    return result;
  }, [searchQuery, displayedItems, headers.length]);

  useEffect(() => { setActiveMatchIdx(0); }, [searchQuery]);

  useEffect(() => {
    if (!matches.length) return;
    const m = matches[activeMatchIdx];
    if (!m) return;
    const el = document.querySelector(`[data-cell-id="${m.itemId}-${m.colIdx}"]`);
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [activeMatchIdx, matches]);

  // ── Keyboard shortcuts ──────────────────────────────────────────
  useEffect(() => {
    if (!isFullscreen) return;
    function onEsc(e: KeyboardEvent) {
      if (e.key === 'Escape') onToggleFullscreen?.();
    }
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [isFullscreen, onToggleFullscreen]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      // Ctrl+F / Cmd+F — open search
      if ((e.ctrlKey || e.metaKey) && e.key === 'f') {
        e.preventDefault();
        setSearchOpen(true);
        setTimeout(() => searchInputRef.current?.focus(), 50);
        return;
      }
      // Esc — close search (only when search is open; fullscreen Esc handled above)
      if (e.key === 'Escape' && searchOpen) {
        setSearchOpen(false);
        setSearchQuery('');
        return;
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [searchOpen]);

  // ── Undo / Redo ─────────────────────────────────────────────────
  const applyRevert = useCallback(async (entry: HistoryEntry, useNewValue: boolean) => {
    const targetValue = useNewValue ? entry.newValue : entry.oldValue;
    try {
      const resp = await fetch(`/api/items/${entry.itemId}/cell`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          column_index: entry.columnIndex,
          value: targetValue.trim() === '' ? null : targetValue,
        }),
      });
      if (!resp.ok) throw new Error(await resp.text());
      setItems(prev => prev.map(it => {
        if (it.id !== entry.itemId) return it;
        const newRaw = [...(it.raw_data || [])];
        newRaw[entry.columnIndex] = targetValue || null;
        return { ...it, raw_data: newRaw, is_edited: true, last_edited_at: new Date().toISOString() };
      }));
    } catch (e) {
      console.error('Revert failed:', e);
    }
  }, []);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      const isInput = target.tagName === 'INPUT' || target.tagName === 'TEXTAREA';
      const isOurCell = !!target.closest('.editable-cell');
      if (isInput && !isOurCell) return;

      if ((e.ctrlKey || e.metaKey) && e.key === 'z' && !e.shiftKey) {
        if (undoStack.length === 0) return;
        e.preventDefault();
        const last = undoStack[undoStack.length - 1];
        setUndoStack(s => s.slice(0, -1));
        setRedoStack(s => [...s, last]);
        void applyRevert(last, false);
      } else if (
        ((e.ctrlKey || e.metaKey) && e.key === 'y') ||
        ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key === 'Z')
      ) {
        if (redoStack.length === 0) return;
        e.preventDefault();
        const last = redoStack[redoStack.length - 1];
        setRedoStack(s => s.slice(0, -1));
        setUndoStack(s => [...s, last]);
        void applyRevert(last, true);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [undoStack, redoStack, applyRevert]);

  // ── Handlers ────────────────────────────────────────────────────
  const handleToggleReview = useCallback(async (itemId: number, nextValue: boolean) => {
    setItems(prev => prev.map(it =>
      it.id === itemId ? { ...it, is_reviewed: nextValue } : it
    ));
    try {
      const resp = await fetch(`/api/items/${itemId}/review`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_reviewed: nextValue }),
      });
      if (!resp.ok) throw new Error(await resp.text());
    } catch (e) {
      console.error('Failed to toggle review:', e);
      setItems(prev => prev.map(it =>
        it.id === itemId ? { ...it, is_reviewed: !nextValue } : it
      ));
    }
  }, []);

  const handleSaved = useCallback((
    itemId: number,
    columnIndex: number,
    value: string | null,
    isCode: boolean,
    oldValue?: string,
  ) => {
    setItems(prev => prev.map(it => {
      if (it.id !== itemId) return it;
      const newRaw = [...(it.raw_data || [])];
      newRaw[columnIndex] = value;
      return {
        ...it,
        raw_data: newRaw,
        is_edited: true,
        last_edited_at: new Date().toISOString(),
        is_reviewed: isCode ? true : it.is_reviewed,
      };
    }));
    if (oldValue !== undefined && oldValue !== (value ?? '')) {
      setUndoStack(s => [...s, { itemId, columnIndex, oldValue, newValue: value ?? '' }]);
      setRedoStack([]);
    }
  }, []);

  const handleResetCode = useCallback(async (item: ItemRow) => {
    try {
      const r = await fetch(`/api/items/${item.id}/reset-code`, { method: 'POST' });
      if (!r.ok) throw new Error(await r.text());
      const data = await r.json();
      setItems(prev => prev.map(it => {
        if (it.id !== item.id) return it;
        const newRaw = [...(it.raw_data || [])];
        if (meta?.code_column_index !== null && meta?.code_column_index !== undefined) {
          newRaw[meta.code_column_index] = data.code;
        }
        return { ...it, raw_data: newRaw, is_edited: true, last_edited_at: data.last_edited_at };
      }));
    } catch (e: unknown) {
      alert(`Reset failed: ${e instanceof Error ? e.message : String(e)}`);
    }
  }, [meta]);

  // ── Render ──────────────────────────────────────────────────────
  if (loading) return <div className="ert-loading">Loading…</div>;
  if (error) return <div className="ert-error">Failed to load: {error}</div>;
  if (!meta) return null;

  const codeCol = meta.code_column_index;
  const hasEdits = items.some(it => it.is_edited);

  return (
    <div className="editable-results-table">
      {/* Toolbar */}
      <div className="ert-toolbar">
        <span className="ert-filename">{meta.source_filename}</span>
        <span className="ert-stats">{items.length} rows × {headers.length} columns</span>
        {hasEdits && <span className="ert-edit-badge">edited</span>}
        {undoStack.length > 0 && (
          <span style={{ fontSize: 11, color: '#5F6368' }}>
            Ctrl+Z ({undoStack.length})
          </span>
        )}
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
          {onToggleFullscreen && (
            <button
              type="button"
              className="ert-fullscreen-btn"
              onClick={onToggleFullscreen}
              title={isFullscreen ? 'Свернуть (Esc)' : 'На весь экран'}
            >
              {isFullscreen ? '⤢ Свернуть' : '⛶ На весь экран'}
            </button>
          )}
        </div>
      </div>

      {/* Search bar */}
      {searchOpen && (
        <div className="ert-search-bar">
          <input
            ref={searchInputRef}
            type="text"
            placeholder="Поиск по таблице..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                if (e.shiftKey) {
                  setActiveMatchIdx(i => (i - 1 + Math.max(matches.length, 1)) % Math.max(matches.length, 1));
                } else {
                  setActiveMatchIdx(i => (i + 1) % Math.max(matches.length, 1));
                }
              }
            }}
          />
          <span className="search-counter">
            {matches.length === 0 ? '0 / 0' : `${activeMatchIdx + 1} / ${matches.length}`}
          </span>
          <button
            onClick={() => setActiveMatchIdx(i => (i - 1 + Math.max(matches.length, 1)) % Math.max(matches.length, 1))}
            disabled={!matches.length}
          >↑</button>
          <button
            onClick={() => setActiveMatchIdx(i => (i + 1) % Math.max(matches.length, 1))}
            disabled={!matches.length}
          >↓</button>
          <button onClick={() => { setSearchOpen(false); setSearchQuery(''); }}>✕</button>
        </div>
      )}

      {/* Table */}
      <div className="ert-scroll">
        <table className="ert-table">
          <thead>
            <tr>
              <th className="col-num">#</th>
              {headers.map((h, i) => (
                <th
                  key={i}
                  className={[i === codeCol ? 'is-code-col' : '', 'sortable'].filter(Boolean).join(' ')}
                  style={columnWidths[i] ? { width: columnWidths[i], minWidth: columnWidths[i] } : undefined}
                  title={h || ''}
                  onClick={() => {
                    if (sortKey === i) {
                      setSortDir(d => d === 'asc' ? 'desc' : 'asc');
                    } else {
                      setSortKey(i);
                      setSortDir('asc');
                    }
                  }}
                >
                  <span className="th-label">
                    {h || `col_${i}`}
                    {sortKey === i && (
                      <span className="sort-arrow">{sortDir === 'asc' ? ' ↑' : ' ↓'}</span>
                    )}
                  </span>
                  <div
                    className={`col-resizer${resizingRef.current?.colIdx === i ? ' dragging' : ''}`}
                    onMouseDown={(e) => { e.stopPropagation(); startResize(i, e); }}
                    onClick={(e) => e.stopPropagation()}
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {displayedItems.map(item => {
              const reviewedClass = item.is_reviewed ? 'row-reviewed' : '';
              const colorClass = !item.is_reviewed && item.agent_color ? `row-color-${item.agent_color}` : '';
              const editedClass = item.is_edited ? 'is-edited' : '';
              const trClass = [reviewedClass, colorClass, editedClass].filter(Boolean).join(' ');
              return (
                <tr key={item.id} className={trClass}>
                  <td className="col-num">
                    <div className="row-num-content">
                      <button
                        type="button"
                        className={`review-checkbox${item.is_reviewed ? ' checked' : ''}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          void handleToggleReview(item.id, !item.is_reviewed);
                        }}
                        title={item.is_reviewed ? 'Снять отметку' : 'Отметить как проверено'}
                        aria-label="reviewed"
                      >
                        {item.is_reviewed ? '✓' : ''}
                      </button>
                      <span className="row-num-text">{item.item_idx + 1}</span>
                    </div>
                  </td>
                  {headers.map((_, colIdx) => {
                    const isActive = matches[activeMatchIdx]?.itemId === item.id && matches[activeMatchIdx]?.colIdx === colIdx;
                    const isMatch = !isActive && matches.some(m => m.itemId === item.id && m.colIdx === colIdx);
                    return (
                      <td
                        key={colIdx}
                        data-cell-id={`${item.id}-${colIdx}`}
                        className={[
                          colIdx === codeCol ? 'is-code-col' : '',
                          isActive ? 'search-match-active' : isMatch ? 'search-match' : '',
                        ].filter(Boolean).join(' ')}
                      >
                        <EditableCell
                          itemId={item.id}
                          columnIndex={colIdx}
                          initialValue={item.raw_data?.[colIdx]}
                          isCodeColumn={colIdx === codeCol}
                          onSaved={(value, isCode, _wasChanged, oldValue) =>
                            handleSaved(item.id, colIdx, value, isCode, oldValue)
                          }
                        />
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

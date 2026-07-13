import { useEffect, useRef, useState } from 'react';

interface SnapshotPoint {
  run_id: number | null;
  snapshot_date: string | null;
  filename: string | null;
  total_items: number;
  green_count: number;
  green_changed: number;
  yellow_count: number;
  yellow_changed: number;
  accuracy_pct: number | null;
}

interface Props {
  currentRunId: number | null;
}

// ── Shared chart layout constants ───────────────────────────────────────────
// PAD_L / PAD_R are shared by the accuracy chart AND the mini-histograms so the
// histogram bars line up exactly under the chart dots (same time scale by index).

const H_SVG = 80;
const PAD_T = 16;   // top: hover tooltip space
const PAD_B = 18;   // bottom: axis label space
const PAD_L = 6;    // left edge
const PAD_R = 30;   // right: "80%" label space

// Mini-histogram geometry — bars stay tiny on purpose.
const HIST_H = 14;    // row height (px)
const BAR_BASE = 2;   // visible minimum even at rate 0
const BAR_MAX = 10;   // never taller than this
const BAR_W = 2.5;    // thin sticks

const fmtAxisDate = (d: Date) =>
  `${String(d.getDate()).padStart(2, '0')}.${String(d.getMonth() + 1).padStart(2, '0')}`;

// Equal spacing by index — points spread across full width regardless of date gaps.
const toX = (i: number, n: number, plotW: number) =>
  n <= 1 ? PAD_L + plotW / 2 : PAD_L + (i / (n - 1)) * plotW;

// ── SVG accuracy chart ──────────────────────────────────────────────────────

function AccuracyChart({ points, chartW, currentRunId }: {
  points: SnapshotPoint[];
  chartW: number;
  currentRunId: number | null;
}) {
  const today = new Date();
  const monthAgo = new Date();
  monthAgo.setDate(today.getDate() - 30);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const plotW = chartW - PAD_L - PAD_R;
  const plotH = H_SVG - PAD_T - PAD_B;

  const accs = points.map(p => p.accuracy_pct ?? 0);
  const yMax = 100;
  const yMin = accs.length > 0 ? Math.min(50, Math.min(...accs) - 5) : 50;
  const yRange = yMax - yMin || 1;
  const toY = (v: number) => PAD_T + (1 - (v - yMin) / yRange) * plotH;

  const coords = points.map((_, i) => ({ x: toX(i, points.length, plotW), y: toY(accs[i]) }));

  const y80 = toY(80);
  const linePoints = coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
  const hov = hoveredIdx !== null ? coords[hoveredIdx] : null;
  const rightX = PAD_L + plotW;  // right edge of plot area

  return (
    <div className="lm-chart-section">
      <div className="lm-chart-period">За последние 30 дней</div>
      <svg
        width={chartW}
        height={H_SVG}
        style={{ display: 'block', overflow: 'visible' }}
      >
        {/* 80% dashed reference — full plot width, drawn first (behind) */}
        {y80 >= PAD_T && y80 <= H_SVG - PAD_B && (
          <>
            <line
              x1={PAD_L} y1={y80}
              x2={chartW - PAD_R} y2={y80}
              stroke="#94A3B8" strokeWidth={1} strokeDasharray="4 3"
            />
            <text x={chartW - PAD_R + 3} y={y80 + 3} fontSize={8} fill="#94A3B8">80%</text>
          </>
        )}

        {/* Accuracy polyline */}
        {coords.length > 1 && (
          <polyline
            points={linePoints}
            fill="none" stroke="#10B981" strokeWidth={1.5}
          />
        )}

        {/* X-axis: date range labels */}
        <text
          x={PAD_L} y={H_SVG - 2}
          fontSize={8} fill="#475569" textAnchor="start"
        >{fmtAxisDate(monthAgo)}</text>
        <text
          x={rightX} y={H_SVG - 2}
          fontSize={8} fill="#475569" textAnchor="end"
        >{fmtAxisDate(today)}</text>

        {/* Visible dots (non-interactive — the wide hit target below drives hover) */}
        {coords.map((c, i) => (
          <circle
            key={`dot-${i}`}
            cx={c.x} cy={c.y}
            r={hoveredIdx === i ? 5 : 3.5}
            fill="#10B981"
            stroke={points[i].run_id != null && points[i].run_id === currentRunId ? '#FFFFFF' : 'none'}
            strokeWidth={points[i].run_id != null && points[i].run_id === currentRunId ? 1.5 : 0}
            style={{ pointerEvents: 'none' }}
          />
        ))}

        {/* Wide transparent hover targets so tiny dots are easy to hit */}
        {coords.map((c, i) => (
          <circle
            key={`hit-${i}`}
            cx={c.x} cy={c.y}
            r={9}
            fill="transparent"
            style={{ cursor: 'crosshair' }}
            onMouseEnter={() => setHoveredIdx(i)}
            onMouseLeave={() => setHoveredIdx(null)}
          />
        ))}

        {/* Hover tooltip: accuracy % above the dot */}
        {hov && hoveredIdx !== null && (
          <text
            x={hov.x} y={hov.y - 7}
            fontSize={9} fill="#34D399"
            textAnchor="middle" fontWeight="600"
          >
            {(points[hoveredIdx].accuracy_pct ?? 0).toFixed(1)}%
          </text>
        )}
      </svg>
    </div>
  );
}

// ── Mini-histogram (one stick per document) ─────────────────────────────────
// Same x-positions as the chart dots. Bar height = fraction of that colour's
// rows that were changed in that document, scaled into a tiny pixel range.
// Tooltip is an HTML absolute-positioned card (not SVG text) so it can
// overflow the 14px SVG row without being clipped.

function MiniHistogram({ points, chartW, color, kind, currentRunId }: {
  points: SnapshotPoint[];
  chartW: number;
  color: string;
  kind: 'green' | 'yellow';
  currentRunId: number | null;
}) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const plotW = chartW - PAD_L - PAD_R;
  // hit-zone width: distance between adjacent columns, min 8px
  const hitW = points.length > 1 ? Math.max(8, plotW / (points.length - 1)) : plotW;

  // Tooltip positioning: center on column x, shift at edges to stay in-panel
  const tipStyle = hoveredIdx !== null ? (() => {
    const x = toX(hoveredIdx, points.length, plotW);
    let transform = 'translateX(-50%)';
    if (x < chartW * 0.2)      transform = 'translateX(0%)';    // near left → align left
    else if (x > chartW * 0.8) transform = 'translateX(-100%)'; // near right → align right
    return { left: x, transform };
  })() : null;

  const hovP = hoveredIdx !== null ? points[hoveredIdx] : null;
  const tipCount   = hovP ? (kind === 'green' ? hovP.green_count   : hovP.yellow_count)   : 0;
  const tipChanged = hovP ? (kind === 'green' ? hovP.green_changed : hovP.yellow_changed) : 0;

  return (
    <div style={{ position: 'relative' }}>
      <svg
        className="lm-hist"
        width={chartW}
        height={HIST_H}
        style={{ display: 'block', overflow: 'visible' }}
      >
        {points.map((p, i) => {
          const count   = kind === 'green' ? p.green_count   : p.yellow_count;
          const changed = kind === 'green' ? p.green_changed : p.yellow_changed;
          const rate = count > 0 ? changed / count : 0;
          const h = BAR_BASE + Math.min(rate, 1) * (BAR_MAX - BAR_BASE);
          const x = toX(i, points.length, plotW);
          const isCurrent = p.run_id != null && p.run_id === currentRunId;

          return (
            <g key={i}>
              {/* visible stick — pointer-events off, hit-zone drives hover */}
              <rect
                className="lm-hist-bar"
                x={x - BAR_W / 2} y={HIST_H - h}
                width={BAR_W} height={h}
                rx={1}
                fill={color}
                style={{ opacity: hoveredIdx === i ? 1 : isCurrent ? 1 : 0.72, pointerEvents: 'none' }}
              />
              {/* wide transparent hit-zone covering full row height */}
              <rect
                className="lm-hist-hit"
                x={x - hitW / 2} y={0}
                width={hitW} height={HIST_H}
                fill="transparent"
                style={{ cursor: 'crosshair' }}
                onMouseEnter={() => setHoveredIdx(i)}
                onMouseLeave={() => setHoveredIdx(null)}
              />
            </g>
          );
        })}
      </svg>

      {/* HTML tooltip card — position:absolute over the histogram row */}
      {hovP && tipStyle && (
        <div
          className="lm-hist-tip"
          style={{ left: tipStyle.left, transform: tipStyle.transform }}
        >
          <div className="lm-hist-tip-file">{hovP.filename || 'Документ'}</div>
          <div className="lm-hist-tip-val" style={{ color }}>{tipChanged}/{tipCount}</div>
        </div>
      )}
    </div>
  );
}

// ── Main component ──────────────────────────────────────────────────────────

export function LearningMetrics({ currentRunId }: Props) {
  const [points, setPoints] = useState<SnapshotPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const vizRef = useRef<HTMLDivElement>(null);
  const [chartW, setChartW] = useState(272);
  const firstRun = useRef(true);

  const load = () => {
    fetch('/api/analytics/learning-curve?days=30')
      .then(r => r.ok ? r.json() : Promise.reject(r.statusText))
      .then(data => { setPoints(data.points || []); setLoading(false); })
      .catch(e => { console.error('learning-curve fetch failed:', e); setLoading(false); });
  };

  // Initial load + 30s polling so the panel tracks file changes on its own.
  useEffect(() => {
    load();
    const id = setInterval(load, 30000);
    return () => clearInterval(id);
  }, []);

  // Refresh when the open file changes (after a new run/correction).
  useEffect(() => {
    if (firstRun.current) { firstRun.current = false; return; }
    load();
  }, [currentRunId]);

  // Responsive width shared by chart + both histograms (same x-scale).
  useEffect(() => {
    const el = vizRef.current;
    if (!el) return;
    const ro = new ResizeObserver(entries => {
      const w = entries[0].contentRect.width;
      if (w > 0) setChartW(w);
    });
    ro.observe(el);
    if (el.clientWidth > 0) setChartW(el.clientWidth);
    return () => ro.disconnect();
  }, [loading, points.length]);

  // Average accuracy across all points in the window (unchanged logic).
  const validAccs = points.map(p => p.accuracy_pct).filter((v): v is number => v != null);
  const avg = validAccs.length
    ? Math.round((validAccs.reduce((a, b) => a + b, 0) / validAccs.length) * 10) / 10
    : null;

  // Monthly sums across the whole window (was: per-open-file).
  const sum = (f: (p: SnapshotPoint) => number) => points.reduce((a, p) => a + (f(p) || 0), 0);
  const greenChanged = sum(p => p.green_changed);
  const greenCount = sum(p => p.green_count);
  const yellowChanged = sum(p => p.yellow_changed);
  const yellowCount = sum(p => p.yellow_count);

  return (
    <div className="learning-metrics">
      <div className="lm-header">Средняя точность за месяц</div>

      {loading && <div className="lm-loading">Загрузка...</div>}

      {!loading && points.length === 0 && (
        <div className="lm-empty">Пока нет данных</div>
      )}

      {!loading && points.length > 0 && (
        <div className="lm-viz" ref={vizRef}>
          <div className="lm-big-pct">
            {avg !== null ? `${avg}%` : '—'}
          </div>

          <AccuracyChart points={points} chartW={chartW} currentRunId={currentRunId} />

          <div className="lm-sub-stats">
            <div className="lm-stat-row">
              <div className="lm-stat-line">
                <span className="lm-stat-label">Правки в зелёных</span>
                <span className="lm-stat-val">{greenChanged}/{greenCount}</span>
              </div>
              <MiniHistogram
                points={points} chartW={chartW}
                color="#10B981" kind="green" currentRunId={currentRunId}
              />
            </div>

            <div className="lm-stat-row">
              <div className="lm-stat-line">
                <span className="lm-stat-label">Правки в жёлтых</span>
                <span className="lm-stat-val">{yellowChanged}/{yellowCount}</span>
              </div>
              <MiniHistogram
                points={points} chartW={chartW}
                color="var(--accent-yellow)" kind="yellow" currentRunId={currentRunId}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

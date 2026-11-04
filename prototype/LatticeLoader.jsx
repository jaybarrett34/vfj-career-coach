// React Bits — LatticeLoader (JS + CSS variant), adapted for global React + injected CSS.
const { useEffect, useLayoutEffect, useRef, useState } = React;

(() => {
  if (typeof document === 'undefined' || document.getElementById('ll-css')) return;
  const el = document.createElement('style');
  el.id = 'll-css';
  el.textContent = `
.lattice-loader{--ll-n:3;--ll-cell:6px;--ll-gap:2px;--ll-font:14px;--ll-color:currentColor;--ll-mark:#22c55e;--ll-idle:.15;--ll-glow:currentColor;--ll-mark-glow:#22c55e;--ll-peak:1;--ll-cycle:864ms;--ll-ease-out:cubic-bezier(.23,1,.32,1);--ll-ease-in-out:cubic-bezier(.77,0,.175,1);position:relative;display:inline-flex;align-items:center;gap:calc(var(--ll-font)*.625);font-family:inherit;font-size:var(--ll-font);line-height:1}
.lattice-loader__grid{display:grid;flex:none}
.lattice-loader__layer{grid-area:1/1;display:grid;grid-template-columns:repeat(var(--ll-n),var(--ll-cell));gap:var(--ll-gap)}
.lattice-loader__cell{width:var(--ll-cell);height:var(--ll-cell);border-radius:max(1px,calc(var(--ll-cell)*.25));background:var(--ll-color);opacity:var(--ll-idle)}
.lattice-loader[data-shape='round'] .lattice-loader__cell{border-radius:50%}
.lattice-loader[data-glow] .lattice-loader__run .lattice-loader__cell:not([data-hole]){box-shadow:0 0 calc(var(--ll-cell)*1.2) calc(var(--ll-cell)*.12) var(--ll-glow)}
.lattice-loader[data-glow] .lattice-loader__mark .lattice-loader__cell[data-on]{box-shadow:0 0 calc(var(--ll-cell)*1.2) calc(var(--ll-cell)*.12) var(--ll-mark-glow)}
.lattice-loader__run{transition:opacity 200ms ease}
.lattice-loader__run .lattice-loader__cell{animation:lattice-on var(--ll-cycle) var(--ll-ease-in-out) infinite}
.lattice-loader__run .lattice-loader__cell[data-lit='45']{animation-name:lattice-on-45}
.lattice-loader__run .lattice-loader__cell[data-lit='35']{animation-name:lattice-on-35}
.lattice-loader__run .lattice-loader__cell[data-lit='25']{animation-name:lattice-on-25}
.lattice-loader__run .lattice-loader__cell[data-hole]{animation:none;opacity:calc(var(--ll-idle)*.47)}
.lattice-loader__mark{opacity:0;transform:scale(.9);transform-origin:center;transition:opacity 160ms var(--ll-ease-out),transform 160ms var(--ll-ease-out)}
.lattice-loader__mark .lattice-loader__cell{transition:opacity 200ms ease,background-color 200ms ease}
.lattice-loader__mark .lattice-loader__cell[data-on]{background:var(--ll-mark);opacity:var(--ll-peak)}
.lattice-loader:not([data-status='working']) .lattice-loader__run{opacity:0}
.lattice-loader:not([data-status='working']) .lattice-loader__run .lattice-loader__cell{animation-play-state:paused}
.lattice-loader:not([data-status='working']) .lattice-loader__mark{opacity:1;transform:none;transition:opacity 200ms ease,transform 200ms var(--ll-ease-out)}
.lattice-loader__label{position:relative;display:inline-block;font-weight:500}
.lattice-loader__text{position:absolute;top:0;left:0;white-space:nowrap;opacity:0;filter:blur(2px);transition:opacity 200ms ease,filter 200ms ease}
.lattice-loader__text[data-active]{position:static;opacity:1;filter:blur(0)}
.lattice-loader__timer{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:calc(var(--ll-font)*.875);font-variant-numeric:tabular-nums;opacity:.6}
.lattice-loader__sr{position:absolute;width:1px;height:1px;margin:-1px;padding:0;border:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@keyframes lattice-on{0%,100%{opacity:var(--ll-idle)}18%,42%{opacity:var(--ll-peak)}62%{opacity:var(--ll-idle)}}
@keyframes lattice-on-45{0%,100%{opacity:var(--ll-idle)}13%,31%{opacity:var(--ll-peak)}45%{opacity:var(--ll-idle)}}
@keyframes lattice-on-35{0%,100%{opacity:var(--ll-idle)}10%,24%{opacity:var(--ll-peak)}35%{opacity:var(--ll-idle)}}
@keyframes lattice-on-25{0%,100%{opacity:var(--ll-idle)}7%,17%{opacity:var(--ll-peak)}25%{opacity:var(--ll-idle)}}
@media (prefers-reduced-motion:reduce){.lattice-loader__run{--ll-peak:.7}.lattice-loader__run .lattice-loader__cell{animation-delay:0ms!important;animation-duration:1400ms!important}.lattice-loader .lattice-loader__mark{transform:none}.lattice-loader .lattice-loader__text{filter:none}}`;
  document.head.appendChild(el);
})();

const PATTERNS = {
  arrow: { 3: { cells: [1, 2, 3, 0, 1, 2, 1, 2, 3], loop: 7.2, scale: 1 } },
  dots: { 3: { cells: [0, 1, 2, 0, 1, 2, 0, 1, 2], loop: 3, scale: 2.4 } },
  ripple: { 3: { cells: [2, 1, 2, 1, 0, 1, 2, 1, 2], loop: 4.8, scale: 1.5 } },
  spiral: { 3: { cells: [0, 1, 2, 7, 8, 3, 6, 5, 4], loop: 9, scale: 1.2, lit: 0.35 } },
  orbit: {
    3: { cells: [0, 1, 2, 7, null, 3, 6, 5, 4], loop: 8, scale: 1.2 },
    4: { cells: [0, 1, 2, 3, 11, null, null, 4, 10, null, null, 5, 9, 8, 7, 6], loop: 6, scale: 1.2, lit: 0.45 }
  },
  snake: {
    3: { cells: [0, 1, 2, 5, 4, 3, 6, 7, 8], loop: 9, scale: 1, lit: 0.35 },
    4: { cells: [0, 1, 2, 3, 7, 6, 5, 4, 8, 9, 10, 11, 15, 14, 13, 12], loop: 16, scale: 1, lit: 0.25 }
  },
  sweep: { 4: { cells: [0, 1, 2, 3, 1, 2, 3, 4, 2, 3, 4, 5, 3, 4, 5, 6], loop: 5, scale: 1, lit: 0.45 } },
  spin: { 4: { cells: [0, 0, 1, 1, 0, 0, 1, 1, 3, 3, 2, 2, 3, 3, 2, 2], loop: 4, scale: 1.6, lit: 0.35 } },
  rain: { 4: { cells: [0, 2, 1, 3, 1, 3, 2, 4, 2, 4, 3, 5, 3, 5, 4, 6], loop: 4, scale: 1.2, lit: 0.35 } },
  pulse: { 4: { cells: [2, 1, 1, 2, 1, 0, 0, 1, 1, 0, 0, 1, 2, 1, 1, 2], loop: 2.4, scale: 2.5, lit: 0.45 } }
};
const DEFAULT_PATTERN = { 3: 'orbit', 4: 'sweep' };
const MARKS = { 3: { done: [2, 3, 5, 7], error: [0, 2, 4, 6, 8] }, 4: { done: [7, 8, 10, 13], error: [0, 3, 5, 6, 9, 10, 12, 15] } };

const resolvePattern = (pattern, grid) => {
  if (typeof pattern === 'string') {
    const named = PATTERNS[pattern];
    return (named && named[grid]) || PATTERNS[DEFAULT_PATTERN[grid]][grid];
  }
  const cells = Array.from({ length: grid * grid }, (_, i) => pattern.cells[i] ?? null);
  const max = Math.max(0, ...cells.filter(v => v != null));
  return { cells, loop: pattern.loop ?? max + 4.2, scale: pattern.scale ?? 1, lit: pattern.lit ?? 0.62 };
};
const fmt = ds => (ds < 600 ? `${(ds / 10).toFixed(1)}s` : `${Math.floor(ds / 600)}m ${((ds % 600) / 10).toFixed(1)}s`);
const spoken = ds => (ds < 600 ? `${(ds / 10).toFixed(1)} seconds` : `${Math.floor(ds / 600)} minutes ${((ds % 600) / 10).toFixed(1)} seconds`);

function LatticeLoader({
  label = 'Thinking', doneLabel = 'Done in', errorLabel = 'Failed after', status = 'working', pattern = 'orbit', grid = 3,
  shape = 'round', color = 'currentColor', doneColor = '#22c55e', errorColor = '#ef4444', cellSize = 6, gap = 2, fontSize = 14,
  step = 90, idleOpacity = 0.15, glow = false, glowColor = '', showTimer = true, elapsed, className = '', style
}) {
  const n = grid === 4 ? 4 : 3;
  const pat = resolvePattern(pattern, n);
  const marks = MARKS[n];
  const d = step * pat.scale;
  const cycle = Math.round(pat.loop * d);
  const timerRef = useRef(null);
  const dsRef = useRef(0);
  const markRef = useRef('done');
  const mark = status === 'working' ? markRef.current : status;
  markRef.current = mark;
  const [announce, setAnnounce] = useState(`${label}, in progress`);
  const paint = ds => { dsRef.current = ds; if (timerRef.current) timerRef.current.textContent = fmt(ds); };

  useLayoutEffect(() => {
    if (elapsed != null) { paint(Math.round(elapsed * 10)); return undefined; }
    if (status !== 'working') return undefined;
    const startedAt = performance.now();
    paint(0);
    const id = setInterval(() => paint(Math.floor((performance.now() - startedAt) / 100)), 100);
    return () => clearInterval(id);
  }, [status, elapsed]);

  useEffect(() => {
    if (status === 'working') setAnnounce(`${label}, in progress`);
    else setAnnounce(`${status === 'done' ? doneLabel : errorLabel}${showTimer ? ` ${spoken(dsRef.current)}` : ''}`);
  }, [status]);

  return (
    <span role="status" className={`lattice-loader${className ? ` ${className}` : ''}`} data-status={status} data-shape={shape} data-glow={glow ? '' : undefined}
      style={{ '--ll-n': n, '--ll-cell': `${cellSize}px`, '--ll-gap': `${gap}px`, '--ll-font': `${fontSize}px`, '--ll-color': color, '--ll-mark': status === 'error' ? errorColor : doneColor, '--ll-idle': idleOpacity, '--ll-glow': glowColor || color, '--ll-mark-glow': glowColor || (status === 'error' ? errorColor : doneColor), '--ll-cycle': `${cycle}ms`, ...style }}>
      <span className="lattice-loader__grid" aria-hidden="true">
        <span className="lattice-loader__layer lattice-loader__run">
          {pat.cells.map((unit, i) => (
            <span key={i} className="lattice-loader__cell" data-hole={unit == null ? '' : undefined} data-lit={pat.lit && pat.lit !== 0.62 ? Math.round(pat.lit * 100) : undefined} style={unit == null ? undefined : { animationDelay: `${Math.round(unit * d)}ms` }} />
          ))}
        </span>
        <span className="lattice-loader__layer lattice-loader__mark">
          {pat.cells.map((_, i) => <span key={i} className="lattice-loader__cell" data-on={marks[mark].includes(i) ? '' : undefined} />)}
        </span>
      </span>
      <span className="lattice-loader__label" aria-hidden="true">
        <span className="lattice-loader__text" data-active={status === 'working' ? '' : undefined}>{label}</span>
        <span className="lattice-loader__text" data-active={status === 'done' ? '' : undefined}>{doneLabel}</span>
        <span className="lattice-loader__text" data-active={status === 'error' ? '' : undefined}>{errorLabel}</span>
      </span>
      {showTimer ? <span ref={timerRef} className="lattice-loader__timer" aria-hidden="true">0.0s</span> : null}
      <span className="lattice-loader__sr">{announce}</span>
    </span>
  );
}

module.exports = { LatticeLoader };

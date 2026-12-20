import { Children, useEffect, useId, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";

/** Sections of one page, so it fits a screen instead of scrolling.
 *  Default: tabs at every size. `side`: next to each other on a laptop, tabs on a phone.
 *  One child per label, in order; a missing child hides its tab. Every section stays
 *  mounted, so half-filled forms survive switching. Pass value/onChange to control it. */
export default function Panes({ labels, side = false, value, onChange, className = "", children }) {
  const id = useId();
  const [own, setOwn] = useState(0);
  const panes = [];
  Children.forEach(children, (c) => panes.push(c));
  const shown = labels.map((_, i) => i).filter((i) => panes[i] != null);
  const wanted = value ?? own;
  const active = shown.includes(wanted) ? wanted : shown[0];
  const select = (i) => { setOwn(i); onChange?.(i); };

  function onKeyDown(e) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const dir = getComputedStyle(e.currentTarget).direction === "rtl" ? -step : step;
    const next = shown[(shown.indexOf(active) + dir + shown.length) % shown.length];
    select(next);
    e.currentTarget.querySelector(`[data-i="${next}"]`)?.focus();
  }

  return (
    <div className={`panes ${side ? `side side-${shown.length}` : ""} ${className}`.trim()}>
      {shown.length > 1 && (
        <div className="tabs pane-tabs" role="tablist" onKeyDown={onKeyDown}>
          {shown.map((i) => (
            <button key={i} type="button" role="tab" data-i={i} id={`${id}t${i}`} aria-controls={`${id}p${i}`}
              aria-selected={i === active} tabIndex={i === active ? 0 : -1}
              className={"tab" + (i === active ? " active" : "")} onClick={() => select(i)}>{labels[i]}</button>
          ))}
        </div>
      )}
      {shown.map((i) => (
        <div key={i} id={`${id}p${i}`} role="tabpanel" aria-labelledby={shown.length > 1 ? `${id}t${i}` : undefined}
          className={"pane" + (i === active ? " on" : "")}>{panes[i]}</div>
      ))}
    </div>
  );
}

const PHONE = "(max-width: 860px)";
function usePhone() {
  const [phone, setPhone] = useState(() => window.matchMedia(PHONE).matches);
  useEffect(() => {
    const m = window.matchMedia(PHONE);
    const on = () => setPhone(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return phone;
}

/** A long list, a few items at a time, with arrows for the rest. Change `resetKey`
 *  (a filter, say) to go back to the first page. */
export function Paged({ items, size = 4, phone = size, className, resetKey, children }) {
  const [page, setPage] = useState(0);
  const per = usePhone() ? phone : size;
  useEffect(() => setPage(0), [resetKey]);
  const pages = Math.max(1, Math.ceil(items.length / per));
  const at = Math.min(page, pages - 1);
  const start = at * per;
  const rows = items.slice(start, start + per).map((item, i) => children(item, start + i));
  return (
    <>
      {className ? <div className={className}>{rows}</div> : rows}
      {pages > 1 && (
        <div className="pager">
          <button type="button" className="icon-btn" aria-label="Previous page" disabled={at === 0} onClick={() => setPage(at - 1)}>
            <ChevronLeft size={18} className="flip-rtl" aria-hidden="true" />
          </button>
          <span aria-live="polite" dir="ltr">{at + 1} / {pages}</span>
          <button type="button" className="icon-btn" aria-label="Next page" disabled={at === pages - 1} onClick={() => setPage(at + 1)}>
            <ChevronRight size={18} className="flip-rtl" aria-hidden="true" />
          </button>
        </div>
      )}
    </>
  );
}

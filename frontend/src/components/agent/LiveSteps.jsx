import { AnimatePresence, motion } from "framer-motion";
import { Check, Loader2 } from "lucide-react";
import Glyph from "../../components/Glyph.jsx";
export { reduceLive } from "../../utils/liveSteps.js";

// What Sanad is doing right now, step by step, as it happens.
export default function LiveSteps({ live, fallback = "Sanad is thinking…" }) {
  const items = live?.items || [];
  const running = items.some((s) => s && !s.done);
  return (
    <div className="live-steps" role="status" aria-live="polite">
      <ul>
        <AnimatePresence initial={false}>
          {items.map((s, i) => s && (
            <motion.li key={i} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} className={s.done ? "done" : "running"}>
              <span className="live-mark" aria-hidden="true">
                {s.done ? <Check size={14} strokeWidth={3} /> : <Loader2 size={14} className="spin" />}
              </span>
              <span className="live-icon" aria-hidden="true"><Glyph name={s.icon} /></span>
              <span className="live-text">
                {s.done ? s.text : `${s.text}…`}
                {s.done && s.detail && <span className="live-detail"> · {s.detail}</span>}
              </span>
            </motion.li>
          ))}
        </AnimatePresence>
        {!running && (
          <motion.li key="thinking" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="running">
            <span className="live-mark" aria-hidden="true"><Loader2 size={14} className="spin" /></span>
            <span className="live-icon" aria-hidden="true"><Glyph name="brain" /></span>
            <span className="live-text">{(live?.thinking || fallback).replace(/…$/, "")}…</span>
          </motion.li>
        )}
      </ul>
    </div>
  );
}

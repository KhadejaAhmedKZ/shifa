import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../../api/client.js";
import { useToast } from "../../context/ToastContext.jsx";
import Glyph from "../../components/Glyph.jsx";

// What Sanadi noticed by itself (missed doses, rising pain, check-in drift, labs,
// no follow-up). Each card waits for the patient's OK — nothing happens without it.
export default function ProactiveCards({ patientId, onChange }) {
  const toast = useToast();
  const [items, setItems] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [done, setDone] = useState([]);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    if (!patientId) return;
    api.agentProactive(patientId).then((r) => setItems(r.suggestions || [])).catch(() => setItems([]));
  }, [patientId]);

  async function decide(a, yes) {
    setBusyId(a.id);
    try {
      const res = yes ? await api.agentConfirm(a.id) : await api.agentDecline(a.id);
      setItems((list) => list.filter((x) => x.id !== a.id));
      setDone((d) => [res, ...d].slice(0, 1));
      if (!yes) toast.info("OK, I won't suggest this again for a week");
      else if (res.status === "done") { toast.success(res.result || "Done"); onChange?.(); }
      else toast.error(res.result || "Couldn't complete that");
    } catch (e) {
      toast.error(e.message || "Something went wrong");
    } finally {
      setBusyId(null);
    }
  }

  if (!items || (!items.length && !done.length)) return null;
  // One suggestion at a time keeps the home page to a single screen; the arrows reach the rest.
  const at = Math.min(index, Math.max(0, items.length - 1));
  const a = items[at];
  const busy = a && busyId === a.id;
  return (
    <section aria-labelledby="noticed-h" className="proactive">
      <div className="proactive-head">
        <h2 id="noticed-h" className="section-title">Sanadi noticed</h2>
        <p className="muted proactive-sub">Nothing happens until you tap Yes.</p>
        {items.length > 1 && (
          <div className="proactive-pager">
            <button type="button" className="btn ghost icon sm" aria-label="Previous suggestion" disabled={at === 0} onClick={() => setIndex(at - 1)}><ChevronLeft size={20} className="flip-rtl" aria-hidden="true" /></button>
            <span aria-live="polite" dir="ltr">{at + 1} / {items.length}</span>
            <button type="button" className="btn ghost icon sm" aria-label="Next suggestion" disabled={at === items.length - 1} onClick={() => setIndex(at + 1)}><ChevronRight size={20} className="flip-rtl" aria-hidden="true" /></button>
          </div>
        )}
      </div>
      {a && (
        <motion.div key={a.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.2 }} className="card proactive-card">
          <div className="proactive-text">
            <div style={{ fontWeight: 700 }}>
              <Glyph name={a.details?.icon || "idea"} /> {a.summary}
            </div>
            {a.why && <div className="muted proactive-why">{a.why}</div>}
            {a.details?.recipients?.length > 0 && <p><strong>{a.details.recipients.join(", ")}</strong></p>}
            {a.details?.message && <p dir="auto">{a.details.message}</p>}
            {a.kind === "doctor_review" && <small>This request goes to the care team’s urgent review queue.</small>}
          </div>
          <div className="proactive-actions">
            <button type="button" className="btn" disabled={busy} onClick={() => decide(a, true)}>{busy ? "Working…" : "Yes, do it"}</button>
            <button type="button" className="btn secondary" disabled={busy} onClick={() => decide(a, false)}>Not now</button>
          </div>
        </motion.div>
      )}
      {done.map((d) => (
        <div key={`d${d.id}`} className="card proactive-done" role="status">
          {d.status === "done" ? "✓ " : ""}{d.summary}: <strong>{d.result}</strong>
        </div>
      ))}
    </section>
  );
}

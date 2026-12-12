import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { api } from "../../api/client.js";
import { useToast } from "../../context/ToastContext.jsx";

// What Sanadi noticed by itself (missed doses, rising pain, check-in drift, labs,
// no follow-up). Each card waits for the patient's OK — nothing happens without it.
export default function ProactiveCards({ patientId, onChange }) {
  const toast = useToast();
  const [items, setItems] = useState(null);
  const [busyId, setBusyId] = useState(null);
  const [done, setDone] = useState([]);

  useEffect(() => {
    if (!patientId) return;
    api.agentProactive(patientId).then((r) => setItems(r.suggestions || [])).catch(() => setItems([]));
  }, [patientId]);

  async function decide(a, yes) {
    setBusyId(a.id);
    try {
      const res = yes ? await api.agentConfirm(a.id) : await api.agentDecline(a.id);
      setItems((list) => list.filter((x) => x.id !== a.id));
      setDone((d) => [res, ...d].slice(0, 3));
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
  return (
    <section aria-labelledby="noticed-h" className="proactive">
      <h2 id="noticed-h" className="section-title">Sanadi noticed</h2>
      <p className="muted" style={{ marginTop: -6, fontSize: 13.5 }}>
        I check your medicines, pain, check-ins and labs by myself. Nothing happens until you tap Yes.
      </p>
      <div style={{ display: "grid", gap: 10 }}>
        <AnimatePresence initial={false}>
          {items.map((a) => (
            <motion.div key={a.id} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 40 }}
              className="card" style={{ borderInlineStart: "4px solid var(--color-warning-text)", padding: 16 }}>
              <div className="row between" style={{ alignItems: "start", gap: 10 }}>
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 700 }}>
                    <span aria-hidden="true">{a.details?.icon || "💡"} </span>{a.summary}
                  </div>
                  {a.why && <div className="muted" style={{ fontSize: 13.5, marginTop: 4 }}>{a.why}</div>}
                  {a.details?.recipients?.length > 0 && <p><strong>{a.details.recipients.join(", ")}</strong></p>}
                  {a.details?.message && <p dir="auto">{a.details.message}</p>}
                  {a.kind === "doctor_review" && <small>This request goes to the care team’s urgent review queue.</small>}
                </div>
                <span className="badge" style={{ background: "var(--color-warning-subtle)", color: "var(--color-warning-text)", flex: "none" }}>Needs your OK</span>
              </div>
              <div className="row wrap" style={{ gap: 8, marginTop: 12 }}>
                <button type="button" className="btn secondary" disabled={busyId === a.id} onClick={() => decide(a, true)}>
                  {busyId === a.id ? "Working…" : "Yes, do it"}
                </button>
                <button type="button" className="btn ghost" disabled={busyId === a.id} onClick={() => decide(a, false)}>Not now</button>
              </div>
            </motion.div>
          ))}
        </AnimatePresence>
        {done.map((a) => (
          <div key={`d${a.id}`} className="card" role="status" style={{ padding: 12, fontSize: 14 }}>
            {a.status === "done" ? "✓ " : ""}{a.summary}: <strong>{a.result}</strong>
          </div>
        ))}
      </div>
    </section>
  );
}

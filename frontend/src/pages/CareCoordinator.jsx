import { color } from "../styles/tokens.js";
import { appLocale } from "../i18n/translator.js";
import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";
import { api } from "../api/client.js";
import { ErrorNote } from "../components/ui.jsx";

// One sentence in → a whole plan out. These seed the demo.
const EXAMPLES = [
  "I've been feeling dizzy for two days.",
  "My knee pain is getting worse after physio.",
  "I keep forgetting my evening medication.",
];

// Category → accent, matching the deck / brand palette.
const CAT = {
  review: { color: "var(--color-primary)", bg: "var(--color-primary-subtle)" },
  insight: { color: "var(--chart-5)", bg: "var(--color-surface-muted)" },
  action: { color: "var(--color-secondary)", bg: "var(--color-secondary-subtle)" },
  notify: { color: "var(--color-warning-text)", bg: "var(--color-warning-subtle)" },
  brief: { color: "var(--color-accent)", bg: "var(--color-primary-subtle)" },
};

const KIND = {
  review: { color: "var(--color-primary)", bg: "var(--color-primary-subtle)" },
  evidence: { color: "var(--chart-5)", bg: "var(--color-surface-muted)" },
  proposal: { color: "var(--color-warning-text)", bg: "var(--color-warning-subtle)" },
  emergency: { color: "var(--color-danger-text)", bg: "var(--color-danger-subtle)" },
};

// Reply text with [n] turned into links to the numbered sources.
function CitedText({ text }) {
  return text.split(/\n{2,}/).map((para, i) => (
    <p key={i} style={{ margin: i ? "10px 0 0" : 0, lineHeight: 1.6, whiteSpace: "pre-line" }}>
      {para.split(/(\[\d+\])/g).map((part, j) => {
        const m = part.match(/^\[(\d+)\]$/);
        return m ? (
          <sup key={j}>
            <a href={`#source-${m[1]}`} className="cite" aria-label={`Source ${m[1]}`}
              onClick={(e) => { e.preventDefault(); document.getElementById(`source-${m[1]}`)?.scrollIntoView({ behavior: "smooth", block: "center" }); }}>
              [{m[1]}]
            </a>
          </sup>
        ) : (
          <span key={j}>{part}</span>
        );
      })}
    </p>
  ));
}

function Sources({ sources }) {
  if (!sources?.length)
    return (
      <p className="muted" style={{ fontSize: 12.5, marginTop: 12 }}>
        No medical source was needed or found for this answer. For health decisions, check with your doctor or pharmacist.
      </p>
    );
  return (
    <div style={{ marginTop: 14, borderTop: "1px solid var(--color-border)", paddingTop: 12 }}>
      <div className="card-sub" style={{ fontWeight: 700, marginBottom: 6 }}>📚 Sources</div>
      <ol style={{ margin: 0, paddingLeft: 20, display: "grid", gap: 8 }}>
        {sources.map((s) => (
          <li key={s.n} id={`source-${s.n}`} style={{ fontSize: 13.5 }}>
            <a href={s.url} target="_blank" rel="noreferrer" style={{ fontWeight: 600 }}>{s.title}</a>
            {s.quotes?.slice(0, 2).map((q) => (
              <div key={q} className="muted" style={{ fontSize: 12.5, marginTop: 3, borderLeft: "3px solid var(--color-border)", paddingLeft: 8 }}>
                “{q}”
              </div>
            ))}
          </li>
        ))}
      </ol>
    </div>
  );
}

function ProposalCard({ action, busy, onDecide }) {
  const done = action.status !== "pending";
  return (
    <div className="card" style={{ borderLeft: "4px solid var(--color-warning-text)", padding: 16 }}>
      <div className="row between" style={{ alignItems: "start", gap: 10 }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ fontWeight: 700 }}>✋ {action.summary}</div>
          {action.why && <div className="muted" style={{ fontSize: 13, marginTop: 3 }}>{action.why}</div>}
          {done && <div style={{ fontSize: 13, marginTop: 6, fontWeight: 600 }}>{action.result}</div>}
        </div>
        {done ? (
          <StatusChip status={action.status === "done" ? "done" : "skipped"} />
        ) : (
          <span className="badge" style={{ background: "var(--color-warning-subtle)", color: "var(--color-warning-text)" }}>Needs your OK</span>
        )}
      </div>
      {!done && (
        <div className="row wrap" style={{ gap: 8, marginTop: 12 }}>
          <button className="btn secondary" disabled={busy} onClick={() => onDecide(action, true)}>
            {busy ? "Working…" : "Confirm"}
          </button>
          <button className="btn ghost" disabled={busy} onClick={() => onDecide(action, false)}>Not now</button>
        </div>
      )}
    </div>
  );
}

function StatusChip({ status }) {
  if (status === "proposed")
    return <span className="badge" style={{ background: "var(--color-warning-subtle)", color: "var(--color-warning-text)" }}>Needs your OK</span>;
  if (status === "skipped")
    return <span className="badge" style={{ background: "var(--color-surface-muted)", color: "var(--color-muted-foreground)" }}>Skipped</span>;
  return <span className="badge" style={{ background: "var(--color-success-subtle)", color: "var(--color-success-text)" }}>Done ✓</span>;
}

export default function CareCoordinator() {
  const { user } = useAuth();
  const toast = useToast();
  const [message, setMessage] = useState(EXAMPLES[0]);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState(null);
  const [steps, setSteps] = useState([]);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [agent, setAgent] = useState(null); // Claude care agent answer
  const [pending, setPending] = useState([]); // proposals waiting for the patient
  const [busyId, setBusyId] = useState(null);

  useEffect(() => {
    if (user?.role !== "patient") return;
    api.agentActions(user.id).then(setPending).catch(() => {});
  }, [user?.id, user?.role]);

  async function decide(action, yes) {
    setBusyId(action.id);
    try {
      const res = yes ? await api.agentConfirm(action.id) : await api.agentDecline(action.id);
      setPending((list) => list.map((a) => (a.id === res.id ? res : a)));
      if (res.status === "done") toast.success(res.result);
      else if (res.status === "failed") toast.error(res.result);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusyId(null);
    }
  }

  async function run(e) {
    e?.preventDefault();
    if (!message.trim() || running) return;
    setRunning(true);
    setError("");
    setResult(null);
    setSteps([]);
    setAgent(null);
    try {
      try {
        const res = await api.agentRun(user.id, message.trim());
        setAgent(res);
        if (res.proposals?.length)
          setPending((list) => [...res.proposals, ...list.filter((a) => !res.proposals.some((p) => p.id === a.id))]);
        return;
      } catch (err) {
        // Agent offline (no Claude key) → fall back to the rule-based coordinator.
        if (err.status && ![404, 503].includes(err.status)) throw err;
      }
      const res = await api.coordinatorRun(user.id, message.trim());
      setResult(res);
      setSteps(res.steps || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  }

  async function confirmBooking(stepKey) {
    if (confirming) return;
    setConfirming(true);
    try {
      const res = await api.coordinatorConfirm(
        user.id,
        "book_appointment",
        result.department,
        `AI Care Coordinator follow-up: ${result.message}`
      );
      const when = new Date(res.appointment.scheduled_for);
      const stamp =
        when.toLocaleDateString(appLocale(), { weekday: "short", month: "short", day: "numeric" }) +
        " at " +
        when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      setSteps((prev) =>
        prev.map((s) =>
          s.key === stepKey
            ? {
                ...s,
                status: "done",
                title: `Booked a ${res.appointment.department} follow-up`,
                detail: `Video visit scheduled for ${stamp}.`,
              }
            : s
        )
      );
      toast.success("Follow-up booked");
    } catch (err) {
      toast.error(err.message);
    } finally {
      setConfirming(false);
    }
  }

  return (
    <div className="grid" style={{ gap: 22 }}>
      <div className="page-head">
        <h1 className="card-title" style={{ fontSize: 26 }}>AI Care Coordinator</h1>
        <p className="muted">
          Tell it what's going on in one sentence. It reviews your record, decides what needs to
          happen, and prepares the next steps. Health facts come with sources from the WHO and NHS, and nothing is booked or sent until you tap Confirm.
        </p>
      </div>

      <form className="card" onSubmit={run}>
        <label className="card-sub" style={{ display: "block", marginBottom: 8 }}>
          What's going on today?
        </label>
        <textarea
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          rows={2}
          placeholder="e.g. I've been feeling dizzy for two days."
          style={{
            width: "100%",
            resize: "vertical",
            padding: "12px 14px",
            borderRadius: 12,
            border: "1px solid var(--input-border)",
            fontFamily: "inherit",
            fontSize: 15,
            color: "var(--input-fg)",
            background: "var(--input-bg)",
          }}
        />
        <div className="row wrap" style={{ gap: 8, marginTop: 10 }}>
          {EXAMPLES.map((ex) => (
            <button type="button" key={ex} className="btn ghost sm" onClick={() => setMessage(ex)}>
              {ex}
            </button>
          ))}
        </div>
        <div className="row between" style={{ marginTop: 14, alignItems: "center" }}>
          <span className="muted" style={{ fontSize: 12 }}>
            Prototype · synthetic data · decision-support only
          </span>
          <button className="btn" disabled={running}>
            {running ? "Coordinating…" : "▸ Run Coordinator"}
          </button>
        </div>
      </form>

      {error && <ErrorNote message={error} />}

      {running && (
        <div className="card">
          <p className="muted">🧠 Checking your record and the medical guidance…</p>
        </div>
      )}

      {agent && (
        <>
          {agent.emergency && (
            <div className="card" role="alert" style={{ background: "var(--color-danger-subtle)", color: "var(--color-danger-text)", fontWeight: 700 }}>
              🚨 If this is an emergency, call 998 (ambulance) now. Your care circle has been alerted.
            </div>
          )}
          <motion.div className="card" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
            style={{ borderLeft: "4px solid var(--color-primary)" }}>
            <div className="card-sub" style={{ color: color["primary"], fontWeight: 700, marginBottom: 8 }}>
              Sanadi care agent · answers checked against WHO / NHS guidance
            </div>
            <div className="lead"><CitedText text={agent.reply} /></div>
            <Sources sources={agent.sources} />
          </motion.div>

          {agent.steps?.length > 0 && (
            <div className="card">
              <h2 className="card-title" style={{ marginBottom: 6 }}>What it checked</h2>
              <div style={{ display: "grid" }}>
                {agent.steps.map((s, i) => {
                  const c = KIND[s.kind] || KIND.review;
                  return (
                    <motion.div key={i} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }}
                      transition={{ delay: i * 0.12, duration: 0.25 }}
                      style={{ display: "grid", gridTemplateColumns: "auto minmax(0,1fr)", gap: 12, alignItems: "center",
                        padding: "10px 0", borderTop: i ? "1px solid var(--color-border)" : "none" }}>
                      <div style={{ width: 36, height: 36, borderRadius: 10, background: c.bg, display: "grid", placeItems: "center", fontSize: 16 }}>{s.icon}</div>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 700, color: c.color === KIND.review.color ? "var(--color-foreground)" : c.color }}>{s.title}</div>
                        <div className="muted" style={{ fontSize: 13 }}>{s.detail}</div>
                      </div>
                    </motion.div>
                  );
                })}
              </div>
            </div>
          )}
        </>
      )}

      {pending.length > 0 && (
        <div className="grid" style={{ gap: 10 }}>
          <h2 className="card-title">Waiting for your OK</h2>
          <p className="muted" style={{ marginTop: -6, fontSize: 13 }}>Nothing changes until you tap Confirm.</p>
          {pending.map((a) => (
            <ProposalCard key={a.id} action={a} busy={busyId === a.id} onDecide={decide} />
          ))}
        </div>
      )}

      {result && (
        <>
          <motion.div
            className="card"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            style={{ borderLeft: "4px solid var(--color-primary)" }}
          >
            <div className="card-sub" style={{ color: color["primary"], fontWeight: 700 }}>
              AI Care Coordinator {result.ai_online ? "" : "· offline mode"}
            </div>
            <p className="lead" style={{ marginTop: 6 }}>{result.summary}</p>
          </motion.div>

          <div className="card">
            <div className="row between" style={{ marginBottom: 10, alignItems: "center" }}>
              <h2 className="card-title">The plan it ran</h2>
              <span
                className="badge"
                style={{
                  background: result.risk.level === "high" ? "var(--color-danger-subtle)" : "var(--color-surface-muted)",
                  color: result.risk.level === "high" ? "var(--color-danger-text)" : "var(--color-muted-foreground)",
                }}
              >
                risk {result.risk.score}/100 · {result.risk.level}
              </span>
            </div>

            <div style={{ display: "grid" }}>
              {steps.map((s, i) => {
                const c = CAT[s.category] || CAT.review;
                return (
                  <motion.div
                    key={s.key}
                    initial={{ opacity: 0, x: -10 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ delay: i * 0.18, duration: 0.3 }}
                    style={{
                      display: "grid",
                      gridTemplateColumns: "auto 1fr auto",
                      gap: 14,
                      alignItems: "start",
                      padding: "12px 0",
                      borderTop: i ? "1px solid var(--color-border)" : "none",
                      opacity: s.status === "skipped" ? 0.6 : 1,
                    }}
                  >
                    <div
                      style={{
                        width: 40,
                        height: 40,
                        borderRadius: 12,
                        background: c.bg,
                        display: "grid",
                        placeItems: "center",
                        fontSize: 18,
                      }}
                    >
                      {s.icon}
                    </div>
                    <div>
                      <div style={{ fontWeight: 700, color: "var(--color-foreground)" }}>{s.title}</div>
                      <div className="muted" style={{ fontSize: 13, marginTop: 2 }}>{s.detail}</div>
                      {s.status === "proposed" && s.action === "book_appointment" && (
                        <button
                          className="btn secondary"
                          style={{ marginTop: 10 }}
                          disabled={confirming}
                          onClick={() => confirmBooking(s.key)}
                        >
                          {confirming ? "Booking…" : "Confirm & book"}
                        </button>
                      )}
                    </div>
                    <StatusChip status={s.status} />
                  </motion.div>
                );
              })}
            </div>

            <p className="muted" style={{ fontSize: 11.5, marginTop: 14, fontStyle: "italic" }}>
              The Coordinator performs safe, reversible steps automatically and asks for your approval
              before anything irreversible. Decision-support only — it never replaces your doctor.
            </p>
          </div>
        </>
      )}
    </div>
  );
}

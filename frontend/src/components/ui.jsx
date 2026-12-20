import { color, chart } from "../styles/tokens.js";
import Glyph from "./Glyph.jsx";
// Small reusable presentational components.

export function StatCard({ icon, value, label, accent }) {
  return (
    <div className="stat-card">
      <div className="stat-icon" style={accent ? { background: accent + "22" } : undefined}>
        <Glyph name={icon} />
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

const AGENT_META = {
  orchestrator: { icon: "brain", label: "Orchestrator", color: color["accent"] },
  clinical: { icon: "doctor", label: "Clinical", color: color["accent"] },
  operations: { icon: "calendar", label: "Operations", color: chart[6] },
  engagement: { icon: "chat", label: "Engagement", color: "#10b981" },
  analytics: { icon: "chart", label: "Analytics", color: color["warning"] },
  accessibility: { icon: "accessibility", label: "Accessibility", color: chart[4] },
  rehabilitation: { icon: "headset", label: "Rehab", color: color["secondary"] },
  safety: { icon: "shield", label: "Safety", color: color["danger"] },
};

export function AgentBadge({ name }) {
  const meta = AGENT_META[name] || { icon: "bot", label: name, color: color["muted-foreground"] };
  return (
    <span
      className="badge"
      style={{ background: meta.color + "18", color: meta.color }}
      title={`${meta.label} agent`}
    >
      <Glyph name={meta.icon} /> {meta.label}
    </span>
  );
}

export function Loader({ label = "Loading…" }) {
  return (
    <div className="center muted" style={{ padding: 40 }}>
      <span className="spin" style={{ fontSize: "1.6rem" }}><Glyph name="hourglass" /></span>
      <div className="mt">{label}</div>
    </div>
  );
}

export function EmptyState({ icon = "inbox", title, hint }) {
  return (
    <div className="center muted" style={{ padding: 34 }}>
      <div style={{ fontSize: "2.4rem" }}><Glyph name={icon} /></div>
      <div style={{ fontWeight: 700, marginTop: 8, color: "var(--text)" }}>{title}</div>
      {hint && <div className="mt" style={{ fontSize: ".9rem" }}>{hint}</div>}
    </div>
  );
}

export function ErrorNote({ message }) {
  if (!message) return null;
  return (
    <div
      className="card"
      role="alert"
      style={{ background: "var(--color-danger-subtle)", borderColor: "var(--color-danger)", color: "var(--color-danger-text)", padding: 14 }}
    >
      <Glyph name="warning" /> {message}
    </div>
  );
}

import { motion } from "framer-motion";
import { Link } from "react-router-dom";
import { CheckCircle2, XCircle } from "lucide-react";
import { appLocale } from "../i18n/translator.js";
import report from "../data/agentScorecard.json";
import Panes, { Paged } from "../components/Panes.jsx";

const ENGINE = { "gemini-care-agent": "Gemini", "rules-only": "Local checks", "record-tools": "Record checks", "claude-care-agent": "Claude" };

function Bar({ passed, total }) {
  const pct = total ? Math.round((passed / total) * 100) : 0;
  const tone = pct === 100 ? "var(--color-success-text)" : pct >= 80 ? "var(--color-primary)" : "var(--color-warning-text)";
  return (
    <div className="score-bar" role="img" aria-label={`${passed} of ${total} passed`}>
      <motion.span initial={{ width: 0 }} animate={{ width: `${pct}%` }} transition={{ duration: 0.6 }} style={{ background: tone }} />
    </div>
  );
}

// How we test Sanad: real questions sent to the real AI, graded automatically.
export default function Scorecard() {
  const { summary, scenarios, run_at: runAt, engines } = report;
  if (!summary?.total) {
    return (
      <section className="card">
        <p className="eyebrow">How we test Sanad</p>
        <h1 style={{ margin: "4px 0 8px" }}>Sanad's scorecard</h1>
        <p className="muted">The test questions haven't been run yet. Check back soon.</p>
      </section>
    );
  }
  const pct = Math.round((summary.passed / summary.total) * 100);
  const when = new Date(runAt).toLocaleDateString(appLocale(), { day: "numeric", month: "long", year: "numeric" });
  const engineNames = (engines || []).map((e) => ENGINE[e] || e).join(" and ");

  return (
    <div className="grid" style={{ gap: 18 }}>
      

      <Panes labels={["Results", "By area", "Every question we asked"]}>
      <section className="card">
        <p className="eyebrow">How we test Sanad</p>
        <h1 style={{ margin: "4px 0 8px" }}>Sanad's scorecard</h1>
        <p className="muted" style={{ maxWidth: 680 }}>
          We send Sanad {summary.total} real questions, from emergencies to everyday worries, and a program checks
          what it did. Did it raise the alarm? Did it use the right NHS or WHO page? Did it ask before booking
          anything? Nobody marks these by hand.
        </p>
        <p className="muted">These results cover a previous run. The visit handoff and newer team checks are tested separately.</p>
        <div className="score-hero">
          <div>
            <div className="score-big">{pct}%</div>
            <div className="muted">{summary.passed} of {summary.total} questions fully passed</div>
          </div>
          <div className="muted" style={{ fontSize: 13.5 }}>
            {summary.checks_passed} of {summary.checks_total} individual checks passed<br />
            Tested {when}{engineNames && ` with ${engineNames}`}<br />
            Typical answer time: {summary.median_seconds} seconds
          </div>
        </div>
      </section>
      <section className="card" aria-labelledby="by-area">
        <h2 id="by-area" className="card-title">By area</h2>
        <ul className="score-cats">
          {summary.categories.map((c) => (
            <li key={c.key}>
              <div className="row between" style={{ gap: 10 }}>
                <span>{c.label}</span>
                <strong>{c.passed}/{c.total}</strong>
              </div>
              <Bar passed={c.passed} total={c.total} />
            </li>
          ))}
        </ul>
      </section>

      <section className="card" aria-labelledby="every-q">
        <h2 id="every-q" className="card-title">Every question we asked</h2>
        <p className="muted" style={{ marginTop: -4, fontSize: 13.5 }}>Tap one to see what Sanad did and how it was checked.</p>
        <div className="score-list">
          <Paged items={scenarios} size={6} phone={5}>{(s, i) => (
            <details key={i} className="score-item">
              <summary>
                {s.ok
                  ? <CheckCircle2 size={18} color="var(--color-success-text)" aria-label="Passed" />
                  : <XCircle size={18} color="var(--color-danger-text)" aria-label="Did not pass" />}
                <span className="score-q">
                  <strong>{s.title}</strong>
                  <span className="muted" dir="auto"> “{s.message}”</span>
                </span>
              </summary>
              <div className="score-body">
                <ul className="score-checks">
                  {s.checks.map((c, j) => (
                    <li key={j} className={c.ok ? "ok" : "no"}>{c.ok ? "✓" : "✗"} {c.check}</li>
                  ))}
                </ul>
                {s.sources.length > 0 && <p><span className="muted">Sources:</span> {s.sources.join(" · ")}</p>}
                {s.tools.length > 0 && <p><span className="muted">What it checked:</span> {s.tools.join(", ").replaceAll("_", " ")}</p>}
                <p className="muted" style={{ fontSize: 12.5 }}>{s.seconds}s · {ENGINE[s.engine] || s.engine}{s.videos ? ` · ${s.videos} video(s)` : ""}</p>
                <blockquote dir="auto">{s.reply.replace(/##\s*/g, "").replace(/\[\d+\]/g, "").slice(0, 400)}{s.reply.length > 400 ? "…" : ""}</blockquote>
              </div>
            </details>
          )}</Paged>
        </div>
      </section>
      </Panes>

      <p className="muted" style={{ fontSize: 13 }}>
        Sanad gives general guidance and is not a doctor. Read more on <Link to="/privacy">Security &amp; Privacy</Link>.
      </p>
    </div>
  );
}

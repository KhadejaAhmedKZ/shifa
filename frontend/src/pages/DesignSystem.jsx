import { useState } from "react";
import { Search, Check } from "lucide-react";
import { color, chart } from "../styles/tokens.js";
import { useTheme } from "../context/ThemeContext.jsx";

// Living style guide: everything here is drawn from the design tokens
// (design-system/tokens.json → tokens.css / tokens.js), so it never drifts.

const GROUPS = [
  ["Surfaces", ["background", "surface", "surface-muted", "border", "border-strong"]],
  ["Text", ["foreground", "muted-foreground", "primary-text"]],
  ["Brand", ["primary", "primary-hover", "primary-subtle", "accent", "secondary", "secondary-subtle"]],
  ["Status", ["success", "success-subtle", "success-text", "warning", "warning-subtle", "warning-text", "danger", "danger-subtle", "danger-text"]],
  ["Camera overlays", ["overlay-good", "overlay-warn", "overlay-bad", "video-bg"]],
];

const TYPE = [
  ["hero", "Hello, Sara", "var(--font-heading)", 700],
  ["page-title", "My appointments", "var(--font-heading)", 700],
  ["title", "Next visit", "var(--font-heading)", 700],
  ["body", "Your heart rate is close to your usual.", "var(--font-body)", 400],
  ["small", "Updated 5 minutes ago", "var(--font-body)", 400],
  ["caption", "WELLNESS ESTIMATE", "var(--font-body)", 700],
];

function Swatch({ name }) {
  return (
    <div className="ds-swatch">
      <span className="ds-chip" style={{ background: `var(--color-${name})` }} />
      <span className="ds-name" translate="no">--color-{name}</span>
      <span className="ds-hex muted" translate="no">{color[name]}</span>
    </div>
  );
}

export default function DesignSystem() {
  const { isDark, toggle } = useTheme();
  const [tab, setTab] = useState("visits");
  return (
    <div className="grid" style={{ gap: 28 }}>
      <div className="page-head row between" style={{ flexWrap: "wrap", gap: 12, alignItems: "flex-start" }}>
        <div>
          <h1>Design system</h1>
          <p>The tokens and components every Sanadi AI screen is built from. Edit <code>design-system/tokens.json</code>, run <code>npm run tokens</code>.</p>
        </div>
        <button className="btn secondary" onClick={toggle}>Preview {isDark ? "light" : "dark"} theme</button>
      </div>

      <section className="card">
        <h2 className="section-title">How it's layered</h2>
        <div className="ds-layers">
          <div><b>1 · Primitive</b><span className="muted">Raw values: <code>--primitive-color-cyan-700</code></span></div>
          <div><b>2 · Semantic</b><span className="muted">Meaning, switches with the theme: <code>--color-primary</code></span></div>
          <div><b>3 · Component</b><span className="muted">Per component: <code>--button-bg</code>, <code>--card-radius</code></span></div>
        </div>
      </section>

      <section>
        <h2 className="section-title">Colour</h2>
        <div className="grid" style={{ gap: 18 }}>
          {GROUPS.map(([label, names]) => (
            <div key={label} className="card">
              <h3 className="card-title">{label}</h3>
              <div className="ds-swatches">{names.map((n) => <Swatch key={n} name={n} />)}</div>
            </div>
          ))}
          <div className="card">
            <h3 className="card-title">Charts</h3>
            <p className="card-sub">Series colours, in order. Use <code>chart[i]</code> in JS or <code>var(--chart-n)</code> in CSS.</p>
            <div className="ds-swatches">
              {chart.map((hex, i) => (
                <div className="ds-swatch" key={hex}>
                  <span className="ds-chip" style={{ background: `var(--chart-${i + 1})` }} />
                  <span className="ds-name" translate="no">--chart-{i + 1}</span>
                  <span className="ds-hex muted" translate="no">{hex}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section className="card">
        <h2 className="section-title">Type</h2>
        <p className="card-sub">Figtree for headings, Noto Sans for text (with Noto Naskh Arabic for Arabic and Urdu). Body text never below 16px.</p>
        {TYPE.map(([token, sample, family, weight]) => (
          <div key={token} className="ds-type">
            <span className="muted ds-name" translate="no">--text-{token}</span>
            <span style={{ fontSize: `var(--text-${token})`, fontFamily: family, fontWeight: weight }}>{sample}</span>
          </div>
        ))}
      </section>

      <section className="card">
        <h2 className="section-title">Buttons</h2>
        <p className="card-sub">One primary action per area. Minimum 44px tall for easy tapping.</p>
        <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
          <button className="btn">Primary</button>
          <button className="btn secondary">Secondary</button>
          <button className="btn ghost">Ghost</button>
          <button className="btn danger">Cancel visit</button>
          <button className="btn" disabled>Disabled</button>
          <button className="btn lg">Large primary</button>
          <button className="btn sm">Small</button>
        </div>
      </section>

      <section className="grid cols-2">
        <div className="card">
          <h2 className="section-title">Inputs</h2>
          <label className="field"><span>Full name</span><input placeholder="e.g. Sara Ahmed…" /></label>
          <label className="field"><span>Department</span><select><option>Cardiology</option><option>General</option></select></label>
          <label className="field">
            <span>Search</span>
            <span style={{ position: "relative", display: "block" }}>
              <Search size={16} aria-hidden="true" style={{ position: "absolute", insetInlineStart: 12, top: 14, color: "var(--color-muted-foreground)" }} />
              <input type="search" placeholder="Search doctors…" style={{ paddingInlineStart: 36 }} />
            </span>
          </label>
          <p className="field-error" role="alert">Pick a date in the future.</p>
        </div>
        <div className="card">
          <h2 className="section-title">Badges & alerts</h2>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
            <span className="badge">Default</span>
            <span className="badge green">Within baseline</span>
            <span className="badge amber">Needs your OK</span>
            <span className="badge red">Drifting</span>
            <span className="badge gray">Skipped</span>
          </div>
          <div className="checkin-banner">Wellness estimate, not a medical diagnosis</div>
          <div className="book-done" style={{ marginTop: 14 }}><Check size={28} aria-hidden="true" /><p className="book-done-title">Confirmation</p></div>
        </div>
      </section>

      <section className="card">
        <h2 className="section-title">Section tabs</h2>
        <p className="card-sub">Pages that belong together sit as tabs under one sidebar section.</p>
        <nav className="section-tabs" aria-label="Example tabs">
          {[["visits", "My appointments"], ["find", "Find a doctor"], ["home", "Home care"]].map(([k, l]) => (
            <button key={k} className={"section-tab" + (tab === k ? " active" : "")} onClick={() => setTab(k)} style={{ background: "none", border: 0, cursor: "pointer", font: "inherit" }}>
              {l}
            </button>
          ))}
        </nav>
      </section>

      <section>
        <h2 className="section-title">Cards</h2>
        <div className="grid cols-3">
          <div className="today-card"><span className="today-label">Next visit</span><span className="today-value">Cardiology</span><span className="muted">3 Dec, 10:00</span></div>
          <div className="check-card"><span className="check-icon" aria-hidden="true"><Check size={26} /></span><span><span className="check-title">Feature card</span><span className="muted check-sub">Icon, title, one line of help.</span></span></div>
          <div className="card"><h3 className="card-title">Content card</h3><p className="card-sub" style={{ margin: 0 }}>Flat surface, hairline border.</p></div>
        </div>
      </section>
    </div>
  );
}

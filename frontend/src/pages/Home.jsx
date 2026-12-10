import { color as tokenColor, chart } from "../styles/tokens.js";
import { appLocale } from "../i18n/translator.js";
import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { motion } from "framer-motion";
import { ScanFace, Dumbbell, Heart, Moon, Footprints, GlassWater, Scale, Activity, Droplet, TrendingUp, CheckCircle2 } from "lucide-react";
import { useAuth } from "../context/AuthContext.jsx";
import { useLocalStorage } from "../hooks/useLocalStorage.js";
import { api } from "../api/client.js";
import ProgressRing from "../components/ProgressRing.jsx";
import AnimatedCounter from "../components/AnimatedCounter.jsx";
import ProactiveCards from "../components/agent/ProactiveCards.jsx";
import { SkeletonStatGrid, SkeletonCard } from "../components/Skeleton.jsx";
import { extractVital, computeHealthScore } from "../utils/wellness.js";

// Sanadi AI's main longevity features — shown first on the dashboard.
const LONGEVITY = [
  { to: "/check-in", icon: ScanFace, title: "Daily Check-in", sub: "30-sec camera scan of heart & breathing rate, plus a posture check.", tag: "Daily" },
  { to: "/exercise", icon: Dumbbell, title: "Exercise", sub: "Camera coach for squats, curls & lunges, plus your AI Coach.", tag: "Strength" },
];


// User-entered vitals — no simulated numbers. Empty until the patient types
// their own values (tap a tile to edit).
const SELF_VITALS = [
  { key: "heartRate", icon: Heart, label: "Heart rate", suffix: " bpm", accent: tokenColor["danger"] },
  { key: "sleep", icon: Moon, label: "Sleep", suffix: " h", accent: tokenColor["accent"] },
  { key: "steps", icon: Footprints, label: "Steps", suffix: "", accent: tokenColor["secondary"] },
  { key: "water", icon: GlassWater, label: "Water", suffix: " cups", accent: tokenColor["accent"] },
  { key: "weight", icon: Scale, label: "Weight", suffix: " kg", accent: chart[5] },
];

function fadeUp(delay = 0) {
  return {
    initial: { opacity: 0, y: 14 },
    animate: { opacity: 1, y: 0 },
    transition: { duration: 0.4, delay, ease: "easeOut" },
  };
}

function EditableVital({ icon: Icon, label, suffix, accent, value, onSave, delay }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");

  function commit() {
    onSave(draft.trim() || null);
    setEditing(false);
  }

  return (
    <motion.div
      className="stat-card editable"
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay, duration: 0.35 }}
      whileHover={{ y: -3 }}
      onClick={() => { if (!editing) { setDraft(value ?? ""); setEditing(true); } }}
      onKeyDown={(e) => {
        if (!editing && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); setDraft(value ?? ""); setEditing(true); }
      }}
      title={`Tap to ${value ? "update" : "log"} your ${label.toLowerCase()}`}
      // Keyboard and screen-reader users can open the tile too (it holds an input when editing).
      role={editing ? undefined : "button"}
      tabIndex={editing ? undefined : 0}
      aria-label={editing ? undefined : `${label}: ${value ? `${value}${suffix}. Tap to update` : "not logged yet. Tap to add"}`}
    >
      <div className="stat-icon" style={{ background: accent + "1c", color: accent }} aria-hidden="true"><Icon size={22} strokeWidth={2} /></div>
      {editing ? (
        <input
          className="vital-input"
          autoFocus
          inputMode="decimal"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") commit();
            if (e.key === "Escape") setEditing(false);
          }}
          aria-label={`Enter your ${label.toLowerCase()}`}
        />
      ) : (
        <div className="stat-value">
          {value ? `${value}${suffix}` : <span className="vital-empty">+ Add</span>}
        </div>
      )}
      <div className="stat-label">{label}</div>
    </motion.div>
  );
}

export default function Home() {
  const { user } = useAuth();
  const [dash, setDash] = useState(null);
  const [rehab, setRehab] = useState(null);
  const [loading, setLoading] = useState(true);
  const [myVitals, setMyVitals] = useLocalStorage(`shifa_vitals_${user?.id ?? "anon"}`, {});
  const isPatient = user?.role === "patient";

  const [reloadKey, setReloadKey] = useState(0);
  useEffect(() => {
    if (!isPatient) { setLoading(false); return; }
    Promise.all([api.dashboard(user.id), api.rehabProgress(user.id).catch(() => null)])
      .then(([d, r]) => { setDash(d); setRehab(r); })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [user, isPatient, reloadKey]);

  if (user?.role === "caregiver") return <Navigate to="/caregiver" replace />;
  if (user?.role === "provider") return <Navigate to="/provider" replace />;

  const firstName = user?.name?.split(" ")[0] || "there";
  const today = new Date().toLocaleDateString(appLocale(), { weekday: "long", month: "long", day: "numeric" });

  const painLevels = (dash?.recent_symptoms ?? [])
    .filter((s) => s.pain_level != null)
    .map((s) => s.pain_level);
  const avgPain = painLevels.length
    ? painLevels.reduce((a, b) => a + b, 0) / painLevels.length
    : null;
  const healthScore = computeHealthScore({
    adherenceRate: dash?.adherence_rate,
    avgPain,
    rehabLevel: rehab?.level,
  });

  const loggedGlucose = extractVital(dash?.recent_symptoms, "Blood glucose:");
  const loggedBp = extractVital(dash?.recent_symptoms, "Blood pressure:");

  // Tracked automatically from real app data.
  const stats = [
    { icon: Activity, label: "Blood pressure", value: loggedBp || "—", accent: tokenColor["warning"], raw: true },
    { icon: Droplet, label: "Blood glucose", value: loggedGlucose || "—", accent: chart[4], raw: true },
    { icon: TrendingUp, label: "Recovery", value: rehab ? Math.min(rehab.level * 20, 100) : 0, suffix: "%", accent: tokenColor["success"] },
    { icon: CheckCircle2, label: "Adherence", value: dash ? Math.round(dash.adherence_rate * 100) : 0, suffix: "%", accent: tokenColor["primary"] },
  ];

  const nextVisit = dash?.appointments?.[0];
  const meds = dash?.medications ?? [];

  return (
    <div className="home">
      <motion.section className="home-hero has-art" {...fadeUp()}>
        <div>
          <p className="eyebrow">{today}</p>
          <h1>Hello, {firstName}</h1>
          <p className="muted">Here is your day at a glance.</p>
        </div>
        <div className="home-hero-actions">
          <Link to="/check-in" className="btn lg">Start today's check-in</Link>
          <Link to="/coordinator" className="btn secondary lg">Care Coordinator</Link>
        </div>
      </motion.section>

      {isPatient && <ProactiveCards patientId={user.id} onChange={() => setReloadKey((k) => k + 1)} />}

      <section aria-labelledby="today-h">
        <h2 id="today-h" className="section-title">Today</h2>
        {loading ? (
          <div className="grid cols-3"><SkeletonCard /><SkeletonCard /><SkeletonCard /></div>
        ) : (
          <div className="grid cols-3">
            <Link to="/appointments" className="today-card">
              <span className="today-label">Next visit</span>
              {nextVisit ? (
                <>
                  <span className="today-value">{nextVisit.department}</span>
                  <span className="muted">{new Date(nextVisit.scheduled_for).toLocaleString(appLocale(), { dateStyle: "medium", timeStyle: "short" })}</span>
                </>
              ) : (
                <span className="today-value muted">Nothing booked</span>
              )}
            </Link>
            <Link to="/medications" className="today-card">
              <span className="today-label">Medicines</span>
              {meds.length ? (
                <>
                  <span className="today-value">{meds[0].name}</span>
                  <span className="muted">{(meds[0].schedule || "as needed").replace(/\s*,\s*/g, ", ")}{meds.length > 1 ? ` · +${meds.length - 1} more` : ""}</span>
                </>
              ) : (
                <span className="today-value muted">None on file</span>
              )}
            </Link>
            <Link to="/dashboard" className="today-card today-score">
              <ProgressRing value={healthScore} size={76} color="var(--success)" label={String(healthScore)} />
              <span>
                <span className="today-label">Health score</span>
                <span className="muted" style={{ display: "block" }}>From medicines, pain and activity</span>
              </span>
            </Link>
          </div>
        )}
      </section>

      <section aria-labelledby="checks-h">
        <h2 id="checks-h" className="section-title">Your longevity checks</h2>
        <p className="muted section-sub">Short camera checks that compare you with your own usual, and alert your care team early.</p>
        <div className="grid cols-2">
          {LONGEVITY.map((f) => (
            <Link key={f.to} to={f.to} className="check-card">
              <span className="check-icon" aria-hidden="true"><f.icon size={28} strokeWidth={2} /></span>
              <span>
                <span className="check-title">{f.title}</span>
                <span className="muted check-sub">{f.sub}</span>
              </span>
              <span className="check-tag">{f.tag}</span>
            </Link>
          ))}
        </div>
      </section>

      <section aria-labelledby="vitals-h">
        <h2 id="vitals-h" className="section-title">Your numbers</h2>
        <p className="muted section-sub">Tap a tile to log today's value. Nothing here is simulated.</p>
        {loading ? <SkeletonStatGrid count={4} /> : (
          <div className="grid cols-4">
            {stats.map((s) => (
              <div key={s.label} className="stat-card">
                <div className="stat-icon" style={{ background: s.accent + "1c", color: s.accent }} aria-hidden="true"><s.icon size={22} strokeWidth={2} /></div>
                <div className="stat-value">
                  {s.raw ? s.value : <AnimatedCounter value={s.value} suffix={s.suffix || ""} decimals={s.decimals || 0} />}
                </div>
                <div className="stat-label">{s.label}</div>
              </div>
            ))}
            {SELF_VITALS.map(({ key: vitalKey, ...v }, i) => (
              <EditableVital
                key={vitalKey}
                {...v}
                delay={(stats.length + i) * 0.04}
                value={myVitals[vitalKey]}
                onSave={(val) => setMyVitals({ ...myVitals, [vitalKey]: val })}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

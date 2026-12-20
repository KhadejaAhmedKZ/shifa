import { color } from "../styles/tokens.js";
import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { ResponsiveContainer, AreaChart, Area, XAxis, YAxis, Tooltip, CartesianGrid, ReferenceLine, RadialBarChart, RadialBar, PolarAngleAxis } from "recharts";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";
import { api } from "../api/client.js";
import { StatCard, ErrorNote, EmptyState } from "../components/ui.jsx";
import { SkeletonStatGrid, SkeletonList } from "../components/Skeleton.jsx";
import MiniCalendar from "../components/MiniCalendar.jsx";
import Markdown from "../components/Markdown.jsx";
import { ReminderList } from "../components/CareTools.jsx";
import CheckinTrendCard from "../components/checkin/CheckinTrend.jsx";
import Glyph from "../components/Glyph.jsx";
import Panes, { Paged } from "../components/Panes.jsx";

const POLL_MS = 20000; // live alert polling

function statusFromOverview(overview, urgentCount) {
  if (!overview) return { level: "unknown", label: "No data", color: "var(--muted)" };
  if (urgentCount > 0) return { level: "critical", label: "Needs attention", color: "var(--danger)" };
  const lowAdherence = "adherence_rate" in overview && overview.adherence_rate < 0.7;
  const missedDoses = "missed_doses" in overview && overview.missed_doses > 2;
  if (lowAdherence || missedDoses) return { level: "watch", label: "Keep an eye on this", color: "var(--warning)" };
  return { level: "stable", label: "Doing well", color: "var(--success)" };
}

export default function CaregiverDashboard() {
  const { user } = useAuth();
  const toast = useToast();
  const caregiverId = user.id;
  // Only patients who invited this carer. Remember the last one viewed.
  const [patients, setPatients] = useState(null);
  const [patientId, setPatientId] = useState(() => {
    try { return Number(localStorage.getItem(`sanadi_carer_patient_${user.id}`)) || null; } catch { return null; }
  });
  const [joinCode, setJoinCode] = useState("");
  const [manageOpen, setManageOpen] = useState(false);
  const location = useLocation();
  // Sections are now dedicated, sidebar-accessible pages (this component stays
  // mounted across them, so all state/logic is unchanged — only the layout moves).
  const section = location.pathname.endsWith("/alerts") ? "alerts"
    : location.pathname.endsWith("/understand") ? "understand"
    : location.pathname.endsWith("/calendar") ? "calendar"
    : "overview";

  const [overview, setOverview] = useState(null);
  const [notifs, setNotifs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [linking, setLinking] = useState(false);

  // Escalation (urgent review request)
  const [escOpen, setEscOpen] = useState(false);
  const [escReason, setEscReason] = useState("");
  const [escSending, setEscSending] = useState(false);

  // AI education guide
  const [guide, setGuide] = useState("");
  const [guideLoading, setGuideLoading] = useState(false);
  const [guideError, setGuideError] = useState("");

  const knownIdsRef = useRef(null); // notification ids seen so far, for "new alert" toasts

  async function loadPatients(selectId) {
    try {
      const list = await api.carerPatients(caregiverId);
      setPatients(list);
      const keep = list.find((p) => p.id === (selectId ?? patientId));
      setPatientId(keep ? keep.id : list[0]?.id ?? null);
      if (!list.length) setLoading(false);
    } catch (e) { setError(e.message); setPatients([]); setLoading(false); }
  }
  useEffect(() => { loadPatients(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (patientId) try { localStorage.setItem(`sanadi_carer_patient_${caregiverId}`, String(patientId)); } catch { /* ignore */ }
  }, [patientId, caregiverId]);

  async function loadOverview() {
    if (!patientId) return;
    setLoading(true);
    setError("");
    try {
      const [ov, nt] = await Promise.all([
        api.caregiverOverview(caregiverId, patientId).catch(() => null),
        api.caregiverNotifications(caregiverId).catch(() => []),
      ]);
      setOverview(ov);
      setNotifs(nt);
      knownIdsRef.current = new Set(nt.map((n) => n.id));
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { loadOverview(); }, [patientId]);

  // Live alerts: poll notifications so safety events appear while you watch.
  useEffect(() => {
    const timer = setInterval(async () => {
      try {
        const nt = await api.caregiverNotifications(caregiverId);
        const known = knownIdsRef.current;
        if (known) {
          const fresh = nt.filter((n) => !known.has(n.id));
          const freshUrgent = fresh.find((n) => n.urgent);
          if (freshUrgent) toast.error(`${freshUrgent.title}`);
          else if (fresh.length) toast.info?.(fresh[0].title);
        }
        knownIdsRef.current = new Set(nt.map((n) => n.id));
        setNotifs(nt);
      } catch { /* transient network issue — next poll retries */ }
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [caregiverId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function sendEscalation() {
    const reason = escReason.trim();
    if (!reason) return;
    setEscSending(true);
    try {
      await api.raiseEscalation({ caregiver_id: caregiverId, patient_id: patientId, reason });
      setEscOpen(false);
      setEscReason("");
      toast.success("Sent — the care team has been notified and will review urgently");
    } catch (e) { toast.error(e.message); }
    finally { setEscSending(false); }
  }

  // Load the AI guide when the Understand tab opens (cached per patient per day).
  useEffect(() => {
    if (section !== "understand" || !overview || guide || guideLoading) return;
    const cacheKey = `shifa_edu_${patientId}_${new Date().toDateString()}`;
    const cached = localStorage.getItem(cacheKey);
    if (cached) { setGuide(cached); return; }
    setGuideLoading(true);
    setGuideError("");
    api.caregiverEducation(caregiverId, patientId)
      .then((res) => {
        setGuide(res.guide);
        try { localStorage.setItem(cacheKey, res.guide); } catch { /* full */ }
      })
      .catch((e) => setGuideError(e.message))
      .finally(() => setGuideLoading(false));
  }, [section, overview]); // eslint-disable-line react-hooks/exhaustive-deps

  // Reset per-patient AI state when switching patients.
  useEffect(() => { setGuide(""); setGuideError(""); setEscOpen(false); }, [patientId]);

  async function join(e) {
    e?.preventDefault();
    setLinking(true);
    setError("");
    try {
      const res = await api.carerJoin(joinCode);
      setJoinCode("");
      await loadPatients(res.patient_id);
      setManageOpen(false);
      toast.success(`You're now connected to ${res.name}`);
    } catch (err) { setError(err.message); toast.error(err.message); }
    finally { setLinking(false); }
  }

  const initials = overview ? overview.patient.name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase() : "?";
  const apptDates = overview?.upcoming_appointments?.map((a) => a.when) || [];
  const urgentCount = notifs.filter((n) => n.urgent).length;
  const status = statusFromOverview(overview, urgentCount);
  // Visualizations derived from the same overview data (no new data fetched).
  const painData = (overview?.recent_symptoms || [])
    .filter((s) => s.pain_level != null)
    .slice()
    .reverse()
    .map((s, idx) => ({ i: idx + 1, pain: s.pain_level }));
  const adherencePct = Math.round((overview?.adherence_rate ?? 0) * 100);
  const adherenceFill = adherencePct >= 85 ? color["success"] : adherencePct >= 70 ? color["warning"] : color["danger"];

  return (
    <div className="grid" style={{ gap: 20 }}>
      <div className="care-hub-header">
        <div className="row" style={{ gap: 14 }}>
          <div className="avatar" style={{ width: 52, height: 52, fontSize: "1.15rem", background: "var(--gradient-secondary)" }}>
            {initials}
          </div>
          <div>
            <div className="muted" style={{ fontSize: ".72rem", textTransform: "uppercase", letterSpacing: ".06em", fontWeight: 700 }}>
              Caring for
            </div>
            <div style={{ fontWeight: 800, fontSize: "1.3rem", fontFamily: "var(--font-display)" }}>
              {overview ? overview.patient.name : `Patient #${patientId}`}
            </div>
          </div>
          <span className="status-pulse" style={{ "--pulse-color": status.color }}>
            <span className="status-pulse-dot" /> {status.label}
          </span>
        </div>
        <button className="btn secondary sm" onClick={() => setManageOpen((o) => !o)}>
          {manageOpen ? "✕ Close" : patients?.length > 1 ? "Switch person / add" : "Add a family member"}
        </button>
      </div>

      <AnimatePresence>
        {manageOpen && (
          <motion.div
            className="card"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            style={{ overflow: "hidden" }}
          >
            {patients?.length > 0 && (
              <>
                <h3 className="card-title">Your family members</h3>
                <div className="row wrap" style={{ gap: 8, marginBottom: 16 }}>
                  {patients.map((p) => (
                    <button
                      key={p.id}
                      className={`btn ${p.id === patientId ? "" : "secondary"} sm`}
                      aria-pressed={p.id === patientId}
                      onClick={() => { setPatientId(p.id); setManageOpen(false); }}
                    >
                      {p.name}
                    </button>
                  ))}
                </div>
              </>
            )}
            <h3 className="card-title">Connect to someone new</h3>
            <p className="card-sub">Ask them to open <strong>Security &amp; Privacy</strong> in their Sanadi app and create a code for you. They choose what you can see.</p>
            <form className="row wrap" style={{ gap: 10, alignItems: "flex-end" }} onSubmit={join}>
              <label className="field" style={{ maxWidth: 240, margin: 0 }}>
                <span>Their code</span>
                <input
                  value={joinCode}
                  onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                  placeholder="ABCD-2345"
                  autoComplete="off"
                  autoCapitalize="characters"
                  maxLength={12}
                  required
                />
              </label>
              <button className="btn" type="submit" disabled={linking || joinCode.trim().length < 6}>{linking ? "Connecting…" : "Connect"}</button>
            </form>
          </motion.div>
        )}
      </AnimatePresence>

      <ErrorNote message={error} />

      {loading ? (
        <><SkeletonStatGrid count={3} /><SkeletonList /></>
      ) : !overview ? (
        <EmptyState icon="lock" title="No family members connected yet" hint="Ask your family member for a code from their Security & Privacy page, then tap 'Add a family member' above." />
      ) : (
        <>
          {urgentCount > 0 && (
            <motion.div
              className="card"
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              style={{ background: "var(--danger-100)", borderColor: "var(--danger)" }}
            >
              <div className="row between" style={{ flexWrap: "wrap", gap: 12 }}>
                <div className="lead" style={{ display: "flex", gap: 12, alignItems: "center" }}>
                  <div className="dot" style={{ fontSize: "1.4rem" }}><Glyph name="siren" /></div>
                  <div>
                    <div style={{ fontWeight: 800 }}>{notifs.find((n) => n.urgent)?.title}</div>
                    <div className="muted" style={{ fontSize: ".85rem" }}>
                      {notifs.find((n) => n.urgent)?.body}
                    </div>
                  </div>
                </div>
                <button
                  className="btn danger sm"
                  onClick={() => {
                    setEscReason(notifs.find((n) => n.urgent)?.title || "");
                    setEscOpen(true);
                  }}
                >
                  <Glyph name="ambulance" /> Request urgent review
                </button>
              </div>
            </motion.div>
          )}

          <AnimatePresence>
            {escOpen && (
              <motion.div
                className="card"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                style={{ overflow: "hidden" }}
              >
                <h3 className="card-title"><Glyph name="ambulance" /> Request urgent review</h3>
                <p className="card-sub">
                  This goes straight to the top of the care team's queue. Dr. will see it immediately
                  and you'll be notified when it's reviewed.
                </p>
                <textarea
                  value={escReason}
                  onChange={(e) => setEscReason(e.target.value)}
                  placeholder={`Describe what's worrying you about ${overview.patient.name}…`}
                  maxLength={400}
                  style={{ minHeight: 90, resize: "vertical" }}
                />
                <div className="row" style={{ marginTop: 10, gap: 10 }}>
                  <button className="btn danger" onClick={sendEscalation} disabled={escSending || !escReason.trim()}>
                    {escSending ? "Sending…" : "Send to care team"}
                  </button>
                  <button className="btn ghost" onClick={() => setEscOpen(false)}>Cancel</button>
                </div>
              </motion.div>
            )}
          </AnimatePresence>

          {section === "overview" && (
            <motion.div className="grid" style={{ gap: 20 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <Panes labels={["Summary", "Daily check-ins", "Recent symptoms"]}>
              <div className="grid">
              <div className="grid cols-3">
                {"adherence_rate" in overview && (
                  <StatCard icon="ok" value={`${Math.round(overview.adherence_rate * 100)}%`} label="Adherence" accent={color["secondary"]} />
                )}
                {"missed_doses" in overview && (
                  <StatCard icon="warning" value={overview.missed_doses} label="Missed doses" accent={color["warning"]} />
                )}
                {"upcoming_appointments" in overview && (
                  <StatCard icon="calendar" value={overview.upcoming_appointments.length} label="Upcoming visits" accent={color["accent"]} />
                )}
              </div>
              {"adherence_rate" in overview && (
                <div className="grid cols-2">
                  <div className="card">
                    <h3 className="card-title">Medication adherence</h3>
                    <p className="card-sub">Doses taken as prescribed</p>
                    <div style={{ position: "relative", width: "100%", maxWidth: 240, margin: "0 auto" }}>
                      <ResponsiveContainer width="100%" height={190}>
                        <RadialBarChart innerRadius="72%" outerRadius="100%" data={[{ name: "Adherence", value: adherencePct }]} startAngle={90} endAngle={-270}>
                          <PolarAngleAxis type="number" domain={[0, 100]} tick={false} />
                          <RadialBar dataKey="value" cornerRadius={12} background fill={adherenceFill} />
                        </RadialBarChart>
                      </ResponsiveContainer>
                      <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", pointerEvents: "none" }}>
                        <div style={{ fontSize: "1.9rem", fontWeight: 800 }}>{adherencePct}%</div>
                      </div>
                    </div>
                  </div>
                  <div className="card">
                    <h3 className="card-title">Pain trend</h3>
                    <p className="card-sub">Recent check-ins · watch the line, not one number</p>
                    {painData.length === 0 ? (
                      <EmptyState icon="trend" title="No pain logged yet" />
                    ) : (
                      <ResponsiveContainer width="100%" height={190}>
                        <AreaChart data={painData} margin={{ top: 10, right: 12, left: -24, bottom: 0 }}>
                          <defs>
                            <linearGradient id="painFill" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="0%" stopColor={color["danger"]} stopOpacity={0.35} />
                              <stop offset="100%" stopColor={color["danger"]} stopOpacity={0.02} />
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" stroke={color["border"]} />
                          <XAxis dataKey="i" tick={{ fontSize: 11 }} stroke={color["border"]} />
                          <YAxis domain={[0, 10]} tick={{ fontSize: 11 }} stroke={color["border"]} />
                          <Tooltip formatter={(v) => [`${v}/10`, "Pain"]} labelFormatter={(l) => `Check-in ${l}`} contentStyle={{ borderRadius: 12, border: "none" }} />
                          <ReferenceLine y={7} stroke={color["warning"]} strokeDasharray="4 4" label={{ value: "watch", fontSize: 10, fill: color["warning"], position: "insideTopRight" }} />
                          <Area type="monotone" dataKey="pain" stroke={color["danger"]} strokeWidth={2.5} fill="url(#painFill)" dot={{ r: 3 }} />
                        </AreaChart>
                      </ResponsiveContainer>
                    )}
                  </div>
                </div>
              )}
              </div>
              {/* Check-ins are shared under "Symptoms, pain & check-ins". */}
              {patients.find((p) => p.id === patientId)?.scopes?.includes("symptoms") ? (
                <CheckinTrendCard patientId={patientId} patientName={overview.patient.name} />
              ) : null}
              {overview.recent_symptoms && (
                <div className="card">
                  <h3 className="card-title">Recent symptoms</h3>
                  {overview.recent_symptoms.length === 0 ? (
                    <EmptyState icon="doctor" title="None recorded" />
                  ) : <Paged items={overview.recent_symptoms} size={6} phone={5}>{(s, i) => (
                    <div className="list-row" key={i}>
                      <div className="lead"><div className="dot"><Glyph name="note" /></div><div>{s.description}</div></div>
                      {s.pain_level != null && <span className="badge amber">Pain {s.pain_level}/10</span>}
                    </div>
                  )}</Paged>}
                </div>
              )}
              </Panes>
            </motion.div>
          )}

          {section === "alerts" && (
            <motion.div className="card" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <div className="row between" style={{ flexWrap: "wrap", gap: 10 }}>
                <div>
                  <h3 className="card-title"><Glyph name="bell" /> Safety alerts</h3>
                  <p className="card-sub">Live — checks for new alerts every 20 seconds</p>
                </div>
                <button className="btn danger sm" onClick={() => setEscOpen(true)}>
                  <Glyph name="ambulance" /> Request urgent review
                </button>
              </div>
              {notifs.length === 0 ? (
                <EmptyState icon="bell-off" title="No alerts" hint="Emergency events appear here." />
              ) : <Paged items={notifs} size={4} phone={4}>{(n) => (
                <div className="list-row" key={n.id}>
                  <div className="lead">
                    <div className="dot">{n.urgent ? <Glyph name="siren" /> : <Glyph name="bell" />}</div>
                    <div>
                      <div style={{ fontWeight: 700 }}>{n.title}</div>
                      <div className="muted" style={{ fontSize: ".82rem" }}>{n.body}</div>
                    </div>
                  </div>
                  {n.urgent && <span className="badge red">Urgent</span>}
                </div>
              )}</Paged>}
            </motion.div>
          )}

          {section === "understand" && (
            <motion.div className="card" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
              <div className="row between" style={{ flexWrap: "wrap", gap: 10 }}>
                <div>
                  <h3 className="card-title"><Glyph name="brain" /> Understanding {overview.patient.name.split(" ")[0]}'s condition</h3>
                  <p className="card-sub">
                    What's normal, what to know, and when to actually worry — written for you, not for doctors
                  </p>
                </div>
                <button
                  className="btn ghost sm"
                  disabled={guideLoading}
                  onClick={() => {
                    localStorage.removeItem(`shifa_edu_${patientId}_${new Date().toDateString()}`);
                    setGuide("");
                    setGuideError("");
                  }}
                >
                  ↻ Refresh
                </button>
              </div>
              {guideLoading ? (
                <div className="pulse muted" style={{ padding: "18px 0" }}>
                  <Glyph name="brain" /> Writing a guide based on {overview.patient.name.split(" ")[0]}'s condition and recent symptoms…
                </div>
              ) : guideError ? (
                <ErrorNote message={guideError} />
              ) : guide ? (
                <div style={{ lineHeight: 1.65 }}><Markdown text={guide} /></div>
              ) : null}
            </motion.div>
          )}

          {section === "calendar" && (
            <motion.div className="grid" style={{ gap: 20 }} initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
<Panes side labels={["Calendar", "Location", "Routine"]}>
                <div className="card">
                  <h3 className="card-title"><Glyph name="calendar" /> Appointment calendar</h3>
                  <p className="card-sub">Highlighted days have a scheduled visit</p>
                  <MiniCalendar highlightDates={apptDates} />
                </div>
                <div className="card">
                  <h3 className="card-title"><Glyph name="pin" /> Patient location</h3>
                  <p className="card-sub">Live location sharing</p>
                  <div className="location-placeholder">
                    <span style={{ fontSize: "2rem" }}><Glyph name="map" /></span>
                    <div className="muted" style={{ fontSize: ".85rem", marginTop: 6 }}>Location sharing isn't enabled yet</div>
                  </div>
                </div>
              <div className="card">
                <h3 className="card-title"><Glyph name="calendar" /> Daily routine tracker</h3>
                <p className="card-sub">Shared reminders for this patient's routine</p>
                <ReminderList storageKey={`shifa_caregiver_routine_${patientId}`} placeholder="e.g. Morning walk, breakfast, medication check" />
              </div>
              </Panes>
</motion.div>
          )}
        </>
      )}
    </div>
  );
}

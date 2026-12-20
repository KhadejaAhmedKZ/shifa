import { color, chart } from "../styles/tokens.js";
import { appLocale } from "../i18n/translator.js";
import { useEffect, useState } from "react";
import { useAuth } from "../context/AuthContext.jsx";
import { api } from "../api/client.js";
import { StatCard, EmptyState, ErrorNote } from "../components/ui.jsx";
import { SkeletonStatGrid, SkeletonList } from "../components/Skeleton.jsx";
import Glyph from "../components/Glyph.jsx";
import Panes, { Paged } from "../components/Panes.jsx";

export default function PatientDashboard() {
  const { user } = useAuth();
  const [dash, setDash] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const patientId = user.id;

  async function load() {
    setLoading(true);
    try {
      setDash(await api.dashboard(patientId));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { load(); }, [patientId]);

  if (error) return <ErrorNote message={error} />;

  const fmt = (iso) => new Date(iso).toLocaleString(appLocale(), { dateStyle: "medium", timeStyle: "short" });

  if (loading || !dash) {
    return (
      <div className="grid" style={{ gap: 22 }}>
        <div className="page-head"><h1>My Health</h1></div>
        <SkeletonStatGrid />
        <div className="grid cols-2"><SkeletonList /><SkeletonList /></div>
      </div>
    );
  }

  return (
    <div className="grid" style={{ gap: 22 }}>
      <div className="page-head">
        <h1>{dash.patient.name}'s Health</h1>
        <p>{dash.patient.conditions || "No conditions on record"}</p>
      </div>

      <div className="grid cols-4">
        <StatCard icon="pill" value={dash.medications.length} label="Active medications" accent={color["primary"]} />
        <StatCard icon="ok" value={`${Math.round(dash.adherence_rate * 100)}%`} label="Adherence" accent={color["success"]} />
        <StatCard icon="calendar" value={dash.appointments.length} label="Upcoming visits" accent={chart[6]} />
        <StatCard icon="doctor" value={dash.recent_symptoms.length} label="Symptom logs" accent={color["warning"]} />
      </div>

      <Panes side labels={["Medications", "Appointments", "Symptoms"]}>
        <div className="card">
          <h3 className="card-title"><Glyph name="pill" /> Medications</h3>
          <p className="card-sub">Your current prescriptions</p>
          {dash.medications.length === 0 ? (
            <EmptyState icon="pill" title="No medications yet" />
          ) : (
            <Paged items={dash.medications} size={4} phone={4}>{(m) => (
              <div className="list-row" key={m.id}>
                <div className="lead">
                  <div className="dot"><Glyph name="pill" /></div>
                  <div>
                    <div style={{ fontWeight: 700 }}>{m.name}</div>
                    <div className="muted" style={{ fontSize: ".85rem" }}>{m.dosage} · {m.schedule || "as needed"}</div>
                  </div>
                </div>
                <span className="badge green">Active</span>
              </div>
            )}</Paged>
          )}
        </div>

        <div className="card">
          <h3 className="card-title"><Glyph name="calendar" /> Upcoming appointments</h3>
          <p className="card-sub">Your scheduled visits</p>
          {dash.appointments.length === 0 ? (
            <EmptyState icon="calendar" title="No upcoming appointments" />
          ) : (
            <Paged items={dash.appointments} size={4} phone={4}>{(a) => (
              <div className="list-row" key={a.id}>
                <div className="lead">
                  <div className="dot"><Glyph name="hospital" /></div>
                  <div>
                    <div style={{ fontWeight: 700 }}>{a.department}</div>
                    <div className="muted" style={{ fontSize: ".85rem" }}>{a.reason || "General visit"}</div>
                  </div>
                </div>
                <span className="badge">{fmt(a.scheduled_for)}</span>
              </div>
            )}</Paged>
          )}
        </div>
      <div className="card">
        <h3 className="card-title"><Glyph name="doctor" /> Recent symptoms</h3>
        <p className="card-sub">Tracked check-ins and pain levels</p>
        {dash.recent_symptoms.length === 0 ? (
          <EmptyState icon="doctor" title="No symptoms logged" hint="Log symptoms from the AI Assistant or Medications page." />
        ) : (
          <Paged items={dash.recent_symptoms} size={3} phone={3}>{(s) => (
            <div className="list-row" key={s.id}>
              <div className="lead">
                <div className="dot"><Glyph name="note" /></div>
                <div>
                  <div style={{ fontWeight: 600 }}>{s.description}</div>
                  <div className="muted" style={{ fontSize: ".8rem" }}>{fmt(s.logged_at)}</div>
                </div>
              </div>
              {s.pain_level != null && (
                <span className={"badge " + (s.pain_level >= 7 ? "red" : s.pain_level >= 4 ? "amber" : "green")}>
                  Pain {s.pain_level}/10
                </span>
              )}
            </div>
          )}</Paged>
        )}
      </div>
      </Panes>

      
    </div>
  );
}

import { appLocale } from "../i18n/translator.js";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";
import { api } from "../api/client.js";
import { EmptyState, ErrorNote } from "../components/ui.jsx";
import { SkeletonList } from "../components/Skeleton.jsx";
import VideoVisit from "../components/VideoVisit.jsx";
import Glyph from "../components/Glyph.jsx";
import Panes, { Paged } from "../components/Panes.jsx";

const DEPARTMENTS = ["General", "Cardiology", "Orthopedics", "Physiotherapy", "Neurology", "Pediatrics", "Respiratory", "Maternity"];

export default function Appointments() {
  const { user } = useAuth();
  const toast = useToast();
  const patientId = user.id;
  const [appts, setAppts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const location = useLocation();
  const prefill = location.state || {};
  const [form, setForm] = useState({
    department: prefill.department || "General",
    reason: prefill.place ? `Visit at ${prefill.place}` : "",
    scheduled_for: "",
    is_video: false,
  });
  const [saving, setSaving] = useState(false);
  const [activeVisit, setActiveVisit] = useState(null); // appointment being joined

  async function load() {
    setLoading(true);
    try {
      setAppts(await api.appointments(patientId));
    } catch (e) { setError(e.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, [patientId]);

  async function book(e) {
    e.preventDefault();
    if (!form.scheduled_for) return;
    setSaving(true);
    setError("");
    try {
      // Send the datetime-local value as-is (wall-clock time). Converting via
      // toISOString() would shift it to UTC, then the naive value would be
      // displayed back as local time — showing the wrong hour to anyone not
      // in UTC.
      await api.bookAppointment({
        patient_id: patientId,
        department: form.department,
        reason: form.reason,
        scheduled_for: form.scheduled_for,
        is_video: form.is_video,
      });
      setForm({ department: "General", reason: "", scheduled_for: "", is_video: false });
      await load();
      toast.success("Appointment booked ✓");
    } catch (e) { setError(e.message); toast.error(e.message); }
    finally { setSaving(false); }
  }

  async function cancel(id) {
    try {
      await api.cancelAppointment(id);
      await load();
      toast.info("Appointment cancelled");
    } catch (e) { setError(e.message); toast.error(e.message); }
  }

  const fmt = (iso) => new Date(iso).toLocaleString(appLocale(), { dateStyle: "full", timeStyle: "short" });

  return (
    <div className="grid" style={{ gap: 22 }}>
      <div className="page-head">
        <h1>Appointments</h1>
        <p>Book and manage your visits — handled by the Operations agent.</p>
      </div>

      <ErrorNote message={error} />

      <Panes side labels={["Book", "Your appointments"]}>
        <div className="card">
          <h3 className="card-title">Book an appointment</h3>
          <p className="card-sub">Choose a department and time</p>
          <form onSubmit={book}>
            <div className="field-row">
              <label className="field">
              <span>Department</span>
              <select value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })}>
                {DEPARTMENTS.map((d) => <option key={d}>{d}</option>)}
              </select>
            </label>
            <label className="field">
              <span>Reason</span>
              <input value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} placeholder="e.g. Follow-up checkup" />
            </label>
            </div>
            <label className="field">
              <span>Date & time</span>
              <input type="datetime-local" value={form.scheduled_for} onChange={(e) => setForm({ ...form, scheduled_for: e.target.value })} required />
            </label>
            <label className="badge gray" style={{ padding: "10px 14px", cursor: "pointer", marginBottom: 14, display: "inline-flex" }}>
              <input
                type="checkbox"
                checked={form.is_video}
                onChange={(e) => setForm({ ...form, is_video: e.target.checked })}
                style={{ width: "auto", marginRight: 8 }}
              />
              <Glyph name="video" /> Video visit — meet the doctor online
            </label>
            <button className="btn block" disabled={saving}>{saving ? "Booking…" : <><Glyph name="calendar" /> Book appointment</>}</button>
          </form>
        </div>

        <div className="card">
          <h3 className="card-title">Your appointments</h3>
          <p className="card-sub">Scheduled and past visits</p>
          {loading ? <SkeletonList rows={3} bare /> : appts.length === 0 ? (
            <EmptyState icon="calendar" title="No appointments yet" hint="Book one on the left." />
          ) : (
            <Paged items={appts} size={3} phone={3}>{(a) => (
              <div className="list-row" key={a.id}>
                <div className="lead">
                  <div className="dot">{a.is_video ? <Glyph name="video" /> : <Glyph name="hospital" />}</div>
                  <div>
                    <div style={{ fontWeight: 700 }}>{a.department}{a.is_video ? " · video" : ""}</div>
                    <div className="muted" style={{ fontSize: ".82rem" }}>{a.reason || "General"} · {fmt(a.scheduled_for)}</div>
                  </div>
                </div>
                <div className="row">
                  <span className={"badge " + (a.status === "cancelled" ? "gray" : a.status === "completed" ? "green" : "")}>{a.status}</span>
                  {a.status === "scheduled" && a.is_video && (
                    <button className="btn sm" onClick={() => setActiveVisit(a)}><Glyph name="video" /> Join</button>
                  )}
                  {a.status === "scheduled" && (
                    <button className="btn danger sm" onClick={() => cancel(a.id)}>Cancel</button>
                  )}
                </div>
              </div>
            )}</Paged>
          )}
        </div>
      </Panes>

      {activeVisit && <VideoVisit appointment={activeVisit} onClose={() => setActiveVisit(null)} />}
    </div>
  );
}

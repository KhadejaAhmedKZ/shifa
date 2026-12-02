import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarCheck } from "lucide-react";
import Modal from "./Modal.jsx";
import { api } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";

export const DEPARTMENTS = ["General", "Cardiology", "Orthopedics", "Physiotherapy", "Neurology", "Pediatrics", "Respiratory", "Maternity"];

// Tomorrow at 10:00 in the user's local time, formatted for <input type="datetime-local">.
function defaultSlot() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  d.setHours(10, 0, 0, 0);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/**
 * Book a visit without leaving the page you're on. Used by Find a doctor and
 * Body Map; after booking you stay where you were, with a link to your visits.
 *
 * props.booking: { department, place, doctor } | null (null = closed)
 */
export default function BookVisitDialog({ booking, onClose }) {
  const { user } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState({ department: "General", reason: "", scheduled_for: "", is_video: false });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!booking) return;
    const dept = DEPARTMENTS.includes(booking.department) ? booking.department : "General";
    const where = [booking.doctor, booking.place].filter(Boolean).join(", ");
    setForm({ department: dept, reason: where ? `Visit with ${where}` : "", scheduled_for: defaultSlot(), is_video: false });
    setError("");
    setDone(false);
  }, [booking]);

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setError("");
    try {
      // datetime-local value is sent as wall-clock time (no UTC shift).
      await api.bookAppointment({ patient_id: user.id, ...form });
      setDone(true);
      toast.success("Appointment booked");
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  const title = booking?.doctor ? `Book with ${booking.doctor}` : booking?.place ? `Book at ${booking.place}` : "Book a visit";

  return (
    <Modal open={!!booking} onClose={onClose} title={title}>
      {done ? (
        <div className="book-done">
          <CalendarCheck size={40} aria-hidden="true" />
          <p className="book-done-title">You're booked</p>
          <p className="muted">
            {form.department} · {new Date(form.scheduled_for).toLocaleString(undefined, { dateStyle: "full", timeStyle: "short" })}
          </p>
          <div className="row" style={{ gap: 10, justifyContent: "center", flexWrap: "wrap" }}>
            <button className="btn" onClick={onClose}>Done</button>
            <Link className="btn secondary" to="/appointments" onClick={onClose}>See my appointments</Link>
          </div>
        </div>
      ) : (
        <form onSubmit={submit}>
          <label className="field">
            <span>Department</span>
            <select value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })}>
              {DEPARTMENTS.map((d) => <option key={d}>{d}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Date & time</span>
            <input type="datetime-local" required value={form.scheduled_for}
              onChange={(e) => setForm({ ...form, scheduled_for: e.target.value })} />
          </label>
          <label className="field">
            <span>Reason (optional)</span>
            <input value={form.reason} placeholder="e.g. Follow-up for knee pain…" autoComplete="off"
              onChange={(e) => setForm({ ...form, reason: e.target.value })} />
          </label>
          <label className="check-row">
            <input type="checkbox" checked={form.is_video} onChange={(e) => setForm({ ...form, is_video: e.target.checked })} />
            Video visit — meet the doctor online
          </label>
          {error && <p className="field-error" role="alert">{error}</p>}
          <div className="row" style={{ gap: 10, marginTop: 16 }}>
            <button className="btn" type="submit" disabled={saving}>{saving ? "Booking…" : "Confirm booking"}</button>
            <button className="btn ghost" type="button" onClick={onClose}>Cancel</button>
          </div>
        </form>
      )}
    </Modal>
  );
}

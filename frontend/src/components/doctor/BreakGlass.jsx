import { useEffect, useState } from "react";
import { Siren } from "lucide-react";
import { api } from "../../api/client.js";
import { appLocale } from "../../i18n/translator.js";
import { ErrorNote } from "../ui.jsx";

const REASON_MIN = 20;
const until = (iso) => new Date(iso).toLocaleTimeString(appLocale(), { timeStyle: "short" });

/** Emergency ("break-glass") access to a patient outside your care team.
 *  Needs a written reason, ends on its own, and the patient is told. */
export default function BreakGlass({ onChange }) {
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [reason, setReason] = useState("");
  const [active, setActive] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = () => api.myBreakGlass().then(setActive).catch(() => setActive([]));
  useEffect(() => { load(); }, []);

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const res = await api.breakGlass(email.trim(), reason.trim());
      if (res.already_on_care_team) setError(`${res.patient_name} is already on your care team.`);
      else { setEmail(""); setReason(""); setOpen(false); }
      await load();
      onChange?.();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function end(id) {
    setBusy(true);
    try { await api.endBreakGlass(id); await load(); onChange?.(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return (
    <div className="card break-glass" style={{ padding: 12 }}>
      <div style={{ fontWeight: 800, fontSize: ".86rem" }}><Siren size={15} aria-hidden="true" /> Emergency access</div>
      {active.length > 0 && (
        <ul className="active-list">
          {active.map((a) => (
            <li key={a.id}>
              <span><strong>{a.patient_name}</strong> <span className="muted small">until {until(a.expires_at)}</span></span>
              <button className="btn ghost sm" disabled={busy} onClick={() => end(a.id)}>End now</button>
            </li>
          ))}
        </ul>
      )}
      {!open ? (
        <button className="btn-link" onClick={() => setOpen(true)}>Open a patient outside my care team…</button>
      ) : (
        <form onSubmit={submit} className="grid" style={{ gap: 8, marginTop: 8 }}>
          <p className="muted small">
            For emergencies only. Access ends on its own after a few hours. It is logged, and the patient is told who
            opened their record and why.
          </p>
          <label>Patient's email
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" />
          </label>
          <label>Reason (at least {REASON_MIN} characters)
            <textarea required minLength={REASON_MIN} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          <ErrorNote message={error} />
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn danger" disabled={busy || reason.trim().length < REASON_MIN}>Open emergency access</button>
            <button type="button" className="btn ghost" onClick={() => { setOpen(false); setError(""); }}>Cancel</button>
          </div>
        </form>
      )}
      {!open && <ErrorNote message={error} />}
    </div>
  );
}

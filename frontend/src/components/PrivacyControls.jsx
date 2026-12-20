import { useEffect, useState } from "react";
import { Copy, UserPlus, UserMinus, Eye, Loader2, Stethoscope, Siren } from "lucide-react";
import { api } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";
import { appLocale } from "../i18n/translator.js";
import Panes, { Paged } from "./Panes.jsx";

const SCOPE_LABEL = {
  medications: "Medicines",
  appointments: "Appointments",
  symptoms: "Symptoms, pain & check-ins",
  safety: "Safety alerts",
};
const ROLE_LABEL = { caregiver: "Primary Carer", provider: "Doctor" };
const when = (iso) => new Date(iso).toLocaleString(appLocale(), { dateStyle: "medium", timeStyle: "short" });

/** The patient decides who sees their records — and can see who looked. */
export default function PrivacyControls() {
  const { user } = useAuth();
  const toast = useToast();
  const pid = user?.id;
  const [carers, setCarers] = useState([]);
  const [log, setLog] = useState([]);
  const [team, setTeam] = useState({ doctors: [], emergency_access: [] });
  const [scopes, setScopes] = useState({ medications: true, appointments: true, symptoms: true, safety: true });
  const [invite, setInvite] = useState(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  async function load() {
    try {
      const [c, l, t] = await Promise.all([api.carers(pid), api.accessLog(pid), api.careTeam(pid)]);
      setCarers(c); setLog(l); setTeam(t);
    } catch (e) { toast.error(e.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { if (pid) load(); }, [pid]); // eslint-disable-line react-hooks/exhaustive-deps

  async function makeInvite() {
    setBusy(true);
    try {
      setInvite(await api.carerInvite(pid, Object.keys(scopes).filter((k) => scopes[k])));
    } catch (e) { toast.error(e.message); }
    finally { setBusy(false); }
  }

  async function remove(c) {
    if (!window.confirm(`Stop sharing your health information with ${c.name}?`)) return;
    try {
      await api.removeCarer(pid, c.caregiver_id);
      toast.success(`${c.name} no longer has access`);
      load();
    } catch (e) { toast.error(e.message); }
  }

  const copy = async () => {
    try { await navigator.clipboard.writeText(invite.code); toast.success("Code copied"); } catch { /* ignore */ }
  };

  return (
    <Panes side className="privacy-controls" labels={["Family carers", "Your doctors", "Who opened your record"]}>
      <div className="card">
        <h2 className="card-title"><UserPlus size={18} aria-hidden="true" /> Share with a family carer</h2>
        <p className="muted">Choose what they can see, then give them the one-time code. It works once and expires in 48 hours.</p>
        <fieldset className="scope-picks">
          <legend className="sr-only">What the carer can see</legend>
          {Object.entries(SCOPE_LABEL).map(([k, label]) => (
            <label key={k} className="scope-pick">
              <input type="checkbox" checked={scopes[k]} onChange={(e) => setScopes({ ...scopes, [k]: e.target.checked })} />
              {label}
            </label>
          ))}
        </fieldset>
        <p className="muted small">Carers never see your private AI chats.</p>
        {invite ? (
          <div className="invite-code" role="status">
            <span className="muted">Their code</span>
            <strong translate="no">{invite.code.slice(0, 4)}-{invite.code.slice(4)}</strong>
            <button className="btn ghost sm" onClick={copy}><Copy size={15} aria-hidden="true" /> Copy</button>
            <span className="muted small">Valid until {when(invite.expires_at)}</span>
          </div>
        ) : (
          <button className="btn" onClick={makeInvite} disabled={busy || !Object.values(scopes).some(Boolean)}>
            {busy ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <UserPlus size={16} aria-hidden="true" />} Create a code
          </button>
        )}

        <h3 className="privacy-sub">People with access</h3>
        {loading ? <p className="muted">Loading…</p> : carers.length === 0 ? (
          <p className="muted">No carers yet.</p>
        ) : (
          <ul className="carer-list">
            {carers.map((c) => (
              <li key={c.caregiver_id}>
                <div>
                  <strong>{c.name}</strong>
                  <span className="muted small">{c.scopes.map((s) => SCOPE_LABEL[s] || s).join(" · ") || "No areas"}</span>
                </div>
                <button className="btn ghost sm danger-text" onClick={() => remove(c)} aria-label={`Remove access for ${c.name}`}>
                  <UserMinus size={15} aria-hidden="true" /> Remove
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="card">
        <h2 className="card-title"><Stethoscope size={18} aria-hidden="true" /> Your doctors</h2>
        <p className="muted">Only doctors on your care team can open your record.</p>
        {loading ? <p className="muted">Loading…</p> : team.doctors.length === 0 ? (
          <p className="muted">No doctor is on your care team yet.</p>
        ) : (
          <ul className="carer-list">
            {team.doctors.map((d) => (
              <li key={d.id}><div><strong>{d.name}</strong><span className="muted small">Since {when(d.since)}</span></div></li>
            ))}
          </ul>
        )}
        <h3 className="privacy-sub"><Siren size={15} aria-hidden="true" /> Emergency access</h3>
        <p className="muted small">
          In an emergency another doctor can open your record for {team.emergency_hours || 4} hours. They must write a
          reason, and we tell you straight away.
        </p>
        {team.emergency_access.length === 0 ? (
          <p className="muted">No emergency access so far.</p>
        ) : (
          <ul className="access-log">
            {team.emergency_access.map((e) => (
              <li key={e.id}>
                <span>
                  <strong>{e.provider_name}</strong>
                  {e.active && <span className="pill warn">Open now</span>}
                </span>
                <span className="muted small">“{e.reason}” · {when(e.opened_at)} → {when(e.expires_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="card">
        <h2 className="card-title"><Eye size={18} aria-hidden="true" /> Who opened your record</h2>
        <p className="muted">Every time a carer or doctor looks at your information, it shows here.</p>
        {loading ? <p className="muted">Loading…</p> : log.length === 0 ? (
          <p className="muted">Nobody has opened your record yet.</p>
        ) : (
          <ul className="access-log">
            <Paged items={log.slice(0, 12)} size={5} phone={5}>{(e, i) => (
              <li key={i}>
                <span><strong>{e.name}</strong> <span className="muted">· {ROLE_LABEL[e.role] || e.role}</span></span>
                <span className="muted small">{e.what} · {when(e.at)}</span>
              </li>
            )}</Paged>
          </ul>
        )}
      </div>
    </Panes>
  );
}

import { useEffect, useState } from "react";
import { Laptop, Lock, ShieldCheck, ShieldOff } from "lucide-react";
import { useAuth } from "../../context/AuthContext.jsx";
import { api } from "../../api/client.js";
import { ErrorNote } from "../ui.jsx";
import { RecoveryCodes, SetupStep } from "./TwoStep.jsx";
import { cleanCode, PASSWORD_MAX, PASSWORD_MIN, passwordHint } from "../../utils/passwordRules.js";

/** Privacy page card: two-step sign-in and password change. */
export default function SignInSecurity() {
  const { logoutAll } = useAuth();
  const [status, setStatus] = useState(null);
  const [devices, setDevices] = useState([]);
  const [mode, setMode] = useState(""); // "" | setup | off | codes | password
  const [codes, setCodes] = useState(null);
  const [form, setForm] = useState({ password: "", code: "", current: "", next: "" });
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = () => {
    api.mfaStatus().then(setStatus).catch((e) => setError(e.message));
    api.sessions().then(setDevices).catch(() => setDevices([]));
  };
  useEffect(() => { load(); }, []);
  const set = (k, fn = (v) => v) => (e) => setForm((f) => ({ ...f, [k]: fn(e.target.value) }));
  const reset = () => { setMode(""); setForm({ password: "", code: "", current: "", next: "" }); setError(""); };

  async function run(fn, success) {
    setBusy(true);
    setError("");
    setMsg("");
    try { await fn(); if (success) setMsg(success); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  if (codes) return <div className="card"><RecoveryCodes codes={codes} onDone={() => { setCodes(null); reset(); load(); }} /></div>;

  return (
    <section className="card" aria-labelledby="signin-sec">
      <h2 id="signin-sec" className="card-title"><Lock size={20} aria-hidden="true" /> Sign-in security</h2>
      {msg && <p role="status" className="signin-notice">{msg}</p>}

      {mode === "setup" ? (
        <SetupStep onCancel={reset} onDone={() => { reset(); load(); setMsg("Two-step sign-in is on. We sent you a security notice."); }} />
      ) : (
        <div className="security-row">
          <div>
            <strong>Two-step sign-in</strong>{" "}
            {status && (status.enabled
              ? <span className="pill ok"><ShieldCheck size={14} aria-hidden="true" /> On</span>
              : <span className="pill"><ShieldOff size={14} aria-hidden="true" /> Off</span>)}
            <p className="muted">
              {status?.enabled
                ? `Your authenticator app is needed at each sign-in. ${status.recovery_codes_left} recovery codes left.`
                : "Adds a 6-digit code from an app on your phone, so a stolen password is not enough."}
              {status?.required && " Your role requires it."}
            </p>
          </div>
          {status && !status.enabled && <button className="btn" onClick={() => setMode("setup")}>Turn on</button>}
          {status?.enabled && (
            <div className="row" style={{ gap: 8 }}>
              <button className="btn ghost" onClick={() => setMode("codes")}>New recovery codes</button>
              {!status.required && <button className="btn ghost" onClick={() => setMode("off")}>Turn off</button>}
            </div>
          )}
        </div>
      )}

      {(mode === "off" || mode === "codes") && (
        <form className="mt" onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            if (mode === "off") { await api.mfaDisable(form.password, form.code); reset(); load(); setMsg("Two-step sign-in is off."); }
            else setCodes((await api.mfaNewCodes(form.code)).recovery_codes);
          });
        }}>
          {mode === "off" && (
            <label className="field"><span>Your password</span>
              <input type="password" value={form.password} onChange={set("password")} autoComplete="current-password" required />
            </label>
          )}
          <label className="field"><span>6-digit code from your app</span>
            <input value={form.code} onChange={set("code", cleanCode)} inputMode="numeric" autoComplete="one-time-code" required />
          </label>
          <ErrorNote message={error} />
          <div className="row" style={{ gap: 8 }}>
            <button className="btn" disabled={busy || form.code.length !== 6}>{mode === "off" ? "Turn off" : "Make new codes"}</button>
            <button type="button" className="btn ghost" onClick={reset}>Cancel</button>
          </div>
        </form>
      )}

      <div className="security-row mt">
        <div>
          <strong>Password</strong>
          <p className="muted">At least {PASSWORD_MIN} characters. We will notify you whenever it changes.</p>
        </div>
        {mode !== "password" && <button className="btn ghost" onClick={() => setMode("password")}>Change password</button>}
      </div>
      {mode === "password" && (
        <form onSubmit={(e) => {
          e.preventDefault();
          run(async () => { await api.changePassword(form.current, form.next); reset(); }, "Your password was changed.");
        }}>
          <label className="field"><span>Current password</span>
            <input type="password" value={form.current} onChange={set("current")} autoComplete="current-password" required />
          </label>
          <label className="field"><span>New password</span>
            <input type="password" value={form.next} onChange={set("next")} autoComplete="new-password"
                   minLength={PASSWORD_MIN} maxLength={PASSWORD_MAX} aria-describedby="new-pw-hint" required />
          </label>
          <p id="new-pw-hint" className="muted" aria-live="polite">{form.next && passwordHint(form.next)}</p>
          <ErrorNote message={error} />
          <div className="row" style={{ gap: 8 }}>
            <button className="btn" disabled={busy || !!passwordHint(form.next)}>Save</button>
            <button type="button" className="btn ghost" onClick={reset}>Cancel</button>
          </div>
        </form>
      )}
      <div className="security-row mt">
        <div>
          <strong><Laptop size={16} aria-hidden="true" /> Signed-in devices</strong>
          <ul className="device-list">
            {devices.map((d) => (
              <li key={d.id}>
                {shortDevice(d.device)}{d.this_device && <span className="pill ok">This device</span>}
                <span className="muted"> · last used {new Date(d.last_used).toLocaleString()}</span>
              </li>
            ))}
          </ul>
          <p className="muted">Lost a phone or used a shared computer? Sign out everywhere, then sign in again here.</p>
        </div>
        <button className="btn ghost" disabled={busy} onClick={() => run(logoutAll)}>Sign out everywhere</button>
      </div>
      {mode !== "password" && mode !== "off" && mode !== "codes" && <ErrorNote message={error} />}
    </section>
  );
}

// "Mozilla/5.0 (Macintosh; …) … Chrome/…" → "Chrome on Mac"
function shortDevice(agent = "") {
  const browser = /Edg\//.test(agent) ? "Edge" : /Chrome\//.test(agent) ? "Chrome" : /Firefox\//.test(agent) ? "Firefox"
    : /Safari\//.test(agent) ? "Safari" : "Browser";
  const os = /iPhone|iPad/.test(agent) ? "iPhone or iPad" : /Android/.test(agent) ? "Android" : /Mac OS/.test(agent) ? "Mac"
    : /Windows/.test(agent) ? "Windows" : /Linux/.test(agent) ? "Linux" : "";
  return os ? `${browser} on ${os}` : browser;
}

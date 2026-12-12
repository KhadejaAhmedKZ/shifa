import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { KeyRound, Mail } from "lucide-react";
import { api } from "../api/client.js";
import { ErrorNote } from "../components/ui.jsx";
import { PASSWORD_MAX, PASSWORD_MIN, passwordHint } from "../utils/passwordRules.js";

/**
 * Forgot password. Step 1 asks for the email (same answer whether or not it has
 * an account). Step 2 opens from the link: #/reset?token=…  The link works once
 * and expires in 15 minutes. The token stays after "#", so it never reaches a server log.
 */
export default function ResetPassword() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [token, setToken] = useState(params.get("token") || "");
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(null);
  const [password, setPassword] = useState("");
  const [done, setDone] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(fn) {
    setBusy(true);
    setError("");
    try { await fn(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  const hint = password ? passwordHint(password) : "";

  return (
    <div className="reset-wrap">
      <div className="card reset-card">
        <h1><KeyRound size={24} aria-hidden="true" /> Reset your password</h1>
        {done ? (
          <>
            <p role="status">{done}</p>
            <button className="btn block lg gradient mt" onClick={() => navigate("/login")}>Go to sign in</button>
          </>
        ) : token ? (
          <form onSubmit={(e) => { e.preventDefault(); run(async () => setDone((await api.resetConfirm(token, password)).message)); }}>
            <p className="muted">Choose a new password. A short sentence you will remember works well.</p>
            <label className="field">
              <span>New password</span>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                     autoComplete="new-password" minLength={PASSWORD_MIN} maxLength={PASSWORD_MAX}
                     aria-describedby="reset-hint" required autoFocus />
            </label>
            <p id="reset-hint" className="muted" aria-live="polite">{hint || "Looks good."}</p>
            <ErrorNote message={error} />
            <button className="btn block lg gradient mt" disabled={busy || !!hint}>{busy ? "Saving…" : "Save new password"}</button>
          </form>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); run(async () => setSent(await api.resetRequest(email))); }}>
            <p className="muted">We will send a link to your email. It works once and expires in 15 minutes.</p>
            <label className="field">
              <span>Email</span>
              <div className="input-icon-field">
                <span className="lead-ico"><Mail size={16} aria-hidden="true" /></span>
                <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
              </div>
            </label>
            <ErrorNote message={error} />
            {sent ? (
              <div role="status" className="signin-notice">
                {sent.message}
                {sent.dev_token && (
                  <p className="mt">
                    <strong>Local test mode:</strong> no email service is connected yet.{" "}
                    <button type="button" className="btn-link" onClick={() => setToken(sent.dev_token)}>Open the reset link</button>
                  </p>
                )}
              </div>
            ) : (
              <button className="btn block lg gradient mt" disabled={busy}>{busy ? "Sending…" : "Send reset link"}</button>
            )}
          </form>
        )}
        <p className="auth-switch"><Link to="/login">Back to sign in</Link></p>
      </div>
    </div>
  );
}

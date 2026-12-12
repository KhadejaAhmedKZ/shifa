import { useEffect, useState } from "react";
import { ShieldCheck, KeyRound, Copy } from "lucide-react";
import { api } from "../../api/client.js";
import { ErrorNote } from "../ui.jsx";
import { cleanCode } from "../../utils/passwordRules.js";

/** Second sign-in step: a 6-digit code from the authenticator app, or a recovery code. */
export function CodeStep({ mfaToken, onDone, onCancel }) {
  const [useRecovery, setUseRecovery] = useState(false);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = useRecovery ? { mfa_token: mfaToken, recovery_code: code.trim() } : { mfa_token: mfaToken, code };
      onDone(await api.mfaVerify(body));
    } catch (err) {
      setError(err.message);
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} aria-labelledby="code-step-title">
      <h2 id="code-step-title"><ShieldCheck size={22} aria-hidden="true" /> One more step</h2>
      <p className="muted mb">
        {useRecovery
          ? "Type one of the recovery codes you saved. Each code works once."
          : "Open your authenticator app and type the 6-digit code for Sanadi AI."}
      </p>
      <label className="field">
        <span>{useRecovery ? "Recovery code" : "6-digit code"}</span>
        <input
          value={code}
          onChange={(e) => setCode(useRecovery ? e.target.value.slice(0, 20) : cleanCode(e.target.value))}
          inputMode={useRecovery ? "text" : "numeric"}
          autoComplete="one-time-code"
          placeholder={useRecovery ? "abcd-efgh-ijkl" : "123456"}
          autoFocus
          required
        />
      </label>
      <ErrorNote message={error} />
      <button className="btn block lg gradient mt" disabled={busy || (!useRecovery && code.length !== 6)}>
        {busy ? "Checking…" : "Continue"}
      </button>
      <div className="row mt" style={{ justifyContent: "space-between", gap: 10 }}>
        <button type="button" className="btn-link" onClick={() => { setUseRecovery((v) => !v); setCode(""); setError(""); }}>
          {useRecovery ? "Use the app code instead" : "Lost your phone? Use a recovery code"}
        </button>
        {onCancel && <button type="button" className="btn-link" onClick={onCancel}>Back</button>}
      </div>
    </form>
  );
}

/** Shows recovery codes once, with a copy button. */
export function RecoveryCodes({ codes, onDone }) {
  const [copied, setCopied] = useState(false);
  return (
    <div role="region" aria-label="Recovery codes">
      <h3><KeyRound size={20} aria-hidden="true" /> Save your recovery codes</h3>
      <p className="muted">
        If you lose your phone, each code lets you sign in once. Keep them somewhere safe, like a
        printed page at home. They will not be shown again.
      </p>
      <ol className="recovery-codes">
        {codes.map((c) => <li key={c}><code>{c}</code></li>)}
      </ol>
      <div className="row mt" style={{ gap: 10 }}>
        <button
          type="button"
          className="btn ghost"
          onClick={() => navigator.clipboard?.writeText(codes.join("\n")).then(() => setCopied(true))}
        >
          <Copy size={16} aria-hidden="true" /> {copied ? "Copied" : "Copy codes"}
        </button>
        <button type="button" className="btn" onClick={onDone}>I have saved them</button>
      </div>
    </div>
  );
}

/** Set up an authenticator app. mfaToken is given when the role requires it at sign-in. */
export function SetupStep({ mfaToken, onDone, onCancel }) {
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true; // React may run this twice in development; keep one answer
    api.mfaSetup(mfaToken)
      .then((r) => live && setSetup(r))
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [mfaToken]);

  async function confirm(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setResult(await api.mfaEnable(code, mfaToken));
    } catch (err) {
      setError(err.message);
      setCode("");
    } finally {
      setBusy(false);
    }
  }

  if (result) return <RecoveryCodes codes={result.recovery_codes} onDone={() => onDone(result.session || null)} />;

  const grouped = setup?.secret.match(/.{1,4}/g).join(" ");
  return (
    <form onSubmit={confirm} aria-labelledby="setup-title">
      <h3 id="setup-title"><ShieldCheck size={20} aria-hidden="true" /> Set up two-step sign-in</h3>
      {mfaToken && <p className="muted">Your role needs an authenticator app to keep patients' records safe.</p>}
      <ol className="steps-list">
        <li>Install an authenticator app on your phone (for example Google Authenticator or Microsoft Authenticator).</li>
        <li>
          In the app, add an account and type this key:
          {setup ? <div className="setup-key"><code>{grouped}</code></div> : <div className="muted">Preparing…</div>}
          {setup && <a href={setup.otpauth_uri} className="btn-link">On this phone? Open it in your app</a>}
        </li>
        <li>Type the 6-digit code the app shows.</li>
      </ol>
      <label className="field">
        <span>6-digit code</span>
        <input value={code} onChange={(e) => setCode(cleanCode(e.target.value))} inputMode="numeric"
               autoComplete="one-time-code" placeholder="123456" required />
      </label>
      <ErrorNote message={error} />
      <div className="row mt" style={{ gap: 10 }}>
        <button className="btn" disabled={busy || !setup || code.length !== 6}>{busy ? "Checking…" : "Turn on"}</button>
        {onCancel && <button type="button" className="btn ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

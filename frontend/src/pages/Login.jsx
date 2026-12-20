import { color } from "../styles/tokens.js";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { HeartPulse, Mail, Lock, Eye, EyeOff, Loader2, User, Users, Stethoscope } from "lucide-react";
import UAEPassLogo from "../components/UAEPassLogo.jsx";
import { useAuth, SIGNED_OUT_REASON } from "../context/AuthContext.jsx";
import { ErrorNote } from "../components/ui.jsx";
import { wakeServer } from "../api/client.js";
import { CodeStep, SetupStep } from "../components/auth/TwoStep.jsx";
import Glyph from "../components/Glyph.jsx";


const DEMO = [
  { role: "Patient", who: "Sara, recovering from knee surgery", email: "sara@example.com", icon: User },
  { role: "Family carer", who: "Omar, Sara's son", email: "care@example.com", icon: Users },
  { role: "Doctor", who: "Dr. Layla, care team", email: "doctor@example.com", icon: Stethoscope },
];

export default function Login() {
  const { login, finishSignIn } = useAuth();
  // Second sign-in step after a correct password (code, or app set-up).
  const [step, setStep] = useState(null);
  const navigate = useNavigate();
  const [email, setEmail] = useState("sara@example.com");
  const [password, setPassword] = useState("demo1234");
  const [showPw, setShowPw] = useState(false);
  const [uaeState, setUaeState] = useState("idle"); // idle | connecting | note
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [slow, setSlow] = useState(false);
  // "waking" only if the server has not answered within 1.5 s of opening the page.
  const [server, setServer] = useState("checking"); // checking | waking | ready
  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => live && setServer((s) => (s === "checking" ? "waking" : s)), 1500);
    wakeServer().then(() => { if (live) { clearTimeout(timer); setServer("ready"); } });
    return () => { live = false; clearTimeout(timer); };
  }, []);
  useEffect(() => {
    if (!loading) { setSlow(false); return; }
    const timer = setTimeout(() => setSlow(true), 4500);
    return () => clearTimeout(timer);
  }, [loading]);
  // Why were we signed out? (idle / expired) — shown once.
  const [notice] = useState(() => {
    try {
      const r = sessionStorage.getItem(SIGNED_OUT_REASON);
      sessionStorage.removeItem(SIGNED_OUT_REASON);
      return r === "idle"
        ? "You were signed out after a while without activity, to keep your health information private."
        : r === "expired" ? "Your session ended. Please sign in again." : "";
    } catch { return ""; }
  });

  async function submit(e, creds) {
    e?.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await login(creds?.email ?? email, creds?.password ?? password);
      if (res.step) { setStep(res.step); return; }
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function uaePass() {
    if (uaeState === "connecting") return;
    setUaeState("connecting");
    setTimeout(() => setUaeState("note"), 1600);
  }

  return (
    <div className="auth-wrap">
      <div className="auth-hero">
        <div className="blob-field">
          <div className="blob" style={{ width: 340, height: 340, background: color["accent"], top: -60, left: -80 }} />
          <div className="blob" style={{ width: 300, height: 300, background: color["secondary"], bottom: -60, right: -60, animationDelay: "3s" }} />
          <div className="blob" style={{ width: 220, height: 220, background: color["primary"], top: "40%", left: "50%", animationDelay: "6s" }} />
        </div>
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, ease: "easeOut" }}
          style={{ position: "relative", zIndex: 1 }}
        >
          <div className="auth-brand">
            <div className="logo-box"><HeartPulse size={28} strokeWidth={2.3} aria-hidden="true" /></div>
            <div>
              <div className="name">Sanadi AI</div>
              <div className="tag">Your healthy-ageing companion</div>
            </div>
          </div>
          <h1>One care team.<br />Every role. Always on.</h1>
          <p>
            A coordinated network of AI specialists for clinical guidance, appointments,
            medication, rehabilitation and safety — for patients, families and providers.
          </p>

          <motion.img
            className="auth-art"
            src={`${import.meta.env.BASE_URL}art/login-hero.webp`}
            alt="A grandmother and her granddaughter looking at a health app together at home"
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3, duration: 0.5 }}
          />

          <div className="auth-trust">
            <div><strong>9</strong><span>Care specialists</span></div>
            <div><strong>3</strong><span>connected roles</span></div>
            <div><strong>WCAG</strong><span>accessible by design</span></div>
          </div>

        </motion.div>
      </div>

      <div className="auth-card">
        <motion.div
          className="inner"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
        >
          {step ? (
            step.mfa_required ? (
              <CodeStep mfaToken={step.mfa_token} onCancel={() => setStep(null)}
                        onDone={(res) => { finishSignIn(res); navigate("/"); }} />
            ) : (
              <SetupStep mfaToken={step.mfa_token} onCancel={() => setStep(null)}
                         onDone={(session) => { if (session) { finishSignIn(session); navigate("/"); } else setStep(null); }} />
            )
          ) : (<>
          <h2>Welcome back</h2>
          <p className="muted mb">Sign in to your health companion.</p>
          {notice && <p className="signin-notice" role="status">{notice}</p>}
          {slow && <p className="signin-notice" role="status">Still connecting. The demo server can take a minute to wake up.</p>}
          <form onSubmit={submit}>
            <label className="field">
              <span>Email</span>
              <div className="input-icon-field">
                <span className="lead-ico"><Mail size={16} aria-hidden="true" /></span>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                  required
                />
              </div>
            </label>
            <label className="field">
              <span>Password</span>
              <div className="pw-field input-icon-field">
                <span className="lead-ico"><Lock size={16} aria-hidden="true" /></span>
                <input
                  type={showPw ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                />
                <button type="button" className="pw-toggle" onClick={() => setShowPw((s) => !s)} aria-label={showPw ? "Hide password" : "Show password"}>
                  {showPw ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
                </button>
              </div>
            </label>
            <p className="forgot-link"><Link to="/reset">Forgot your password?</Link></p>
            <ErrorNote message={error} />
            <motion.button
              className="btn block lg gradient mt"
              disabled={loading}
              whileHover={{ scale: loading ? 1 : 1.01 }}
              whileTap={{ scale: loading ? 1 : 0.98 }}
            >
              {loading ? "Signing in…" : "Sign In"}
            </motion.button>
          </form>

          <div className="auth-divider"><span>or continue with</span></div>
          <div className="row" style={{ gap: 10 }}>
            <button
              type="button"
              className="btn-uaepass"
              style={{ flex: 1, minHeight: 48 }}
              onClick={uaePass}
              disabled={uaeState === "connecting"}
            >
              {uaeState === "connecting"
                ? <Loader2 size={17} className="spin" aria-hidden="true" />
                : <UAEPassLogo size={30} />}
              {uaeState === "connecting" ? "Connecting…" : "UAE PASS"}
            </button>
            <button type="button" className="btn secondary block" style={{ flex: 1 }} disabled title="Face ID — coming soon">
              <span><Glyph name="id" /></span> Face ID
            </button>
          </div>
          <AnimatePresence>
            {uaeState === "note" && (
              <motion.div
                className="uaepass-note"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
              >
                <strong>UAE PASS is simulated in this demo</strong> — the production
                app would authenticate with your national digital identity here. Use a
                demo account below for now.
              </motion.div>
            )}
          </AnimatePresence>

          <p className="auth-switch">
            New here? <Link to="/register">Create an account</Link>
          </p>
          <section className="demo-pick" aria-labelledby="demo-h">
            <h3 id="demo-h">Try it in one tap</h3>
            <p className="muted">Demo accounts with sample health data.</p>
            {server === "waking" && !loading && (
              <p className="signin-notice" role="status">
                <Loader2 size={14} className="spin" aria-hidden="true" /> Getting the demo ready. On a first
                visit this can take up to a minute; you can pick an account now.
              </p>
            )}
            <div className="demo-pick-row">
              {DEMO.map((d) => (
                <button
                  key={d.email}
                  type="button"
                  className="demo-pick-btn"
                  disabled={loading}
                  onClick={() => { setEmail(d.email); setPassword("demo1234"); submit(null, { email: d.email, password: "demo1234" }); }}
                >
                  <d.icon size={20} aria-hidden="true" />
                  <span>
                    <strong>{d.role}</strong>
                    <span className="muted">{d.who}</span>
                  </span>
                </button>
              ))}
            </div>
          </section>
          </>)}
        </motion.div>
      </div>
    </div>
  );
}

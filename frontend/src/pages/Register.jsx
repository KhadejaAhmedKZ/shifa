import { color } from "../styles/tokens.js";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import {
  HeartPulse, Mail, Lock, Eye, EyeOff, UserRound, Loader2,
  User, Users, Stethoscope,
} from "lucide-react";
import UAEPassLogo from "../components/UAEPassLogo.jsx";
import { useAuth } from "../context/AuthContext.jsx";
import { ErrorNote } from "../components/ui.jsx";
import { PASSWORD_MIN, PASSWORD_MAX } from "../utils/passwordRules.js";

const ROLES = [
  { id: "patient", label: "Patient", icon: User },
  { id: "caregiver", label: "Primary Carer", icon: Users },
  { id: "provider", label: "Provider", icon: Stethoscope },
];

const ROLE_INFO = {
  patient: "Manage your own health: AI companion, body map, appointments, medications, labs, and VR rehab.",
  caregiver:
    "A trusted family member, guardian, or designated support person who assists the patient with daily " +
    "healthcare activities. With the patient's permission, the Primary Carer can monitor health progress, " +
    "receive medication reminders, document observations, add notes, manage appointments, and receive safety alerts.",
  provider: "A licensed clinician: risk-ranked panel, AI briefings, labs, video visits, and escalation triage.",
};

function PasswordRules({ password }) {
  // Length matters most (NIST): no forced symbols or numbers. A short sentence
  // is easy to remember. The server also refuses passwords seen in data breaches.
  const rules = [
    { ok: password.length >= PASSWORD_MIN, text: `At least ${PASSWORD_MIN} characters` },
    { ok: password.length > 0 && password.length <= PASSWORD_MAX, text: "Tip: a short sentence you will remember" },
  ];
  return (
    <ul id="pw-rules" className="pw-rules" aria-live="polite">
      {rules.map((r) => (
        <li key={r.text} className={r.ok ? "ok" : ""}>
          <span aria-hidden="true">{r.ok ? "✓" : "•"}</span> {r.text}
          <span className="sr-only">{r.ok ? " — done" : " — still needed"}</span>
        </li>
      ))}
    </ul>
  );
}

// Item 22: say plainly what is stored, who can see it and which AI services
// are used, before the account exists. The server refuses sign-up without it.
function ConsentBox({ checked, onChange }) {
  return (
    <div className="consent-box">
      <details open>
        <summary>How Sanadi uses your information</summary>
        <ul>
          <li><b>What we store:</b> your profile, medicines, visits, symptoms, check-in readings, chats with the care
            assistant and messages. Health details are encrypted in our database.</li>
          <li><b>Who can see it:</b> you; doctors assigned to your care (and, in an emergency, a doctor who must give
            a reason that is logged and shown to you); and only the family carers you invite, for the topics you choose.</li>
          <li><b>AI services:</b> Anthropic (Claude) and Google (Gemini) help answer questions. Names, emails, phone
            numbers and ID numbers are replaced with placeholders before anything is sent. Rouast Labs (VitalLens)
            reads camera check-ins.</li>
          <li><b>Your control:</b> you can download all your data or delete your account at any time from Privacy.</li>
        </ul>
      </details>
      <label className="consent-check">
        <input type="checkbox" checked={checked} onChange={onChange} required />
        <span>I have read this and agree to Sanadi storing and using my information as described.</span>
      </label>
    </div>
  );
}

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: "",
    email: "",
    password: "",
    role: "patient",
    invite_code: "",
    conditions: "",
    accessibility_needs: "",
    consent: false,
  });
  const [showPw, setShowPw] = useState(false);
  const [uaeState, setUaeState] = useState("idle"); // idle | connecting | note
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  function uaePass() {
    if (uaeState === "connecting") return;
    setUaeState("connecting");
    setTimeout(() => setUaeState("note"), 1600);
  }

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const isPatient = form.role === "patient";
      await register({
        ...form,
        // Patient-only fields: drop any values typed before switching role.
        conditions: isPatient ? form.conditions || null : null,
        accessibility_needs: isPatient ? form.accessibility_needs || null : null,
        invite_code: form.role === "provider" ? form.invite_code.trim() || null : null,
      });
      navigate("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-wrap">
      <div className="auth-hero">
        <div className="blob-field">
          <div className="blob" style={{ width: 320, height: 320, background: color["secondary"], top: -60, right: -60 }} />
          <div className="blob" style={{ width: 260, height: 260, background: color["primary"], bottom: -40, left: -60, animationDelay: "4s" }} />
        </div>
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6 }}
          style={{ position: "relative", zIndex: 1 }}
        >
          <div className="auth-brand">
            <div className="logo-box"><HeartPulse size={28} strokeWidth={2.3} aria-hidden="true" /></div>
            <div>
              <div className="name">Sanadi AI</div>
              <div className="tag">Your healthy-ageing companion</div>
            </div>
          </div>
          <h1>Join the care circle</h1>
          <p>
            One account connects you to an AI care team built for your role — a health
            companion for patients, a support guide for families, and a clinical copilot
            for providers.
          </p>
          <div className="auth-trust">
            <div><strong>1 min</strong><span>to get started</span></div>
            <div><strong>Free</strong><span>demo access</span></div>
            <div><strong>Private</strong><span>you control sharing</span></div>
          </div>
        </motion.div>
      </div>
      <div className="auth-card">
        <motion.div className="inner" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
          <h2>Create account</h2>
          <p className="muted mb">It only takes a minute.</p>

          <button type="button" className="btn-uaepass" onClick={uaePass} disabled={uaeState === "connecting"} style={{ marginBottom: 6 }}>
            {uaeState === "connecting"
              ? <Loader2 size={17} className="spin" aria-hidden="true" />
              : <UAEPassLogo size={30} />}
            {uaeState === "connecting" ? "Connecting to UAE PASS…" : "Continue with UAE PASS"}
          </button>
          <AnimatePresence>
            {uaeState === "note" && (
              <motion.div
                className="uaepass-note"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
              >
                <strong>UAE PASS is simulated in this demo</strong> — in production
                your profile would come from your national digital identity. For now,
                register below.
              </motion.div>
            )}
          </AnimatePresence>

          <div className="auth-divider"><span>or register manually</span></div>

          <form onSubmit={submit}>
            <label className="field" style={{ marginBottom: 14 }}>
              <span>I am a…</span>
            </label>
            <div className="role-segments" style={{ marginTop: -8, marginBottom: 16 }} role="radiogroup" aria-label="Account type">
              {ROLES.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  role="radio"
                  aria-checked={form.role === r.id}
                  className={"role-segment" + (form.role === r.id ? " active" : "")}
                  onClick={() => setForm({ ...form, role: r.id })}
                >
                  <r.icon size={19} aria-hidden="true" />
                  {r.label}
                </button>
              ))}
            </div>
            <p className="muted" style={{ fontSize: ".8rem", lineHeight: 1.55, margin: "0 0 14px" }}>
              {ROLE_INFO[form.role]}
            </p>

            <label className="field">
              <span>Full name</span>
              <div className="input-icon-field">
                <span className="lead-ico"><UserRound size={16} aria-hidden="true" /></span>
                <input value={form.name} onChange={set("name")} placeholder="Your name" autoComplete="name" required />
              </div>
            </label>
            <label className="field">
              <span>Email</span>
              <div className="input-icon-field">
                <span className="lead-ico"><Mail size={16} aria-hidden="true" /></span>
                <input type="email" value={form.email} onChange={set("email")} placeholder="you@example.com" autoComplete="email" required />
              </div>
            </label>
            <label className="field">
              <span>Password</span>
              <div className="pw-field input-icon-field">
                <span className="lead-ico"><Lock size={16} aria-hidden="true" /></span>
                <input
                  type={showPw ? "text" : "password"}
                  value={form.password}
                  onChange={set("password")}
                  placeholder="15+ characters, e.g. a short sentence"
                  autoComplete="new-password"
                  required
                  minLength={PASSWORD_MIN}
                  maxLength={PASSWORD_MAX}
                  aria-describedby="pw-rules"
                />
                <button type="button" className="pw-toggle" onClick={() => setShowPw((s) => !s)} aria-label={showPw ? "Hide password" : "Show password"}>
                  {showPw ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
                </button>
              </div>
            </label>

            <PasswordRules password={form.password} />

            {form.role === "provider" && (
              <label className="field">
                <span>Clinic invite code</span>
                <input
                  value={form.invite_code}
                  onChange={set("invite_code")}
                  placeholder="From your clinic admin"
                  autoComplete="off"
                  required
                />
                <small className="muted">Doctor accounts need a code from your clinic, so patients can trust who is a doctor.</small>
              </label>
            )}

            <AnimatePresence>
              {form.role === "patient" && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  style={{ overflow: "hidden" }}
                >
                  <label className="field">
                    <span>Health conditions (optional)</span>
                    <input value={form.conditions} onChange={set("conditions")} placeholder="e.g. Diabetes, Hypertension" />
                  </label>
                  <label className="field">
                    <span>Accessibility needs (optional)</span>
                    <input value={form.accessibility_needs} onChange={set("accessibility_needs")} placeholder="e.g. Larger text, simple explanations" />
                  </label>
                </motion.div>
              )}
            </AnimatePresence>
            <ConsentBox
              checked={form.consent}
              onChange={(e) => setForm({ ...form, consent: e.target.checked })}
            />
            <ErrorNote message={error} />
            <motion.button
              className="btn block lg gradient mt"
              disabled={loading || !form.consent}
              whileHover={{ scale: loading ? 1 : 1.01 }}
              whileTap={{ scale: loading ? 1 : 0.98 }}
            >
              {loading ? "Creating…" : "Create Account"}
            </motion.button>
          </form>
          <p className="auth-switch">
            Already have an account? <Link to="/login">Sign in</Link>
          </p>
        </motion.div>
      </div>
    </div>
  );
}

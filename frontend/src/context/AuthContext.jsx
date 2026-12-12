import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, HAS_SESSION, SESSION_EXPIRED, setAccessToken } from "../api/client.js";

// Sign out automatically after this long without any tap or key press.
// Carers and doctors see other people's records, so their limit is shorter.
const IDLE_MINUTES = { patient: 240, caregiver: 30, provider: 20 };
export const SIGNED_OUT_REASON = "sanadi_signed_out_reason";

// Older versions kept the token in localStorage: remove it on first load.
const LEGACY_SESSION_KEY = "shifa_session";
// Tells other tabs to sign out too (value is just a time, nothing personal).
const SIGN_OUT_EVENT = "sanadi_signed_out";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  // Restore the session after a reload: the HttpOnly refresh cookie gets a
  // fresh access token. Nothing secret is read from storage.
  useEffect(() => {
    try { localStorage.removeItem(LEGACY_SESSION_KEY); } catch { /* ignore */ }
    let hasSession = false;
    try { hasSession = localStorage.getItem(HAS_SESSION) === "1"; } catch { /* ignore */ }
    if (!hasSession) { setReady(true); return; }
    api.refresh()
      .then((res) => setUser(res.user))
      .catch(() => { try { localStorage.removeItem(HAS_SESSION); } catch { /* ignore */ } })
      .finally(() => setReady(true));
  }, []);

  function persist(nextUser, nextToken) {
    setAccessToken(nextToken);
    setUser(nextUser);
    try { localStorage.setItem(HAS_SESSION, "1"); } catch { /* ignore */ }
  }

  // Returns { user } when signed in, or { step } when a second step is needed
  // (step.mfa_required: enter a code; step.mfa_setup_required: set up the app).
  async function login(email, password) {
    const res = await api.login({ email, password });
    if (!res.access_token) return { step: res };
    persist(res.user, res.access_token);
    return { user: res.user };
  }

  // Completes sign-in with a token from the second step.
  function finishSignIn(res) {
    persist(res.user, res.access_token);
    return res.user;
  }

  async function register(payload) {
    const created = await api.register(payload);
    // Auto-login after registration (unless the role needs two-step sign-in first).
    const res = await api.login({ email: payload.email, password: payload.password });
    if (!res.access_token) throw new Error("Account created. Please sign in to finish setting up two-step sign-in.");
    persist(res.user, res.access_token);
    return created;
  }

  const clearLocal = useCallback(() => {
    setAccessToken(null);
    setUser(null);
    try { localStorage.removeItem(HAS_SESSION); } catch { /* ignore */ }
  }, []);

  // Ends this device's session on the server (its tokens stop working at once).
  const logout = useCallback((reason) => {
    api.logout().catch(() => { /* already ended, or offline */ });
    clearLocal();
    try {
      localStorage.setItem(SIGN_OUT_EVENT, String(Date.now()));
      if (typeof reason === "string") sessionStorage.setItem(SIGNED_OUT_REASON, reason);
    } catch { /* ignore */ }
  }, [clearLocal]);

  // Signs out every device, including this one.
  const logoutAll = useCallback(async () => {
    await api.logoutAll();
    clearLocal();
    try { localStorage.setItem(SIGN_OUT_EVENT, String(Date.now())); } catch { /* ignore */ }
  }, [clearLocal]);

  // The server said the session ended → sign out with a friendly note.
  useEffect(() => {
    const onExpired = () => logout("expired");
    window.addEventListener(SESSION_EXPIRED, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED, onExpired);
  }, [logout]);

  // Idle sign-out. (Expired access tokens are renewed quietly by the API client.)
  const lastActive = useRef(Date.now());
  useEffect(() => {
    if (!user) return;
    const mark = () => { lastActive.current = Date.now(); };
    const events = ["pointerdown", "keydown", "scroll", "touchstart"];
    events.forEach((e) => window.addEventListener(e, mark, { passive: true }));
    const limit = (IDLE_MINUTES[user.role] || 60) * 60 * 1000;
    const timer = setInterval(() => {
      if (Date.now() - lastActive.current > limit) logout("idle");
    }, 30 * 1000);
    return () => { clearInterval(timer); events.forEach((e) => window.removeEventListener(e, mark)); };
  }, [user, logout]);

  // Signing out in one tab signs out the others too.
  useEffect(() => {
    const onStorage = (e) => { if (e.key === SIGN_OUT_EVENT && e.newValue) clearLocal(); };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [clearLocal]);

  return (
    <AuthContext.Provider value={{ user, ready, login, finishSignIn, register, logout, logoutAll }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);

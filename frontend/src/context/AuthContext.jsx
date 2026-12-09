import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, SESSION_EXPIRED, SESSION_KEY } from "../api/client.js";

// Sign out automatically after this long without any tap or key press.
// Carers and doctors see other people's records, so their limit is shorter.
const IDLE_MINUTES = { patient: 240, caregiver: 30, provider: 20 };
export const SIGNED_OUT_REASON = "sanadi_signed_out_reason";

function tokenExpiry(token) {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return payload.exp ? payload.exp * 1000 : null;
  } catch { return null; }
}

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [ready, setReady] = useState(false);

  // Restore session from localStorage on load.
  useEffect(() => {
    try {
      const raw = localStorage.getItem(SESSION_KEY);
      if (raw) {
        const saved = JSON.parse(raw);
        const exp = saved.token && tokenExpiry(saved.token);
        if (saved.token && (!exp || exp > Date.now())) {
          setUser(saved.user);
          setToken(saved.token);
        } else {
          localStorage.removeItem(SESSION_KEY);
        }
      }
    } catch {
      /* ignore corrupt storage */
    }
    setReady(true);
  }, []);

  function persist(nextUser, nextToken) {
    setUser(nextUser);
    setToken(nextToken);
    localStorage.setItem(
      SESSION_KEY,
      JSON.stringify({ user: nextUser, token: nextToken })
    );
  }

  async function login(email, password) {
    const res = await api.login({ email, password });
    persist(res.user, res.access_token);
    return res.user;
  }

  async function register(payload) {
    const created = await api.register(payload);
    // Auto-login after registration.
    const res = await api.login({ email: payload.email, password: payload.password });
    persist(res.user, res.access_token);
    return created;
  }

  const logout = useCallback((reason) => {
    setUser(null);
    setToken(null);
    localStorage.removeItem(SESSION_KEY);
    try {
      if (typeof reason === "string") sessionStorage.setItem(SIGNED_OUT_REASON, reason);
    } catch { /* ignore */ }
  }, []);

  // The server said the session ended → sign out with a friendly note.
  useEffect(() => {
    const onExpired = () => logout("expired");
    window.addEventListener(SESSION_EXPIRED, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED, onExpired);
  }, [logout]);

  // Idle sign-out and token expiry.
  const lastActive = useRef(Date.now());
  useEffect(() => {
    if (!user || !token) return;
    const mark = () => { lastActive.current = Date.now(); };
    const events = ["pointerdown", "keydown", "scroll", "touchstart"];
    events.forEach((e) => window.addEventListener(e, mark, { passive: true }));
    const limit = (IDLE_MINUTES[user.role] || 60) * 60 * 1000;
    const exp = tokenExpiry(token);
    const timer = setInterval(() => {
      if (exp && Date.now() >= exp) logout("expired");
      else if (Date.now() - lastActive.current > limit) logout("idle");
    }, 30 * 1000);
    return () => { clearInterval(timer); events.forEach((e) => window.removeEventListener(e, mark)); };
  }, [user, token, logout]);

  // Signing out in one tab signs out the others too.
  useEffect(() => {
    const onStorage = (e) => { if (e.key === SESSION_KEY && !e.newValue) { setUser(null); setToken(null); } };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  return (
    <AuthContext.Provider value={{ user, token, ready, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);

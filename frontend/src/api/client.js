// Central API client for the Sanadi AI backend.
// Uses the Vite dev proxy (/api -> :8000) by default.

import { cleanTitles } from "../utils/emoji.js";

const BASE = import.meta.env.VITE_API_URL || "/api";
export const API_BASE = BASE;

// Free hosting puts the backend to sleep when idle, and waking it takes ~40 s.
// Start waking it the moment the site opens, so it is ready by the time someone
// taps a demo account. Resolves true once the server answers (never rejects).
let wakePromise = null;
export function wakeServer() {
  if (!wakePromise) {
    wakePromise = fetch(`${BASE}/`, { method: "GET", credentials: "omit", cache: "no-store" })
      .then((r) => r.ok)
      .catch(() => false);
  }
  return wakePromise;
}

// Current UI language — the backend uses it to answer AI questions in that language.
const uiLang = () => (typeof document !== "undefined" && document.documentElement.lang) || "en";

const NETWORK_ERROR_MSG =
  "Can't reach the server — it may be waking up (free hosting sleeps when idle). " +
  "Please wait ~30 seconds and try again.";

// Parse a response body defensively: hosts/proxies can return HTML error pages
// (e.g. a 502 while the backend wakes), which would crash JSON.parse with
// "Unexpected token '<'".
async function parseBody(res) {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function errorFrom(res, data) {
  // Form errors arrive as a list: show their plain-language messages.
  if (Array.isArray(data?.detail)) {
    const msgs = data.detail.map((d) => String(d.msg || "").replace(/^Value error, /, "")).filter(Boolean);
    if (msgs.length) return new Error(msgs.join(" "));
  }
  const message =
    data?.detail ||
    (res.status >= 500
      ? "The server hit a problem — please try again in a moment."
      : res.statusText || "Request failed");
  return new Error(typeof message === "string" ? message : JSON.stringify(message));
}

export const SESSION_EXPIRED = "sanadi:session-expired";
// Not secret: only says "this browser has a session", so a reload knows to try
// the HttpOnly refresh cookie. Tokens are never written to storage.
export const HAS_SESSION = "sanadi_has_session";
const CSRF = { "X-Sanadi-CSRF": "1" };
const AUTH_PATHS = /^\/(patients\/login|auth\/(refresh|logout|mfa\/verify|password-reset))/;

// The 15-minute access token lives only in this page's memory.
let accessToken = null;
export const setAccessToken = (t) => { accessToken = t || null; };
export const hasAccessToken = () => !!accessToken;

// One refresh at a time, shared by every call that hit an expired token.
let refreshing = null;
export function refreshSession() {
  if (!refreshing) {
    refreshing = fetch(`${BASE}/auth/refresh`, { method: "POST", headers: CSRF, credentials: "same-origin" })
      .then(async (res) => {
        const data = await parseBody(res);
        if (!res.ok || !data?.access_token) throw errorFrom(res, data);
        setAccessToken(data.access_token);
        return data;
      })
      .finally(() => { refreshing = null; });
  }
  return refreshing;
}

async function send(path, { method = "GET", body, headers: extra = {}, retried = false } = {}) {
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  const headers = { "X-Lang": uiLang(), ...extra };
  if (!isForm && body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method, headers, credentials: "same-origin",
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error(NETWORK_ERROR_MSG);
  }
  // Access token ran out: get a new one with the refresh cookie, then retry once.
  if (res.status === 401 && !retried && !AUTH_PATHS.test(path)) {
    try {
      await refreshSession();
      return send(path, { method, body, headers: extra, retried: true });
    } catch {
      setAccessToken(null);
      window.dispatchEvent(new Event(SESSION_EXPIRED));
    }
  }
  return res;
}

async function request(path, options = {}) {
  const res = await send(path, options);
  const data = await parseBody(res);
  if (!res.ok) {
    const err = errorFrom(res, data);
    err.status = res.status;
    throw err;
  }
  return cleanTitles(data);
}

// Streams a care-agent run: onEvent gets each live step ({type: "thinking"|"tool", ...}).
// Resolves with the final answer. An older backend without streaming (404) falls back
// to the one-shot endpoint, so callers can always use this.
async function agentStream(path, fallbackPath, body, onEvent) {
  const res = await send(path, { method: "POST", body });
  if (res.status === 404) return request(fallbackPath, { method: "POST", body });
  if (!res.ok || !res.body) {
    const data = await parseBody(res);
    const err = errorFrom(res, data);
    err.status = res.status;
    throw err;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (value) buf += decoder.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (!line) continue;
      let ev;
      try { ev = JSON.parse(line); } catch { continue; }
      if (ev.type === "result") return ev.result;
      if (ev.type === "error") {
        const err = new Error(typeof ev.detail === "string" ? ev.detail : "The care agent hit a problem.");
        err.status = ev.status;
        throw err;
      }
      try { onEvent?.(ev); } catch { /* a UI hiccup must not stop the answer */ }
    }
    if (done) break;
  }
  const err = new Error("The answer was cut off. Please try again.");
  err.status = 502;
  throw err;
}

export const api = {
  // Auth
  register: (payload) => request("/patients/register", { method: "POST", body: payload }),
  myData: () => request("/auth/my-data"),
  deleteAccount: (password) => request("/auth/delete-account", { method: "POST", body: { password, confirm: "DELETE" } }),
  login: (payload) => request("/patients/login", { method: "POST", body: payload }),
  // Sign-in security: password reset/change and authenticator-app (two-step) sign-in.
  resetRequest: (email) => request("/auth/password-reset/request", { method: "POST", body: { email } }),
  resetConfirm: (token, new_password) =>
    request("/auth/password-reset/confirm", { method: "POST", body: { token, new_password } }),
  changePassword: (current_password, new_password) =>
    request("/auth/password/change", { method: "POST", body: { current_password, new_password } }),
  mfaVerify: (body) => request("/auth/mfa/verify", { method: "POST", body }),
  refresh: () => refreshSession(),
  logout: () => request("/auth/logout", { method: "POST", headers: CSRF }),
  logoutAll: () => request("/auth/logout-all", { method: "POST" }),
  sessions: () => request("/auth/sessions"),
  mfaStatus: () => request("/auth/mfa/status"),
  mfaSetup: (mfa_token) => request("/auth/mfa/setup", { method: "POST", body: mfa_token ? { mfa_token } : {} }),
  mfaEnable: (code, mfa_token) =>
    request("/auth/mfa/enable", { method: "POST", body: mfa_token ? { code, mfa_token } : { code } }),
  mfaDisable: (password, code) => request("/auth/mfa/disable", { method: "POST", body: { password, code } }),
  mfaNewCodes: (code) => request("/auth/mfa/recovery-codes", { method: "POST", body: { code } }),

  // Chat
  chat: (patient_id, message) =>
    request("/chat", { method: "POST", body: { patient_id, message } }),
  assistantChat: (payload) => request("/chat/assistant", { method: "POST", body: payload }),

  // AI Care Coordinator (agentic — plans & executes multi-step care from one message)
  // Care agent (Claude with tools + cited guidance + approve-before-acting)
  agentRun: (patient_id, message) => request("/agent/run", { method: "POST", body: { patient_id, message } }),
  agentRunLive: (patient_id, message, onEvent) =>
    agentStream("/agent/run/stream", "/agent/run", { patient_id, message }, onEvent),
  agentReviewLive: (patient_id, onEvent) =>
    agentStream("/agent/review/stream", "/agent/review", { patient_id }, onEvent),
  agentReview: (patient_id) => request("/agent/review", { method: "POST", body: { patient_id } }),
  agentMemory: (patient_id) => request(`/agent/memory/${patient_id}`),
  agentForget: (id) => request(`/agent/memory/${id}`, { method: "DELETE" }),
  agentProactive: (patient_id) => request(`/agent/proactive/${patient_id}`),
  agentActions: (patient_id, status = "pending") => request(`/agent/actions/${patient_id}?status=${status}`),
  agentConfirm: (id, text) => request(`/agent/actions/${id}/confirm`, { method: "POST", body: text ? { text } : undefined }),
  agentDecline: (id) => request(`/agent/actions/${id}/decline`, { method: "POST" }),
  visitPlan: (patient_id, focus, onEvent) =>
    agentStream("/coordinator/visit/stream", "/coordinator/visit", { patient_id, focus }, onEvent),
  acknowledgeBrief: (id) => request(`/providers/appointments/${id}/acknowledge`, { method: "POST" }),

  // Care marketplace — outside-hospital treatment booking + medication delivery
  careProviders: (service_type) =>
    request(`/care-market/providers${service_type ? `?service_type=${encodeURIComponent(service_type)}` : ""}`),
  bookings: (pid) => request(`/care-market/patients/${pid}/bookings`),
  createBooking: (payload) => request("/care-market/bookings", { method: "POST", body: payload }),
  rescheduleBooking: (id, scheduled_for) =>
    request(`/care-market/bookings/${id}/reschedule`, { method: "POST", body: { scheduled_for } }),
  cancelBooking: (id) => request(`/care-market/bookings/${id}/cancel`, { method: "POST" }),
  deliveries: (pid) => request(`/care-market/patients/${pid}/deliveries`),
  createDelivery: (payload) => request("/care-market/deliveries", { method: "POST", body: payload }),
  advanceDelivery: (id) => request(`/care-market/deliveries/${id}/advance`, { method: "POST" }),
  cancelDelivery: (id) => request(`/care-market/deliveries/${id}/cancel`, { method: "POST" }),

  chatWithImage: async (patient_id, file, message) => {
    const form = new FormData();
    form.append("patient_id", patient_id);
    form.append("message", message || "");
    form.append("image", file);
    return request("/chat/image", { method: "POST", body: form });
  },

  // Patient
  profile: (id) => request(`/patients/${id}`),
  dashboard: (id) => request(`/patients/${id}/dashboard`),
  logSymptom: (payload) => request("/patients/symptoms", { method: "POST", body: payload }),

  // Medications
  medications: (id) => request(`/patients/${id}/medications`),
  addMedication: (payload) => request("/medications", { method: "POST", body: payload }),
  logDose: (medication_id, taken = true) =>
    request("/medications/log", { method: "POST", body: { medication_id, taken } }),

  // Appointments
  appointments: (id, upcoming = false) =>
    request(`/patients/${id}/appointments?upcoming=${upcoming}`),
  bookAppointment: (payload) => request("/appointments", { method: "POST", body: payload }),
  cancelAppointment: (id) => request(`/appointments/${id}`, { method: "DELETE" }),

  // Analytics
  patientAnalytics: (id) => request(`/analytics/patients/${id}`),
  population: () => request("/analytics/population"),

  // Providers
  allPatients: () => request("/providers/patients"),
  breakGlass: (patient_email, reason) => request("/providers/break-glass", { method: "POST", body: { patient_email, reason } }),
  myBreakGlass: () => request("/providers/break-glass"),
  endBreakGlass: (id) => request(`/providers/break-glass/${id}/end`, { method: "POST" }),
  careTeam: (pid) => request(`/patients/${pid}/care-team`),
  scanPass: () => request("/checkin/scan-pass", { method: "POST" }),
  aiSummary: (id) => request(`/providers/patients/${id}/summary`),
  appointmentQueue: (days = 7) => request(`/providers/appointments/queue?days=${days}`),
  caseInsights: (id) => request(`/providers/patients/${id}/case-insights`),
  providerEscalations: () => request("/providers/escalations"),
  setEscalationStatus: (id, status, provider_id) =>
    request(`/providers/escalations/${id}/status`, { method: "POST", body: { status, provider_id } }),

  // Caregivers
  linkCaregiver: (payload) => request("/caregivers/link", { method: "POST", body: payload }),
  // Privacy controls (patient) and joining by code (carer)
  carerInvite: (pid, scopes) => request(`/patients/${pid}/carer-invites`, { method: "POST", body: { scopes } }),
  carers: (pid) => request(`/patients/${pid}/carers`),
  removeCarer: (pid, carerId) => request(`/patients/${pid}/carers/${carerId}`, { method: "DELETE" }),
  accessLog: (pid) => request(`/patients/${pid}/access-log`),
  carerPatients: (cid) => request(`/caregivers/${cid}/patients`),
  carerJoin: (code) => request("/caregivers/join", { method: "POST", body: { code } }),
  caregiverOverview: (cid, pid) =>
    request(`/caregivers/${cid}/patients/${pid}/overview`),
  caregiverNotifications: (cid) => request(`/caregivers/${cid}/notifications`),
  raiseEscalation: (payload) => request("/caregivers/escalations", { method: "POST", body: payload }),
  caregiverEducation: (cid, pid) => request(`/caregivers/${cid}/patients/${pid}/education`),

  // Rehab / VR
  exercises: () => request("/rehab/exercises"),
  logRehabSession: (payload) => request("/rehab/sessions", { method: "POST", body: payload }),
  rehabProgress: (id) => request(`/rehab/patients/${id}/progress`),

  // Body map
  bodyAssessments: (pid) => request(`/body/patients/${pid}/assessments`),
  saveBodyAssessment: (payload) => request("/body/assessments", { method: "POST", body: payload }),
  analyzeBodyAssessment: (id) => request(`/body/assessments/${id}/analyze`, { method: "POST" }),

  // AI Vision Emergency Monitoring
  monitoringEvent: (payload) => request("/monitoring/events", { method: "POST", body: payload }),
  monitoringRespond: (id, status) => request(`/monitoring/events/${id}/respond`, { method: "POST", body: { status } }),
  monitoringEvents: (pid) => request(`/monitoring/patients/${pid}/events`),

  // Meals / nutrition
  meals: (pid) => request(`/meals/patients/${pid}`),
  logMeal: (payload) => request("/meals", { method: "POST", body: payload }),
  logMealImage: async (patient_id, file, note) => {
    const form = new FormData();
    form.append("patient_id", patient_id);
    form.append("note", note || "");
    form.append("image", file);
    return request("/meals/image", { method: "POST", body: form });
  },

  // Lab results
  labs: (pid) => request(`/labs/patients/${pid}`),
  addLab: (payload) => request("/labs", { method: "POST", body: payload }),
  explainLabs: (pid) => request(`/labs/patients/${pid}/explain`),

  // Daily Check-in (camera vitals + posture/movement)
  checkinConfig: () => request("/checkin/config"),
  saveCheckin: (payload) => request("/checkin", { method: "POST", body: payload }),
  checkinHistory: (pid) => request(`/checkin/patients/${pid}`),
  explainCheckin: (id, lang) => request(`/checkin/${id}/explain`, { method: "POST", body: { lang } }),
  checkinDrift: () => request("/checkin/drift"),

  // Exercise (camera pose coach + AI Coach)
  exerciseSessions: (pid) => request(`/exercise/patients/${pid}/sessions`),
  saveExerciseSession: (payload) => request("/exercise/sessions", { method: "POST", body: payload }),
  exerciseCoach: (payload) => request("/exercise/coach", { method: "POST", body: payload }),

  // Care modules
  careModules: () => request("/care/modules"),

  // Meta
  health: () => request("/health"),
};

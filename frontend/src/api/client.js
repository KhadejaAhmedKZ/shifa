// Central API client for the Sanadi AI backend.
// Uses the Vite dev proxy (/api -> :8000) by default.

const BASE = import.meta.env.VITE_API_URL || "/api";
export const API_BASE = BASE;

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

export const SESSION_KEY = "shifa_session";
export const SESSION_EXPIRED = "sanadi:session-expired";

// The signed-in token, read fresh for every call (so every page sends it).
function storedToken() {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY) || "null")?.token || null; } catch { return null; }
}

async function request(path, { method = "GET", body, token } = {}) {
  const headers = { "Content-Type": "application/json", "X-Lang": uiLang() };
  const auth = token || storedToken();
  if (auth) headers.Authorization = `Bearer ${auth}`;

  let res;
  try {
    res = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error(NETWORK_ERROR_MSG);
  }

  const data = await parseBody(res);
  // Session ended (expired or signed out elsewhere): tell the app once.
  if (res.status === 401 && auth && !path.startsWith("/patients/login")) {
    window.dispatchEvent(new Event(SESSION_EXPIRED));
  }
  if (!res.ok) {
    const err = errorFrom(res, data);
    err.status = res.status;
    throw err;
  }
  return data;
}

// Streams a care-agent run: onEvent gets each live step ({type: "thinking"|"tool", ...}).
// Resolves with the final answer. An older backend without streaming (404) falls back
// to the one-shot endpoint, so callers can always use this.
async function agentStream(path, fallbackPath, body, onEvent) {
  const headers = { "Content-Type": "application/json", "X-Lang": uiLang() };
  const auth = storedToken();
  if (auth) headers.Authorization = `Bearer ${auth}`;
  let res;
  try {
    res = await fetch(`${BASE}${path}`, { method: "POST", headers, body: JSON.stringify(body) });
  } catch {
    throw new Error(NETWORK_ERROR_MSG);
  }
  if (res.status === 404) return request(fallbackPath, { method: "POST", body });
  if (!res.ok || !res.body) {
    const data = await parseBody(res);
    if (res.status === 401 && auth) window.dispatchEvent(new Event(SESSION_EXPIRED));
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
  login: (payload) => request("/patients/login", { method: "POST", body: payload }),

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
    let res;
    try {
      res = await fetch(`${BASE}/chat/image`, { method: "POST", body: form, headers: { "X-Lang": uiLang() } });
    } catch {
      throw new Error(NETWORK_ERROR_MSG);
    }
    const data = await parseBody(res);
    if (!res.ok) throw errorFrom(res, data);
    return data;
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
    let res;
    try { res = await fetch(`${BASE}/meals/image`, { method: "POST", body: form, headers: { "X-Lang": uiLang() } }); }
    catch { throw new Error(NETWORK_ERROR_MSG); }
    const data = await parseBody(res);
    if (!res.ok) throw errorFrom(res, data);
    return data;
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

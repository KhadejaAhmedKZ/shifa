# Sanadi AI — System Design

How Sanadi AI is built today, why, and what would change as it grows.
Use-case and sequence diagrams live in [DESIGN.md](DESIGN.md); this document
covers components, data, security, scale and trade-offs.

---

## 1. Requirements

### Functional
| Who | Needs to |
|---|---|
| **Patient** (older adult) | Chat with an AI care team, do a 30-second camera check-in (heart rate, breathing, HRV, posture), follow camera-coached exercises, manage medicines, visits, deliveries and home care, learn about their conditions, control who sees their data |
| **Family carer** | See only what the patient shared, get alerts, raise an urgent review, learn how to help |
| **Doctor** | See a risk-ranked patient list, AI pre-visit summaries, trends, labs, body map, notes; act on escalations |

### Non-functional
| Quality | Target | Why |
|---|---|---|
| Privacy | Camera video never leaves the device; each record visible only to the patient, linked carers and doctors | Health data, older users, family members |
| Accessibility | WCAG AA, large text, Arabic/Urdu RTL, hands-free face control, voice | Older adults, UAE audience |
| Availability of AI | The app still answers if one AI provider is down or rate-limited | Free-tier quotas during the hackathon |
| Cost | Runs on free tiers (GitHub Pages, Render free, Gemini free, Claude paid per call) | Hackathon budget |
| Phone-first | Every page fits an iPhone; installable PWA | Most users will open a link on a phone |

### Constraints
Small team, hackathon timeline, Python + React skills, no paid database or
cloud infrastructure.

---

## 2. High-level design

```
 ┌──────────────────────── Browser / installed PWA ────────────────────────┐
 │ React (Vite, HashRouter)                                                │
 │  ├─ Pages per role: patient · carer · doctor                            │
 │  ├─ On-device AI: MediaPipe pose (exercise, movement, falls, face ctrl) │
 │  │                camera PPG → heart rate, breathing, HRV               │
 │  ├─ api/client.js — adds Bearer token, handles 401                      │
 │  └─ Service worker — caches the app shell only, never health data       │
 └───────────────▲───────────────────────────────────────┬─────────────────┘
                 │ static files (GitHub Pages)           │ HTTPS JSON + JWT
                 │                                       ▼
 ┌───────────────┴──────────────── FastAPI (Render) ───────────────────────┐
 │ Middleware: CORS (app origins only) · security headers · language       │
 │ authorize() — app-wide dependency: who are you, may you see this?       │
 │                                                                          │
 │ 15 routers ─► services (risk, rehab, meds, check-ins, escalations …)    │
 │            └► agents: Orchestrator → Safety · Clinical · Rehab ·        │
 │                       Caregiver · Engagement · Operations · Vision …    │
 │                              │                                           │
 │                     HybridAI router (ai)                                 │
 │                 Claude ◄── fallback ──► Gemini ──► offline replies       │
 │                                                                          │
 │ SQLAlchemy ──► SQLite (shifa.db)          /checkin/vitallens proxy ──►  │
 └──────────────────────────────────────────────────────── VitalLens API ──┘
```

### Main request paths
1. **Chat message** — `POST /chat` → Orchestrator: build context → **safety
   pre-screen** (an emergency short-circuits everything) → route to the fewest
   specialist agents → run them concurrently → synthesise one reply → save to
   memory. In `SINGLE_CALL_MODE` (default) an offline keyword safety net runs
   first, then one model call does safety, routing and the reply together, to
   fit free-tier rate limits.
2. **Daily check-in** — camera frames are processed in the browser (or sent
   through our VitalLens proxy, which adds the key server-side). Only the
   resulting numbers are saved via `POST /checkin`. The server compares them
   with the patient's own baseline and flags drift to carers and doctors.
3. **Exercise / fall watch** — MediaPipe pose runs entirely on-device; only the
   session summary (reps, form score) is stored.
4. **Carer access** — patient creates a one-time code → carer calls
   `POST /caregivers/join` → a `CareLink` with the chosen scopes is created.

---

## 3. Deep dive

### 3.1 Data model (20 tables)
```
User (role: patient | caregiver | provider)
 ├─< CareLink >── User(caregiver)     scopes: medications,appointments,symptoms,safety
 ├─< CareInvite                       one-time code, 48h expiry, used_by
 ├─< AccessLog                        who viewed which record, when
 ├─< Medication ─< MedicationLog      adherence
 ├─< Appointment, ExternalBooking, MedicationDelivery
 ├─< CheckIn                          HR, breathing, HRV, confidence ≤ 0.98, posture
 ├─< ExerciseSession, RehabSession
 ├─< SymptomLog, BodyAssessment, LabResult, Meal
 ├─< Message                          AI conversation memory
 └─< Escalation, EmergencyEvent, Notification
```
Every clinical row carries `patient_id`. That single rule is what makes the
central access check possible (§3.3).

### 3.2 API
REST + JSON, grouped by router prefix: `/patients /caregivers /providers /chat
/coordinator /checkin /exercise /rehab /body /labs /meals /monitoring
/analytics /care /care-market`. Patient-scoped resources live under
`/{resource}/{patient_id}/…`; records addressed by their own id
(`/appointments/{appointment_id}`) are resolved to their owner before access
is decided.

### 3.3 Security model
| Layer | What it does |
|---|---|
| Sign-in | bcrypt passwords (8+ chars, letters + digits, common ones refused); JWT (HS256, 12 h) signed with a generated 48-byte secret; 5 wrong passwords → 10-minute pause; same error whether or not the email exists |
| Roles | Doctor sign-up needs `PROVIDER_INVITE_CODE`; anyone else becomes a patient or carer |
| Authorisation | `utils/access.authorize` runs before **every** route: decodes the token, finds every patient id in the path, query, body or owned record, and allows only self (patient), a linked carer, or a doctor. Doctor-only areas refuse other roles. Carers can't act as another carer. |
| Consent | Carers join only with the patient's one-time code and see only the chosen scopes; the patient can remove them at any time |
| Transparency | Carer and doctor reads are written to `AccessLog` (deduplicated per 10 min) and shown on the patient's Privacy page |
| Transport / browser | CORS limited to the app's origins; `nosniff`, `DENY` framing, `no-referrer`, `no-store`, HSTS, camera limited to self |
| Client | Token sent on every call; 401 signs out cleanly; idle sign-out 20 min (doctor) / 30 min (carer) / 4 h (patient); sign-out syncs across tabs |
| Secrets | AI and VitalLens keys live only on the server (Render env, `sync: false`) |

Covered by `backend/tests/test_access.py` (12 tests).

### 3.4 AI layer
- **One router, two providers.** Claude handles text and reasoning; Gemini
  handles images. Each is the other's automatic fallback on missing key, rate
  limit, timeout or refusal; with no key, built-in offline replies keep the
  demo working.
- **Safety first.** Every message first passes an offline keyword screen for
  critical phrases (no AI call needed), then the model's safety check. In the
  full pipeline a dedicated Safety agent runs before routing; in single-call
  mode safety is part of the same call. Emergencies bypass the normal flow.
- **Honest numbers.** Camera estimates never claim more than 98% confidence and
  are labelled "wellness estimate, not a medical diagnosis".

### 3.5 Real-time updates
Carer and doctor dashboards poll every 20 s. Simple, works through any proxy,
and fine at this scale.

### 3.6 Errors and retries
AI calls: provider fallback, then offline text. API errors return plain-language
`detail` messages that the client shows as-is. Session expiry triggers one
`session-expired` event, not a cascade of errors.

### Care agent (tools, cited guidance, approval)

`POST /agent/run` (patients only) runs `backend/agents/care_agent.py`: Claude in a tool-use loop (at most 8 rounds) on the Messages API.

- **Read tools** see only the signed-in patient (the server binds the patient id, never the model): medicines and missed doses, visits, check-in trend against the personal baseline, symptoms, labs, rehab progress, risk score.
- **Reference library (RAG):** `search_medical_guidance` ranks `backend/data/medical_guidance.json` (54 short summaries of WHO, NHS, American Heart Association and charity pages, each linked to its source) with BM25 in `backend/ai/knowledge.py`. Hits go back to Claude as `search_result` blocks with citations on, so health statements in the reply carry `[n]` markers that link to the source and quoted passage. If nothing matches, the agent says it has no vetted source.
- **Approve before acting:** `propose_*` tools (book a visit, message the carer, ask the doctor for a review, log a symptom) only save a pending `AgentAction`. The patient confirms or declines it (`/agent/actions/{id}/confirm|decline`); carers and doctors cannot.
- **Emergencies** skip approval: the offline keyword screen and the `emergency_alert` tool alert carers at once, and the reply points to 998.
- **Videos:** library entries carry 57 explainer videos from official channels (NHS England and NHS trusts, WHO, British Heart Foundation, Diabetes UK, Alzheimer's Society, Royal Osteoporosis Society, RNIB, Thrombosis UK, Age UK, Mayo Clinic and others; the allowed list is in `backend/tests/test_agent.py`). Each was checked through YouTube's public video-info lookup to confirm the channel. Only videos for sources the answer actually cites are shown, and the player loads from youtube-nocookie.com only when tapped.
- **Medicine safety check:** `check_medicine_safety` looks up every active medicine in the library (interactions, foods to avoid, warning signs) and says when a medicine has no vetted page.
- **Memory:** `remember_about_patient` saves lasting facts (who they live with, preferences) into `agent_memories`. They are fed into later conversations, and the patient sees them and can delete them ("What Sanadi remembers").
- **Proactive weekly review:** `POST /agent/review` scans the record with rules (missed doses, rising pain, check-in drift, labs out of range, high risk with no visit booked), and the agent explains the findings with sources and proposes at most 2 steps. Without Claude, the rule findings and matching library pages are still shown, clearly labelled.
- **Evals:** `backend/evals/agent_evals.py` runs 8 scenarios against real Claude (citations, record use, emergencies, approval, no-source honesty, memory, videos). It costs API credit, so it only runs with `--yes`.
- **Simple answers:** the prompt asks for words a 10-year-old understands, short sentences and a fixed layout (`## In short`, `## What you can do`, `## Get help straight away if`, `## Good to know`). `frontend/src/components/agent/AnswerCard.jsx` turns that into cards, with a tick list, a red "get help" box with a Call 998 button, numbered source bubbles, and read aloud (English, Arabic, Urdu).
- **Gemini takeover:** if Claude fails with a credit, billing or key error (401/402/403, or a message about credit balance), `HybridAI.note_claude_error` pauses Claude for 30 minutes and the same agent runs on Gemini (`CareAgent._run_gemini`): the same tools, prompt and approval rules, with search results labelled `[S1]`… and turned back into the same `[n]` citations. It retries on Gemini's free-tier rate limit (429). Test it live with `agent_evals --yes --gemini` (8/8 passing on 10 Dec 2026).
- **Health Library page:** `/library` lists every topic and video, with search and topic filters. It reads a copy of the library (`frontend/src/data/healthLibrary.json`; a test checks it matches the backend file), so it works even while the API is asleep. "Ask Sanadi about this" opens the coordinator with the question filled in.
- **Fallback:** with no Claude or Gemini key (503) or an older backend (404), the page uses the rule-based `/coordinator/run`.

The library summaries should be reviewed by a clinician before real-world use.

---

## 4. Scale and reliability

### Load estimate (pilot: 1 clinic)
- 500 patients, 500 carers, 20 doctors.
- Patient: ~1 check-in + ~10 chat messages + ~30 page loads/day.
- Polling: ~100 carers/doctors online at peak × 3 req/min = 5 req/s.
- Total: **under 10 requests/s at peak**, ~6,000 AI calls/day.
- Storage: ~2 KB per check-in → ~0.4 GB/year including messages.

A single small server handles this easily. **The bottleneck is AI cost and
rate limits, not the API.**

### Where it fails today
| Risk | Effect | Mitigation today |
|---|---|---|
| Render free tier sleeps after idle | ~30–50 s first request | Health check; warm it up before a demo |
| SQLite on Render's temporary disk | **Data resets on redeploy/restart** (demo data is re-seeded) | Acceptable for a demo only |
| Login lockout kept in memory | Resets on restart; not shared across instances | Fine with one instance |
| AI provider outage / quota | Degraded answers | Cross-provider fallback + offline replies |

---

## 5. Trade-offs

| Decision | Chosen | Instead of | Why | Cost |
|---|---|---|---|---|
| Database | SQLite | Postgres | Zero setup, file-based, fast for demo | No persistence on Render, one writer |
| Hosting | GitHub Pages + Render free | One paid host | Free, auto-deploy on push | Cold starts; two origins → CORS |
| Routing | HashRouter | BrowserRouter | Works on GitHub Pages without rewrites | `#` in URLs |
| Vision | On-device MediaPipe / PPG | Upload video to server | Privacy, no bandwidth, no GPU bill | Depends on the phone's power |
| AI | Claude + Gemini router | One provider | Resilience to quotas; best tool per task | Two keys, two behaviours to test |
| Agents | Single-call mode by default | Full multi-agent fan-out | Free-tier rate limits | Less specialised depth per reply |
| Access control | One central dependency | Checks inside every route | Can't forget a route; one place to test | Must keep the id-to-owner map current |
| Live updates | 20 s polling | WebSockets | Simple, robust on free hosting | Up to 20 s delay on alerts |
| Tokens | JWT in localStorage | httpOnly cookie | Works across the two origins simply | Readable by injected script; the only outside code is MediaPipe from jsDelivr (pinned version). Self-hosting it + CSP is a next step |

---

## 6. What to revisit as it grows

**Before a real pilot**
1. **Postgres** (managed) + Alembic migrations — real persistence and backups.
2. **Move the login lockout to Redis** (or the DB) so it survives restarts and
   works with several instances.
3. **Self-host the MediaPipe files, add a Content-Security-Policy**, then move the token to an httpOnly,
   SameSite cookie behind one domain.
4. **Paid always-on instance** — no cold starts during clinic hours.
5. **Audit log retention and export** for the patient and the clinic.

**At hospital scale**
6. **WebSockets or Server-Sent Events** for alerts instead of polling.
7. **Queue for AI work** (e.g. Redis + worker) so slow model calls never hold
   API threads; cache doctor summaries until new data arrives.
8. **Multi-tenant clinics** — `clinic_id` on every row; doctors see only their
   clinic's patients (today any doctor can see any patient).
9. **Standards**: FHIR export for labs/meds/appointments; UAE PASS sign-in for
   real; data residency in the UAE (DoH Abu Dhabi / ADHICS requirements).
10. **Observability**: structured logs, error tracking, uptime alerts, AI
    cost per patient per day.

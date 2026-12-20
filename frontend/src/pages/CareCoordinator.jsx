import { appLocale } from "../i18n/translator.js";
import { useEffect, useState } from "react";
import { Activity, CalendarCheck, ChevronRight, CheckCircle2, ClipboardList, HeartHandshake, MessagesSquare, Network, Pill, RefreshCw, Send, ShieldCheck, Stethoscope, Users, Accessibility, ChartNoAxesCombined, Dumbbell, CircleAlert } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";
import { api } from "../api/client.js";
import { ErrorNote } from "../components/ui.jsx";
import AnswerCard from "../components/agent/AnswerCard.jsx";
import Videos from "../components/agent/Videos.jsx";
import LiveSteps, { reduceLive } from "../components/agent/LiveSteps.jsx";
import { openAssistant } from "../components/assistant/AssistantWidget.jsx";

import { partitionActions, statusLabel } from "../utils/carePlan.js";
import "./CareCoordinator.css";
import Glyph from "../components/Glyph.jsx";
import Panes, { Paged } from "../components/Panes.jsx";

function Memories({ items, onForget }) {
  if (!items.length) return null;
  return (
    <section className="card">
      <h2 className="card-title"><Glyph name="brain" /> What Sanadi remembers about you ({items.length})</h2>
      <p className="muted" style={{ fontSize: 12.5 }}>Used to make answers fit you. Only you can remove these.</p>
      <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
        <Paged items={items} size={5} phone={5}>{(m) => (
          <li key={m.id} className="row between" style={{ gap: 10, alignItems: "center" }}>
            <span style={{ minWidth: 0 }}>{m.fact}</span>
            <button type="button" className="btn ghost sm" onClick={() => onForget(m)} aria-label={`Forget: ${m.fact}`}>Forget</button>
          </li>
        )}</Paged>
      </ul>
    </section>
  );
}

const roles = {
  safety: ["Safety", ShieldCheck], medication: ["Medicines", Pill], operations: ["Scheduling", CalendarCheck],
  clinical: ["Clinical", Stethoscope], engagement: ["Symptoms", Activity], rehabilitation: ["Rehab", Dumbbell],
  caregiver: ["Family access", Users], analytics: ["Trends", ChartNoAxesCombined], accessibility: ["Accessibility", Accessibility],
};
const engines = {
  "record-tools": "Record checks · no AI credits",
  "rules-only": "Local checks",
  "claude-care-agent": "Claude",
  "gemini-care-agent": "Gemini",
};
const examples = [
  ["Plan my follow-up", "Check my knee recovery, missed medicines and next visit. Prepare a brief for my doctor."],
  ["Check my medicines", "Compare my missed doses over the last two weeks and check which medicines have guidance."],
  ["Track a request", "Has my doctor acknowledged my visit brief or reviewed my request?"],
];
const stamp = iso => new Date(iso).toLocaleString(appLocale(), { dateStyle: "medium", timeStyle: "short" });

function Team({ entries, steps }) {
  if (!entries?.length && !steps?.length) return null;
  return <section className="card cc-team" id="cc-team">
    <div className="cc-line"><Network size={21}/><h2>How the team worked</h2></div>
    <div className="cc-evidence">
      {entries?.map(r => {
        const [label, Icon] = roles[r.agent] || [r.agent, Network];
        return <div key={r.agent} className="cc-finding">
          <Icon size={19} aria-hidden="true"/>
          <div><strong>{label}</strong>
            {roles[r.via] && <small> ← {roles[r.via][0]}</small>}
            <div className="muted">{r.content}</div>
          </div>
        </div>;
      })}
    </div>
    {!!steps?.length && <details><summary>Tool activity ({steps.length})</summary>
      {steps.map((s,i) => <div className="cc-line cc-step" key={i}>
        {s.kind === "error" ? <CircleAlert size={16}/> : <CheckCircle2 size={16}/>}
        <div>{s.title} <span className="muted">{s.detail}</span></div>
      </div>)}
    </details>}
  </section>;
}

function Action({ item, busy, decide, replan }) {
  const p = item.details || {};
  const [draft, setDraft] = useState(p.text || "");
  const pending = item.status === "pending";
  const brief = item.kind === "visit_brief";
  const invalid = brief && !draft.trim();
  const outbound = ["carer_alert", "visit_reminder"].includes(item.kind);
  const Icon = brief ? ClipboardList : outbound ? HeartHandshake : item.kind === "appointment" ? CalendarCheck : Stethoscope;
  return <article className="card cc-action" data-status={item.status}>
    <div className="cc-line cc-spread">
      <div className="cc-line"><Icon size={21}/><h3>{item.summary}</h3></div>
      <span role="status" className="cc-status">{statusLabel(item)}</span>
    </div>
    {p.scheduled_for && <div className="muted">{p.department} {stamp(p.scheduled_for)}</div>}
    {p.recipients?.length > 0 && <strong>{p.recipients.join(", ")}</strong>}
    {item.why && item.why !== p.message && <div className="muted">{item.why}</div>}
    {brief && pending ? <label className="cc-field">Edit before sharing
      <textarea dir="auto" maxLength={1500} rows={Math.min(10, draft.split("\n").length + 1)}
        value={draft} disabled={busy} onChange={e => setDraft(e.target.value)} />
    </label> : (p.text || p.message) && <div className="cc-copy" dir="auto">{p.text || p.message}</div>}
    {p.pain_level != null && <span>Pain · {p.pain_level}/10</span>}
    {item.kind === "doctor_review" && pending && <small>This request goes to the care team’s urgent review queue.</small>}
    {pending ? <div className="cc-line">
      <button className="btn" disabled={busy || invalid} onClick={() => decide(item, true, brief ? draft : undefined)}>
        {brief ? "Share brief" : outbound ? "Send message" : "Confirm"}
      </button>
      <button className="btn ghost" disabled={busy} onClick={() => decide(item, false)}>Not now</button>
    </div> : <div role="status" className="cc-line cc-spread">
      <span>{item.result}</span>
      {item.status === "failed" && p.visit_focus && <button className="btn sm ghost" disabled={busy}
        onClick={() => replan(p.visit_focus)}>Refresh plan</button>}
      {item.decided_at && <small>{stamp(item.decided_at)}</small>}
    </div>}
  </article>;
}

export default function CareCoordinator() {
  const { user } = useAuth();
  const toast = useToast();
  const [params] = useSearchParams();
  const [message, setMessage] = useState(() => params.get("ask") || "");
  const [running, setRunning] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [live, setLive] = useState(null);
  const [error, setError] = useState("");
  const [agent, setAgent] = useState(null);
  const [records, setRecords] = useState([]);
  const [memories, setMemories] = useState([]);
  const [pane, setPane] = useState(0);
  const [focus, setFocus] = useState("overview");
  const busy = running || busyId !== null;
  const { current, waiting, history } = partitionActions(agent?.proposals || [], records);
  const plan = agent?.plan;
  const urgent = agent?.emergency || live?.items?.some(s => s?.kind === "emergency");
  const load = () => api.agentActions(user.id, "all").then(setRecords).catch(e => setError(e.message));
  const remember = () => api.agentMemory(user.id).then(setMemories).catch(() => {});
  useEffect(() => {
    if (user?.role !== "patient") return;
    load();
    remember();
  }, [user?.id]);
  useEffect(() => {
    if (busy || !records.some(a => ["shared", "open"].includes(a.tracking))) return;
    const timer = setInterval(() => { if (!document.hidden) load(); }, 12000);
    return () => clearInterval(timer);
  }, [records, busy]);

  async function run(mode, topic = focus) {
    if (running || (mode === "ask" && !message.trim())) return;
    setPane(0);
    setRunning(true);
    setError("");
    setAgent(null);
    setLive({ items: [] });
    const event = ev => setLive(st => ({ ...reduceLive(st, ev), team: ev.team || st?.team }));
    try {
      const res = mode === "visit" ? await api.visitPlan(user.id, topic, event)
        : mode === "week" ? await api.agentReviewLive(user.id, event)
        : await api.agentRunLive(user.id, message.trim(), event);
      setAgent(res);
      if (res.steps?.some(s => s.kind === "memory")) remember();
    } catch (err) {
      setError(err.status === 503 ? "AI is unavailable. You can still prepare your next visit or review your week." : err.message);
    } finally {
      await load();
      setRunning(false);
      setLive(null);
    }
  }

  async function decide(item, yes, text) {
    if (busy) return;
    setBusyId(item.id);
    try {
      const res = yes ? await api.agentConfirm(item.id, text) : await api.agentDecline(item.id);
      setRecords(list => [res, ...list.filter(a => a.id !== res.id)]);
      if (res.status === "done") toast.success(res.result);
      if (res.status === "failed") {
        toast.error(res.result);
        if (item.details.visit_focus && res.replan) {
          await run("visit", item.details.visit_focus);
        }
      }
      if (res.status === "done" && item.kind === "appointment" && item.details.visit_focus)
        await run("visit", item.details.visit_focus);
    } catch (e) {
      toast.error(e.message);
      await load();
    } finally { setBusyId(null); }
  }

  const render = a => <Action key={a.id} item={a} busy={busy} decide={decide} replan={f => run("visit", f)}/>;
  return <div className="cc">
    <div className="cc-line cc-spread">
      <div><h1>AI Care Coordinator</h1><p className="muted">One request for your whole care team.</p></div>
      <Link to="/scorecard">How we test Sanad</Link>
    </div>
    <Panes value={pane} onChange={setPane} labels={["New request", `Waiting for your OK (${waiting.length})`, `Recent decisions (${history.length})`, "What Sanadi remembers"]}>
    <div className="cc">
    <section className="card cc-compose">
      <form onSubmit={e => { e.preventDefault(); run("ask"); }}>
        <label htmlFor="cc-request">What do you need done?</label>
        <div className="cc-input">
          <textarea id="cc-request" rows={2} maxLength={2000} dir="auto" value={message} disabled={busy}
            placeholder="Ask Sanad to check your record and prepare the next steps."
            onChange={e => setMessage(e.target.value)}/>
          <button className="btn" disabled={busy || !message.trim()}><Send size={17}/> Run Coordinator</button>
        </div>
        <div className="cc-line">
          {examples.map(([label, text]) => <button type="button" key={label} disabled={busy}
            className="btn ghost sm" onClick={() => setMessage(text)}>{label}</button>)}
        </div>
      </form>
      <div className="cc-shortcuts">
        <div className="cc-line">
          <button className="btn" disabled={busy} onClick={() => run("visit")}><CalendarCheck size={18}/> Prepare my next visit</button>
          <select aria-label="Visit focus" disabled={busy} value={focus} onChange={e => setFocus(e.target.value)}>
            <option value="overview">Overview</option><option value="medicines">Medicines</option><option value="recovery">Recovery</option>
          </select>
        </div>
        <button className="btn ghost" disabled={busy} onClick={() => run("week")}><Activity size={18}/> Review my week</button>
      </div>
    </section>
    <div className="cc-line cc-notice"><ShieldCheck size={17}/> You approve each change. Emergency alerts may go to permitted carers immediately.</div>
    {error && <ErrorNote message={error}/>}
    {urgent && <section className="card cc-urgent" role="alert">
      <strong>Possible emergency. Call 998 for an ambulance in the UAE now.</strong>
      <p>Sanadi cannot call for you.</p>
      {agent && <p>{agent.alerted ? "Family alerts sent in the app" : "No family alert was delivered."} {agent.alerted || ""}</p>}
    </section>}
    {running && <div className="card"><LiveSteps live={live}/></div>}
    {agent?.team?.length > 1 && !urgent && <button className="cc-roster" type="button"
      onClick={() => document.getElementById("cc-team")?.scrollIntoView({block:"start"})}>
      <span className="cc-line"><Network size={20}/><strong>How the team worked</strong></span>
      <span className="cc-icons"><small>{engines[agent.agent]}</small>{agent.team.map(r => {
        const [label, Icon] = roles[r.agent] || [r.agent, Network];
        return <span key={r.agent} title={label} aria-label={label}><Icon size={17}/></span>;
      })}<ChevronRight size={18}/></span>
    </button>}
    {plan && !urgent && <div className="card cc-plan">
      <div className="cc-line cc-spread"><div className="cc-line"><CalendarCheck/><h2>{plan.visit ? "Your next visit" : "Choose a visit first"}</h2></div>
        <Link to="/appointments">My appointments <ChevronRight size={15}/></Link></div>
      {plan.visit ? <>
        <strong>{plan.visit.department} · {stamp(plan.visit.when)}</strong>
        <div>I found this visit on your calendar, so I skipped a new booking.</div>
        {!plan.carers?.length && <small>No family carer has appointment access.</small>}
        {plan.brief_declined && <small>You declined the visit brief.</small>}
        {plan.reminder_declined && <small>You declined the family reminder.</small>}
      </> : <p>Confirm a time first. I’ll then check your record and prepare your visit brief.</p>}
    </div>}
    {agent?.reply && <AnswerCard answer={agent}/>}
    {!!agent?.signals?.length && <section className="card"><h2>What I found this week</h2>
      {agent.signals.map(s => <p key={s.key}><Glyph name={s.icon} /> {s.text}</p>)}</section>}
    {!urgent && current.length > 0 && <section className="cc-stack">
      <div className="cc-line cc-spread"><h2>Your plan</h2><button className="btn sm ghost" disabled={busy} onClick={load}><RefreshCw size={15}/> Check status</button></div>
      {current.map(render)}
    </section>}
    <Team entries={agent?.team || live?.team} steps={agent?.steps}/>
    {agent?.videos?.length > 0 && <Videos videos={agent.videos}/>}
    </div>
    {!urgent && waiting.length > 0 ? <div className="cc-stack"><Paged items={waiting} size={2} phone={1}>{render}</Paged></div> : null}
    {history.length ? <div className="cc-stack"><Paged items={history} size={2} phone={1}>{render}</Paged>
      <button className="btn sm ghost" onClick={load}><RefreshCw size={15}/> Check status</button></div> : null}
    {memories.length ? <Memories items={memories} onForget={async m => {
      try { await api.agentForget(m.id); remember(); toast.success("Forgotten"); } catch(e) { toast.error(e.message); }
    }}/> : null}
    </Panes>
    <div className="cc-line cc-spread muted"><small>Prototype · sample data · decision support only</small>
      <button type="button" className="linklike cc-line" onClick={() => openAssistant()}><MessagesSquare size={16}/> Ask Sanad</button></div>
  </div>;
}

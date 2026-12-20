import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import { ArrowLeft, ArrowRight, Check, CheckCircle2, Clock, Lightbulb, PlayCircle, Award, Sparkles, Printer, X } from "lucide-react";
import { appLocale } from "../i18n/translator.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useLocalStorage } from "../hooks/useLocalStorage.js";
import { coursesFor } from "../data/courses.js";
import { Paged } from "../components/Panes.jsx";

const ROLE_COPY = {
  patient: { title: "Learn about your health", sub: "Short, picture-led lessons chosen for you. A few minutes a day is enough." },
  caregiver: { title: "Learning for Primary Carers", sub: "Practical courses for caring safely at home — with certificates." },
  provider: { title: "Clinical learning", sub: "Short CPD-style modules for your practice — with certificates." },
};

/* ------------------------------------------------------------- activities */

const BREATH = [
  { label: "Breathe in", seconds: 4, scale: 1 },
  { label: "Hold", seconds: 4, scale: 1 },
  { label: "Breathe out", seconds: 6, scale: 0.55 },
];

function BreathPacer() {
  const reduce = useReducedMotion();
  const [running, setRunning] = useState(false);
  const [step, setStep] = useState(0);
  const [round, setRound] = useState(1);
  const [left, setLeft] = useState(BREATH[0].seconds);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setLeft((s) => s - 1), 1000);
    return () => clearInterval(t);
  }, [running, step, round]);

  useEffect(() => {
    if (!running || left > 0) return;
    const next = (step + 1) % BREATH.length;
    if (next === 0 && round >= 3) { setRunning(false); setDone(true); return; }
    if (next === 0) setRound((r) => r + 1);
    setStep(next);
    setLeft(BREATH[next].seconds);
  }, [left, running, step, round]);

  const start = () => { setStep(0); setRound(1); setLeft(BREATH[0].seconds); setDone(false); setRunning(true); };
  const phase = BREATH[step];

  return (
    <div className="learn-activity breath">
      <div className="breath-stage" aria-hidden="true">
        <motion.div
          className="breath-circle"
          animate={{ scale: running ? phase.scale : 0.7 }}
          transition={{ duration: reduce ? 0 : running ? phase.seconds : 0.4, ease: "easeInOut" }}
        />
      </div>
      <div className="breath-text" aria-live="polite">
        {done ? (
          <><strong>Well done.</strong><span className="muted">Notice how your shoulders feel now.</span></>
        ) : running ? (
          <><strong>{phase.label}</strong><span className="muted">{left} · round {round} of 3</span></>
        ) : (
          <><strong>Ready when you are</strong><span className="muted">In 4 · hold 4 · out 6 — three rounds</span></>
        )}
      </div>
      <button className="btn" onClick={running ? () => setRunning(false) : start}>
        {running ? "Stop" : done ? "Again" : "Start breathing"}
      </button>
    </div>
  );
}

function SitToStand() {
  return (
    <div className="learn-activity">
      <ol className="learn-steps">
        <li>Sit near the front of a sturdy chair, feet flat and hip-width apart.</li>
        <li>Lean forward slightly, cross your arms, and stand up using your legs.</li>
        <li>Pause, then lower yourself slowly back down. Try 5 times.</li>
      </ol>
      <Link to="/exercise" className="btn">
        <PlayCircle size={18} aria-hidden="true" /> Practise with the camera coach
      </Link>
    </div>
  );
}

/* --------------------------------------------------------- knowledge check */

function KnowledgeCheck({ check, onAnswered }) {
  const [picked, setPicked] = useState(null);
  const right = picked === check.answer;
  return (
    <fieldset className="learn-check">
      <legend><Sparkles size={16} aria-hidden="true" /> Quick check</legend>
      <p className="learn-check-q">{check.q}</p>
      <div className="learn-options">
        {check.options.map((o, i) => {
          const state = picked === null ? "" : i === check.answer ? "right" : i === picked ? "wrong" : "dim";
          return (
            <button
              key={i}
              type="button"
              className={`learn-option ${state}`}
              aria-pressed={picked === i}
              disabled={picked !== null && right}
              onClick={() => { setPicked(i); if (i === check.answer) onAnswered(); }}
            >
              <span className="learn-option-mark" aria-hidden="true">
                {state === "right" ? <Check size={16} /> : state === "wrong" ? <X size={16} /> : String.fromCharCode(65 + i)}
              </span>
              {o}
            </button>
          );
        })}
      </div>
      <AnimatePresence>
        {picked !== null && (
          <motion.p
            role="status"
            className={`learn-feedback ${right ? "right" : "wrong"}`}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
          >
            <strong>{right ? "That's right. " : "Not quite — try again. "}</strong>
            {right && check.why}
          </motion.p>
        )}
      </AnimatePresence>
    </fieldset>
  );
}

/* ----------------------------------------------------------------- player */

function CoursePlayer({ course, done, onComplete, onClose, onCertificate }) {
  const firstOpen = course.lessons.findIndex((_, i) => !done.has(i));
  const [idx, setIdx] = useState(firstOpen === -1 ? 0 : firstOpen);
  const [answered, setAnswered] = useState({});
  const topRef = useRef(null);
  const lesson = course.lessons[idx];
  const last = idx === course.lessons.length - 1;
  const canContinue = !lesson.check || answered[idx] || done.has(idx);
  const allDone = done.size === course.lessons.length;

  useEffect(() => { topRef.current?.focus(); }, [idx]);

  function next() {
    onComplete(idx);
    if (!last) setIdx(idx + 1);
  }

  return (
    <div className="learn-player">
      <button className="btn ghost sm learn-back" onClick={onClose}>
        <ArrowLeft size={16} aria-hidden="true" /> All courses
      </button>

      <div className="learn-player-grid">
        <nav className="learn-outline card" aria-label="Lessons">
          <img src={course.cover} alt="" className="learn-outline-cover" />
          <strong className="learn-outline-title">{course.title}</strong>
          <ol>
            {course.lessons.map((l, i) => (
              <li key={i}>
                <button
                  className={`learn-outline-item ${i === idx ? "active" : ""}`}
                  aria-current={i === idx ? "step" : undefined}
                  onClick={() => setIdx(i)}
                >
                  <span className={`learn-dot ${done.has(i) ? "done" : ""}`} aria-hidden="true">
                    {done.has(i) ? <Check size={13} /> : i + 1}
                  </span>
                  <span>{l.title}</span>
                  {done.has(i) && <span className="sr-only">(completed)</span>}
                </button>
              </li>
            ))}
          </ol>
        </nav>

          <motion.article
            key={idx}
            className="learn-lesson card"
            initial={{ opacity: 0, x: 12 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.2 }}
          >
            <div className="learn-lesson-meta muted">Lesson {idx + 1} of {course.lessons.length}</div>
            <h2 ref={topRef} tabIndex={-1} className="learn-lesson-title">{lesson.title}</h2>

            {lesson.video ? (
              <video
                className="learn-media"
                src={lesson.video}
                poster={lesson.image || course.cover}
                controls
                muted
                loop
                playsInline
                preload="metadata"
                aria-label={`Video: ${lesson.title}`}
              />
            ) : lesson.image ? (
              <img className="learn-media" src={lesson.image} alt="" loading="lazy" />
            ) : null}

            <p className="learn-body">{lesson.body}</p>

            {lesson.tip && (
              <aside className="learn-tip">
                <Lightbulb size={18} aria-hidden="true" />
                <span><strong>Tip: </strong>{lesson.tip}</span>
              </aside>
            )}

            {lesson.activity === "breathing" && <BreathPacer />}
            {lesson.activity === "sit-to-stand" && <SitToStand />}

            {lesson.check && (
              <KnowledgeCheck
                key={`${course.id}-${idx}`}
                check={lesson.check}
                onAnswered={() => setAnswered((a) => ({ ...a, [idx]: true }))}
              />
            )}

            <div className="learn-nav">
              <button className="btn ghost" disabled={idx === 0} onClick={() => setIdx(idx - 1)}>
                <ArrowLeft size={16} aria-hidden="true" /> Back
              </button>
              {last && (allDone || done.has(idx)) ? (
                <button className="btn" onClick={() => { onComplete(idx); onCertificate(); }}>
                  <Award size={18} aria-hidden="true" /> {course.audience === "patient" ? "See my badge" : "Get my certificate"}
                </button>
              ) : (
                <button className="btn" disabled={!canContinue} onClick={next}>
                  {last ? "Finish course" : "Next lesson"} <ArrowRight size={16} aria-hidden="true" />
                </button>
              )}
            </div>
            {!canContinue && <p className="muted learn-hint">Answer the quick check to continue.</p>}
          </motion.article>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------ certificate */

function Certificate({ course, userName, onClose }) {
  const date = new Date().toLocaleDateString(appLocale(), { dateStyle: "long" });
  const isBadge = course.audience === "patient";

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function print() {
    const w = window.open("", "_blank", "width=900,height=650");
    if (!w) return;
    const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
    w.document.write(`<!doctype html><html><head><title>Certificate</title><style>
      body{font-family:Georgia,serif;display:flex;align-items:center;justify-content:center;min-height:96vh;background:#f6f4ee;margin:0}
      .cert{background:#fff;border:3px double #b08d2f;border-radius:14px;padding:56px 72px;text-align:center;max-width:640px}
      .brand{color:#0e7490;font-weight:bold;letter-spacing:.14em;font-size:.8rem;text-transform:uppercase}
      h1{margin:14px 0 4px;font-size:2rem;color:#1e293b}
      .name{font-size:1.6rem;color:#0e7490;margin:18px 0 4px;font-style:italic}
      .course{font-size:1.15rem;font-weight:bold;margin:10px 0}
      .foot{margin-top:26px;color:#64748b;font-size:.85rem}
      .demo{margin-top:14px;color:#94a3b8;font-size:.72rem}
    </style></head><body><div class="cert">
      <div class="brand">Sanadi AI · Learning Hub</div>
      <h1>Certificate of Completion</h1>
      <div>this certifies that</div>
      <div class="name">${esc(userName)}</div>
      <div>has successfully completed</div>
      <div class="course">${esc(course.title)}</div>
      <div class="foot">${esc(date)} · ${course.lessons.length} lessons · ${esc(course.duration)}</div>
      <div class="demo">Demo certificate — not an accredited credential</div>
    </div><script>window.print()</script></body></html>`);
    w.document.close();
  }

  return (
    <div className="video-overlay" role="dialog" aria-modal="true" aria-label={isBadge ? "Course badge" : "Certificate"} onClick={onClose}>
      <motion.div
        className="card cert-card"
        initial={{ opacity: 0, scale: 0.94 }}
        animate={{ opacity: 1, scale: 1 }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cert-inner">
          <img src={course.cover} alt="" className="cert-cover" />
          <div className="cert-brand">SANADI AI · LEARNING HUB</div>
          <h2 style={{ margin: "10px 0 2px" }}>{isBadge ? "Course complete!" : "Certificate of Completion"}</h2>
          {isBadge ? (
            <p className="muted" style={{ margin: "4px 0 0" }}>Great work, {userName.split(" ")[0]}. You finished</p>
          ) : (
            <>
              <p className="muted" style={{ margin: 0 }}>this certifies that</p>
              <div className="cert-name">{userName}</div>
              <p className="muted" style={{ margin: 0 }}>has successfully completed</p>
            </>
          )}
          <div style={{ fontWeight: 800, fontSize: "1.1rem", margin: "8px 0" }}>{course.title}</div>
          <div className="muted" style={{ fontSize: ".82rem" }}>{date} · {course.lessons.length} lessons</div>
          {!isBadge && <div className="muted" style={{ fontSize: ".7rem", marginTop: 10 }}>Demo certificate — not an accredited credential</div>}
        </div>
        <div className="row" style={{ gap: 10, justifyContent: "center", marginTop: 16 }}>
          {!isBadge && <button className="btn" onClick={print}><Printer size={16} aria-hidden="true" /> Print / save PDF</button>}
          <button className={isBadge ? "btn" : "btn ghost"} onClick={onClose} autoFocus>Close</button>
        </div>
      </motion.div>
    </div>
  );
}

/* ------------------------------------------------------------------- page */

export default function Learning() {
  const { user } = useAuth();
  const role = user?.role || "patient";
  const copy = ROLE_COPY[role] || ROLE_COPY.patient;
  const firstName = user?.name?.split(" ")[0] || "";
  const [progress, setProgress] = useLocalStorage(`shifa_learn_${user?.id ?? "anon"}`, {});
  const [openId, setOpenId] = useState(null);
  const [certFor, setCertFor] = useState(null);

  const courses = useMemo(() => coursesFor(user), [user]);
  const doneSet = (c) => new Set(progress[c.id] || []);
  const pct = (c) => Math.round((doneSet(c).size / c.lessons.length) * 100);
  const totalLessons = courses.reduce((n, c) => n + c.lessons.length, 0);
  const doneLessons = courses.reduce((n, c) => n + doneSet(c).size, 0);
  const completed = courses.filter((c) => pct(c) === 100).length;

  // Feature: the course you're in the middle of, else the best match.
  const featured = courses.find((c) => pct(c) > 0 && pct(c) < 100) || courses.find((c) => pct(c) < 100) || courses[0];
  const rest = courses.filter((c) => c.id !== featured?.id);

  function complete(course, idx) {
    setProgress((p) => {
      const s = new Set(p[course.id] || []);
      s.add(idx);
      return { ...p, [course.id]: [...s] };
    });
  }

  useEffect(() => { window.scrollTo({ top: 0, behavior: "smooth" }); }, [openId]);

  const open = courses.find((c) => c.id === openId);
  if (open) {
    return (
      <>
        <CoursePlayer
          course={open}
          done={doneSet(open)}
          onComplete={(i) => complete(open, i)}
          onClose={() => setOpenId(null)}
          onCertificate={() => setCertFor(open)}
        />
        {certFor && <Certificate course={certFor} userName={user?.name || "Learner"} onClose={() => setCertFor(null)} />}
      </>
    );
  }

  const ring = totalLessons ? doneLessons / totalLessons : 0;

  return (
    <div className="learn">
      <header className="learn-hero">
        <div>
          <p className="learn-eyebrow">Learning Hub</p>
          <h1>{firstName ? `${copy.title}, ${firstName}` : copy.title}</h1>
          <p className="muted">{copy.sub}</p>
        </div>
        <div className="learn-ring" role="img" aria-label={`${doneLessons} of ${totalLessons} lessons done`}>
          <svg viewBox="0 0 44 44" aria-hidden="true">
            <circle cx="22" cy="22" r="19" className="learn-ring-track" />
            <circle cx="22" cy="22" r="19" className="learn-ring-fill" strokeDasharray={`${ring * 119.4} 119.4`} />
          </svg>
          <div><strong>{doneLessons}/{totalLessons}</strong><span>lessons</span></div>
        </div>
      </header>

      {featured && (
        <motion.button
          className="learn-feature"
          onClick={() => setOpenId(featured.id)}
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
        >
          <img src={featured.cover} alt="" />
          <div className="learn-feature-body">
            <span className="learn-chip">
              {pct(featured) > 0 ? "Continue where you left off" : featured.score > 0 ? "Picked for your health plan" : "Start here"}
            </span>
            <h2>{featured.title}</h2>
            <p>{featured.blurb}</p>
            <div className="learn-meta"><Clock size={15} aria-hidden="true" /> {featured.duration} · {featured.lessons.length} lessons</div>
            <div className="learn-bar"><span style={{ width: `${pct(featured)}%` }} /></div>
            <span className="btn learn-feature-cta">
              {pct(featured) > 0 ? "Continue" : "Start lesson 1"} <ArrowRight size={16} aria-hidden="true" />
            </span>
          </div>
        </motion.button>
      )}

      {rest.length > 0 && (
        <section>
          <h2 className="learn-section-title">{role === "patient" ? "More for you" : "Your courses"}</h2>
          <Paged items={rest} size={4} phone={3} className="learn-grid">{(c, i) => (
              <motion.button
                key={c.id}
                className="learn-card"
                onClick={() => setOpenId(c.id)}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.05 * i }}
              >
                <div className="learn-card-img">
                  <img src={c.cover} alt="" loading="lazy" />
                  {pct(c) === 100 && <span className="learn-done"><CheckCircle2 size={16} aria-hidden="true" /> Done</span>}
                  {c.score > 0 && pct(c) < 100 && <span className="learn-match">For you</span>}
                </div>
                <div className="learn-card-body">
                  <h3>{c.title}</h3>
                  <p className="muted">{c.blurb}</p>
                  <div className="learn-meta"><Clock size={14} aria-hidden="true" /> {c.duration} · {c.lessons.length} lessons</div>
                  <div className="learn-bar"><span style={{ width: `${pct(c)}%` }} /></div>
                </div>
              </motion.button>
            )}</Paged>
        </section>
      )}

      {completed > 0 && (
        <p className="learn-trophy muted">
          <Award size={18} aria-hidden="true" /> {completed} course{completed === 1 ? "" : "s"} complete — open a finished course to see your {role === "patient" ? "badge" : "certificate"} again.
        </p>
      )}
      <p className="muted learn-foot">Demo education content — not medical advice and not an accredited course.</p>
    </div>
  );
}

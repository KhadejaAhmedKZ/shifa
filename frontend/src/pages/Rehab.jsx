import { color as tokenColor, chart } from "../styles/tokens.js";
import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { useAuth } from "../context/AuthContext.jsx";
import { api } from "../api/client.js";
import { StatCard, Loader, ErrorNote } from "../components/ui.jsx";
import RehabSkeleton from "../components/RehabSkeleton.jsx";
import RehabCoach from "../components/RehabCoach.jsx";
import { useToast } from "../context/ToastContext.jsx";
import Glyph from "../components/Glyph.jsx";
import Panes, { Paged } from "../components/Panes.jsx";

const SCENE_BG = {
  garden: "linear-gradient(160deg,#134e2b,#166534)",
  beach: "linear-gradient(160deg,#0369a1,#0ea5e9)",
  forest: "linear-gradient(160deg,#14532d,#15803d)",
  space: "linear-gradient(160deg,#0f172a,#3730a3)",
  mountain: "linear-gradient(160deg,#1e293b,#475569)",
};

const ACHIEVEMENTS = [
  { id: "first", icon: "medal", label: "First Session", test: (p) => p.total_sessions >= 1 },
  { id: "streak5", icon: "flame", label: "5 Sessions", test: (p) => p.total_sessions >= 5 },
  { id: "streak10", icon: "award", label: "10 Sessions", test: (p) => p.total_sessions >= 10 },
  { id: "level3", icon: "star", label: "Level 3", test: (p) => p.level >= 3 },
  { id: "level5", icon: "star", label: "Level 5", test: (p) => p.level >= 5 },
  { id: "points100", icon: "gauge", label: "100 Points", test: (p) => p.total_points >= 100 },
];

const CONFETTI = ["party", "sparkles", "star", "party", "sparkles"];

function ConfettiBurst({ show }) {
  return (
    <AnimatePresence>
      {show && (
        <div className="confetti-field">
          {Array.from({ length: 16 }).map((_, i) => (
            <motion.span
              key={i}
              className="confetti-piece"
              initial={{ x: "50%", y: "60%", opacity: 1, scale: 0.6 }}
              animate={{
                x: `${50 + (Math.random() * 90 - 45)}%`,
                y: `${20 + Math.random() * 30}%`,
                opacity: 0,
                scale: 1.1,
                rotate: Math.random() * 200 - 100,
              }}
              transition={{ duration: 1.1 + Math.random() * 0.6, ease: "easeOut" }}
            >
              <Glyph name={CONFETTI[i % CONFETTI.length]} />
            </motion.span>
          ))}
        </div>
      )}
    </AnimatePresence>
  );
}

function formatDuration(sec) {
  const m = Math.floor(sec / 60).toString().padStart(2, "0");
  const s = (sec % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

export default function Rehab() {
  const { user } = useAuth();
  const toast = useToast();
  const patientId = user.id;
  const [exercises, setExercises] = useState([]);
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selected, setSelected] = useState(null);
  const [difficulty, setDifficulty] = useState("easy");
  const [reps, setReps] = useState(0);
  const [running, setRunning] = useState(false);
  const [done, setDone] = useState(false);
  const [phase, setPhase] = useState(0);
  const [sessionSeconds, setSessionSeconds] = useState(0);
  const [coachMode, setCoachMode] = useState(false); // camera rep-counting
  const [playing, setPlaying] = useState(true);       // instructor playback
  const [speed, setSpeed] = useState(1);
  const [coachView, setCoachView] = useState("front"); // front | side
  const [scores, setScores] = useState({ accuracy: 0, rom: 0, posture: 0, overall: 0 });
  const scoresRef = useRef(scores);
  scoresRef.current = scores;
  const timerRef = useRef(null);
  const rafRef = useRef(0);
  const clockRef = useRef(null);

  async function loadProgress() {
    try { setProgress(await api.rehabProgress(patientId)); } catch { /* ignore */ }
  }

  useEffect(() => {
    Promise.all([api.exercises(), api.rehabProgress(patientId)])
      .then(([ex, pr]) => { setExercises(ex); setProgress(pr); setSelected(ex[0]); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [patientId]);

  // Auto-counter (guided mode). In Motion Coach mode reps come from the camera.
  useEffect(() => {
    if (!running || !selected || coachMode) return;
    const speed = difficulty === "hard" ? 1600 : difficulty === "medium" ? 1200 : 900;
    timerRef.current = setInterval(() => {
      setReps((r) => {
        if (r + 1 >= selected.target_reps) {
          clearInterval(timerRef.current);
          setRunning(false);
          setDone(true);
          return selected.target_reps;
        }
        return r + 1;
      });
    }, speed);
    return () => clearInterval(timerRef.current);
  }, [running, selected, difficulty, coachMode]);

  // A real rep detected by the camera (Motion Coach mode).
  function addRealRep() {
    setReps((r) => {
      if (!selected || r >= selected.target_reps) return r;
      if (r + 1 >= selected.target_reps) { setRunning(false); setDone(true); return selected.target_reps; }
      return r + 1;
    });
  }

  useEffect(() => {
    if (!running || !selected) { setPhase(0); return; }
    const speed = difficulty === "hard" ? 1600 : difficulty === "medium" ? 1200 : 900;
    const startTime = performance.now();
    let lastUpdate = 0;
    function loop(now) {
      if (now - lastUpdate > 33) {
        setPhase(((now - startTime) % speed) / speed);
        lastUpdate = now;
      }
      rafRef.current = requestAnimationFrame(loop);
    }
    rafRef.current = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(rafRef.current);
  }, [running, selected, difficulty]);

  useEffect(() => {
    if (!running) { clearInterval(clockRef.current); return; }
    clockRef.current = setInterval(() => setSessionSeconds((s) => s + 1), 1000);
    return () => clearInterval(clockRef.current);
  }, [running]);

  function start() { setReps(0); setDone(false); setSessionSeconds(0); setRunning(true); }
  function stop() { clearInterval(timerRef.current); setRunning(false); }

  async function saveSession(painLevel) {
    if (!selected) return;
    const acc = coachMode && scoresRef.current.overall > 0 ? scoresRef.current.overall : null;
    try {
      const res = await api.logRehabSession({
        patient_id: patientId,
        exercise: selected.name,
        reps_completed: reps,
        reps_target: selected.target_reps,
        difficulty,
        pain_level: painLevel,
        accuracy: acc,
      });
      setDone(false);
      setReps(0);
      setScores({ accuracy: 0, rom: 0, posture: 0, overall: 0 });
      await loadProgress();
      setError("");
      toast.success(`Session saved — you earned ${res.points} points!`);
    } catch (e) { setError(e.message); }
  }

  // AI feedback line for the session summary, based on the coached scores.
  function summaryFeedback() {
    const s = scoresRef.current;
    if (!coachMode || s.overall === 0) return "Great effort completing your session — consistency is what drives recovery.";
    if (s.overall >= 88) return "Excellent form and range of motion — you're matching the coach beautifully. Keep this up!";
    if (s.posture < 70) return "Good work! Focus next time on keeping your back straight and steady through each rep.";
    if (s.rom < 70) return "Nice session. Try to move through the full range — reach the coach's end positions for more benefit.";
    return "Solid session — your accuracy is improving. A little more control on each rep will push your scores higher.";
  }

  if (loading) return <Loader label="Loading VR rehabilitation…" />;

  const pct = selected ? Math.round((reps / selected.target_reps) * 100) : 0;
  const levelPct = progress ? (progress.total_points % 100) : 0;
  const calorieFactor = difficulty === "hard" ? 0.9 : difficulty === "medium" ? 0.6 : 0.4;
  const calories = Math.round(reps * calorieFactor * 10);
  const unlocked = progress ? ACHIEVEMENTS.filter((a) => a.test(progress)) : [];

  return (
    <div className="grid" style={{ gap: 22 }}>
      <h1 className="sr-only">Rehabilitation session</h1>

      <ErrorNote message={error} />

      {progress && (
        <div className="grid cols-4">
          <StatCard icon="timer" value={formatDuration(sessionSeconds)} label="Session duration" accent={tokenColor["accent"]} />
          <StatCard icon="flame" value={calories} label="Est. calories" accent={chart[5]} />
          <StatCard icon="walk" value={`${pct}%`} label="Mobility this rep" accent={tokenColor["success"]} />
          <StatCard icon="bandage" value={progress.avg_pain ?? "—"} label="Avg pain" accent={tokenColor["danger"]} />
        </div>
      )}

      <Panes side className="rehab-main" labels={["Session", "Exercises and progress"]}>
        <div>
          <div
            className={"vr-stage" + (running ? " active" : "")}
            style={{ background: selected ? SCENE_BG[selected.vr_scene] : undefined, position: "relative" }}
          >
            <ConfettiBurst show={done} />
            <div className="vr-hud">
              <span><Glyph name="target" /> {selected?.name}</span>
              <span>{coachMode ? <><Glyph name="video" /> Coach Mode</> : <><Glyph name="film" /> Guided</>} · <Glyph name="settings" /> {difficulty}</span>
            </div>
            <div className={"rehab-skeleton-wrap" + (coachMode ? " coach" : "")}>
              {coachMode && selected ? (
                <RehabCoach
                  exerciseId={selected.id}
                  running={running && playing}
                  view={coachView}
                  speed={speed}
                  onRep={addRealRep}
                  onScore={setScores}
                />
              ) : (
                <RehabSkeleton exerciseId={selected?.id} bendFactor={phase} running={running} />
              )}
              {done && (
                <motion.div
                  className="rehab-done-badge"
                  initial={{ scale: 0 }}
                  animate={{ scale: 1 }}
                  transition={{ type: "spring", stiffness: 400, damping: 20 }}
                >
                  ✓ Session complete
                </motion.div>
              )}
            </div>
            <div className="rep-block">
              <span className="rep-label">{coachMode ? "Reps completed — keep going" : "Reps completed"}</span>
              <div className="rep-counter">{reps}<span>/{selected?.target_reps}</span></div>
            </div>
            <div style={{ width: "min(560px, 82%)" }}>
              <div className="progress-track" style={{ background: "rgba(255,255,255,.25)" }}>
                <motion.div className="progress-fill" animate={{ width: `${pct}%` }} transition={{ duration: 0.3 }} />
              </div>
            </div>
            <div style={{ marginTop: 12, opacity: .9, fontSize: ".95rem" }}>
              {done ? <><Glyph name="party" /> Great job — session complete!</> : running ? "Follow the coach and copy the movement…" : "Press Start when you're ready"}
            </div>
          </div>

          {done && (
            <motion.div className="card mt" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
              <h3 className="card-title"><Glyph name="flag" /> Session summary — {selected?.name}</h3>
              <div className="grid cols-3" style={{ gap: 10, marginTop: 6 }}>
                <StatCard icon="ok" value={`${reps}/${selected?.target_reps}`} label="Reps completed" accent={tokenColor["success"]} />
                <StatCard icon="timer" value={formatDuration(sessionSeconds)} label="Time exercised" accent={tokenColor["accent"]} />
                <StatCard icon="flame" value={calories} label="Est. calories" accent={chart[5]} />
                {coachMode && scores.overall > 0 && <>
                  <StatCard icon="target" value={`${scores.accuracy}%`} label="Accuracy" accent={tokenColor["success"]} />
                  <StatCard icon="walk" value={`${scores.rom}%`} label="Range of motion" accent={tokenColor["accent"]} />
                  <StatCard icon="person" value={`${scores.posture}%`} label="Posture" accent={chart[4]} />
                </>}
              </div>
              <div className="meal-note" style={{ marginTop: 12 }}>
                <strong><Glyph name="brain" /> AI feedback:</strong> {summaryFeedback()}
              </div>
              {exercises.length > 1 && (
                <p className="muted" style={{ fontSize: ".85rem", marginTop: 10 }}>
                  <Glyph name="pointer" /> Recommended next: <strong>{(exercises[(exercises.findIndex((e) => e.id === selected?.id) + 1) % exercises.length] || {}).name}</strong>
                </p>
              )}
            </motion.div>
          )}

          <div className="row wrap mt" style={{ gap: 10 }}>
            <button
              className={"btn sm " + (coachMode ? "" : "secondary")}
              onClick={() => setCoachMode((m) => !m)}
              disabled={running}
              title="Watch a virtual coach and copy the movement — the camera tracks your body and scores your form"
            >
              {coachMode ? <><Glyph name="video" /> Coach Mode: ON</> : <><Glyph name="video" /> Coach Mode: OFF</>}
            </button>
            {!running && !done && <button className="btn lg" onClick={start}><Glyph name="play" /> Start session</button>}
            {running && <button className="btn danger lg" onClick={stop}><Glyph name="pause" /> Pause</button>}
            {coachMode && running && (
              <div className="row" style={{ gap: 6 }}>
                <button className="btn secondary sm" onClick={() => setPlaying((p) => !p)} title="Play / pause the coach">
                  {playing ? <><Glyph name="pause" /> Coach</> : <><Glyph name="play" /> Coach</>}
                </button>
                {[0.5, 1, 1.5].map((sp) => (
                  <button key={sp} className={"btn sm " + (speed === sp ? "" : "secondary")} onClick={() => setSpeed(sp)}>{sp}×</button>
                ))}
                {["front", "side"].map((v) => (
                  <button key={v} className={"btn sm " + (coachView === v ? "" : "secondary")} onClick={() => setCoachView(v)}>{v}</button>
                ))}
              </div>
            )}
            {done && (
              <>
                <span className="muted" style={{ alignSelf: "center" }}>How much pain? </span>
                {[0, 3, 6, 9].map((p) => (
                  <button key={p} className="btn secondary" onClick={() => saveSession(p)}>
                    {p === 0 ? "None" : p <= 3 ? "Mild" : p <= 6 ? "Moderate" : "High"}
                  </button>
                ))}
              </>
            )}
            <div className="row" style={{ marginLeft: "auto" }}>
              {selected?.levels.map((lv) => (
                <button
                  key={lv}
                  className={"btn sm " + (difficulty === lv ? "" : "secondary")}
                  onClick={() => setDifficulty(lv)}
                  disabled={running}
                >
                  {lv}
                </button>
              ))}
            </div>
          </div>
        </div>

        <Panes labels={["Exercises", "Achievements", "Recent sessions"]}>
          <div className="card">
            <h3 className="card-title">Exercises</h3>
            <p className="card-sub">Choose your prescribed routine</p>
            {exercises.map((ex) => (
              <div
                key={ex.id}
                className="list-row"
                style={{ cursor: "pointer", opacity: running ? .5 : 1 }}
                onClick={() => { if (!running) { setSelected(ex); setReps(0); setDone(false); } }}
                onKeyDown={(e) => {
                  if ((e.key === "Enter" || e.key === " ") && !running) {
                    e.preventDefault();
                    setSelected(ex); setReps(0); setDone(false);
                  }
                }}
                role="button"
                tabIndex={running ? -1 : 0}
                aria-pressed={selected?.id === ex.id}
                aria-label={`Select exercise: ${ex.name}`}
              >
                <div className="lead">
                  <div className="dot">{selected?.id === ex.id ? <Glyph name="ok" /> : <Glyph name="dumbbell" />}</div>
                  <div>
                    <div style={{ fontWeight: 700 }}>{ex.name}</div>
                    <div className="muted" style={{ fontSize: ".8rem" }}>{ex.area} · {ex.target_reps} reps</div>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="card">
            <h3 className="card-title"><Glyph name="trophy" /> Achievements</h3>
            <p className="card-sub">{unlocked.length}/{ACHIEVEMENTS.length} unlocked{progress ? ` · Level ${progress.level} · ${levelPct}/100 pts` : ""}</p>
            <div className="achievement-grid">
              {ACHIEVEMENTS.map((a) => {
                const isUnlocked = unlocked.some((u) => u.id === a.id);
                return (
                  <div key={a.id} className={"achievement-badge" + (isUnlocked ? " unlocked" : "")} title={a.label}>
                    <span><Glyph name={a.icon} /></span>
                    <div className="muted" style={{ fontSize: ".68rem", marginTop: 4 }}>{a.label}</div>
                  </div>
                );
              })}
            </div>
          </div>

          {progress?.recent?.length > 0 ? (
            <div className="card">
          <h3 className="card-title">Recent sessions</h3>
          <Paged items={progress.recent} size={5} phone={4}>{(s, i) => (
            <div className="list-row" key={i}>
              <div className="lead">
                <div className="dot"><Glyph name="headset" /></div>
                <div>
                  <div style={{ fontWeight: 700 }}>{s.exercise}</div>
                  <div className="muted" style={{ fontSize: ".8rem" }}>{s.reps} reps · {s.difficulty}{s.accuracy != null ? ` · ${s.accuracy}%` : ""}</div>
                </div>
              </div>
              <span className="badge green">+{s.points} pts</span>
            </div>
          )}</Paged>
        </div>
          ) : null}
        </Panes>
      </Panes>

      
    </div>
  );
}

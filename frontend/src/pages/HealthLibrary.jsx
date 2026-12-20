// Health Library: every vetted topic and official video the care agent can cite,
// browsable and searchable. The data is a build-time copy of
// backend/data/medical_guidance.json (a test keeps the two in sync), so the page
// works even when the API is asleep.
import { useMemo, useState, useEffect } from "react";
import { Link } from "react-router-dom";
import { motion, AnimatePresence, useReducedMotion } from "framer-motion";
import { Search, PlayCircle, ExternalLink, X, Sparkles, BookOpen, ShieldCheck, Film } from "lucide-react";
import library from "../data/healthLibrary.json";
import { CATEGORIES, categoryOf, orgOf, searchTopics } from "../data/libraryCategories.js";
import Glyph from "../components/Glyph.jsx";
import Panes, { Paged } from "../components/Panes.jsx";

const ENTRIES = library.entries;
const ALL_VIDEOS = (() => {
  const seen = new Map();
  for (const e of ENTRIES) for (const v of e.videos || []) if (!seen.has(v.id)) seen.set(v.id, { ...v, topic: e });
  return [...seen.values()];
})();
// Give each topic card its own thumbnail: the first of its videos no earlier card used.
const THUMB = (() => {
  const used = new Set();
  const out = {};
  for (const e of ENTRIES) {
    const v = (e.videos || []).find((x) => !used.has(x.id));
    if (v) { out[e.id] = v; used.add(v.id); }
  }
  return out;
})();
const ORGS = new Set(ALL_VIDEOS.map((v) => v.channel).concat(ENTRIES.map((e) => orgOf(e).name)));

function Player({ v, autoplay = false }) {
  const [play, setPlay] = useState(autoplay);
  return (
    <div className="lib-player">
      {play ? (
        <iframe
          src={`https://www.youtube-nocookie.com/embed/${v.id}?autoplay=1&rel=0`}
          title={v.title}
          allow="autoplay; encrypted-media; picture-in-picture"
          allowFullScreen
        />
      ) : (
        <button type="button" onClick={() => setPlay(true)} aria-label={`Play video: ${v.title}`}>
          <img src={`https://i.ytimg.com/vi/${v.id}/hqdefault.jpg`} alt="" loading="lazy" />
          <span className="lib-play" aria-hidden="true"><PlayCircle size={34} /></span>
        </button>
      )}
    </div>
  );
}

function TopicCard({ e, onOpen, i }) {
  const reduce = useReducedMotion();
  const cat = categoryOf(e);
  const org = orgOf(e);
  const vid = THUMB[e.id];
  return (
    <motion.button
      type="button"
      className="lib-card"
      onClick={() => onOpen(e)}
      initial={reduce ? false : { opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, delay: Math.min(i, 12) * 0.03 }}
      style={{ "--cat": cat.color }}
    >
      <div className="lib-card-media">
        {vid ? <img src={`https://i.ytimg.com/vi/${vid.id}/mqdefault.jpg`} alt="" loading="lazy" /> : <span className="lib-card-emoji" aria-hidden="true"><Glyph name={cat.icon} /></span>}
        {e.videos?.length > 0 && (
          <span className="lib-badge-video"><Film size={12} /> {e.videos.length} video{e.videos.length > 1 ? "s" : ""}</span>
        )}
      </div>
      <div className="lib-card-body">
        <span className="lib-cat"><Glyph name={cat.icon} /> {cat.label}</span>
        <strong className="lib-card-title">{e.title.replace(/\s*\((NHS|WHO|AHA|BHF)\)$/, "")}</strong>
        <span className="lib-card-text">{e.passages[0]}</span>
        <span className="lib-org" style={{ background: org.color }}>{org.name}</span>
      </div>
    </motion.button>
  );
}

function TopicSheet({ e, onClose }) {
  const cat = categoryOf(e);
  const org = orgOf(e);
  useEffect(() => {
    const onKey = (ev) => ev.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const ask = `Tell me simply about ${e.title.replace(/\s*\(.*?\)\s*/g, " ").trim().toLowerCase()}. What should I do?`;
  return (
    <motion.div className="lib-overlay" onClick={onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      <motion.div
        className="lib-sheet"
        role="dialog"
        aria-modal="true"
        aria-label={e.title}
        onClick={(ev) => ev.stopPropagation()}
        initial={{ y: 40, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        exit={{ y: 30, opacity: 0 }}
        style={{ "--cat": cat.color }}
      >
        <button type="button" className="lib-close" onClick={onClose} aria-label="Close"><X size={20} /></button>
        <span className="lib-cat"><Glyph name={cat.icon} /> {cat.label}</span>
        <h2 className="lib-sheet-title">{e.title}</h2>

        <h3 className="lib-h3">The key facts</h3>
        <ol className="lib-facts">
          {e.passages.map((p, i) => <li key={i}>{p}</li>)}
        </ol>

        {e.videos?.length > 0 && (
          <>
            <h3 className="lib-h3"><Glyph name="film" /> Watch</h3>
            <div className="lib-video-grid">
              {e.videos.map((v) => (
                <div key={v.id}>
                  <Player v={v} />
                  <div className="lib-vtitle">{v.title}</div>
                  <div className="lib-vmeta"><ShieldCheck size={13} /> {v.channel}</div>
                </div>
              ))}
            </div>
          </>
        )}

        <div className="lib-sheet-foot">
          <a className="btn ghost" href={e.source} target="_blank" rel="noreferrer">
            Read on {org.name} <ExternalLink size={14} />
          </a>
          <Link className="btn" to={`/coordinator?ask=${encodeURIComponent(ask)}`}>
            <Sparkles size={16} /> Ask Sanadi about this
          </Link>
        </div>
        <p className="lib-disclaimer">General guidance from official health organisations. It does not replace your own doctor. In an emergency in the UAE, call 998.</p>
      </motion.div>
    </motion.div>
  );
}

export default function HealthLibrary() {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("all");
  const [open, setOpen] = useState(null);
  const [featured] = useState(() => ALL_VIDEOS[Math.floor(Math.random() * ALL_VIDEOS.length)]);

  const shown = useMemo(() => {
    const list = searchTopics(ENTRIES, q);
    return cat === "all" ? list : list.filter((e) => categoryOf(e).id === cat);
  }, [q, cat]);
  const counts = useMemo(() => {
    const c = {};
    for (const e of ENTRIES) c[categoryOf(e).id] = (c[categoryOf(e).id] || 0) + 1;
    return c;
  }, []);

  return (
    <div className="lib-page">
      <h1 className="sr-only">Health Library</h1>
      

      <Panes labels={["Topics", "Featured video"]}>
      <div className="lib-page">
      <div className="lib-search">
        <Search size={18} aria-hidden="true" />
        <input
          type="search"
          value={q}
          onChange={(ev) => setQ(ev.target.value)}
          placeholder="Search: stroke, sugar, sleep, warfarin, knee…"
          aria-label="Search the health library"
        />
      </div>

      <div className="lib-chips" role="group" aria-label="Filter by topic">
        <button type="button" className={`lib-chip ${cat === "all" ? "on" : ""}`} aria-pressed={cat === "all"} onClick={() => setCat("all")}>
          All <span>{ENTRIES.length}</span>
        </button>
        {CATEGORIES.filter((c) => counts[c.id]).map((c) => (
          <button key={c.id} type="button" className={`lib-chip ${cat === c.id ? "on" : ""}`} aria-pressed={cat === c.id}
            onClick={() => setCat(c.id)} style={{ "--cat": c.color }}>
            <Glyph name={c.icon} /> {c.label} <span>{counts[c.id]}</span>
          </button>
        ))}
      </div>

      <p className="lib-count" aria-live="polite">{shown.length} topic{shown.length === 1 ? "" : "s"}</p>
      {shown.length === 0 ? (
        <div className="card lib-empty">
          No topic matches “{q}”. Try a simpler word, or <Link to={`/coordinator?ask=${encodeURIComponent(q)}`}>ask Sanadi</Link>.
        </div>
      ) : (
        <Paged items={shown} size={8} phone={4} resetKey={`${q}|${cat}`} className="lib-grid">{(e, i) => <TopicCard key={e.id} e={e} i={i} onOpen={setOpen} />}</Paged>
      )}
      </div>
      <section className="lib-hero">
        <div className="lib-hero-text">
          <p className="lib-eyebrow"><BookOpen size={15} /> Health Library</p>
          <h2>Trusted health answers, explained simply</h2>
          <p className="lib-sub">Every topic here comes from the NHS, the WHO and leading heart, diabetes and eye charities. Sanadi uses this same library when it answers you.</p>
          <div className="lib-stats">
            <div><strong>{ENTRIES.length}</strong><span>topics</span></div>
            <div><strong>{ALL_VIDEOS.length}</strong><span>official videos</span></div>
            <div><strong>{ORGS.size}</strong><span>trusted sources</span></div>
          </div>
        </div>
        {featured && (
          <div className="lib-hero-video">
            <span className="lib-featured"><Glyph name="star" /> Featured video</span>
            <Player v={featured} />
            <div className="lib-vtitle light">{featured.title}</div>
            <div className="lib-vmeta light"><ShieldCheck size={13} /> {featured.channel}</div>
          </div>
        )}
      </section>
      </Panes>

      <AnimatePresence>{open && <TopicSheet e={open} onClose={() => setOpen(null)} />}</AnimatePresence>
    </div>
  );
}

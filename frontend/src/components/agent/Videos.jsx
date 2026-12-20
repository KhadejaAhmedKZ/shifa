// Official explainer videos (shared by the AI chat and the Care Coordinator).
import { useState } from "react";
import { Link } from "react-router-dom";
import Glyph from "../Glyph.jsx";

// Official explainer video: thumbnail first, the player loads only when tapped.
function VideoCard({ v }) {
  const [play, setPlay] = useState(false);
  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ position: "relative", aspectRatio: "16 / 9", borderRadius: 12, overflow: "hidden", background: "#000" }}>
        {play ? (
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${v.id}?autoplay=1&rel=0`}
            title={v.title}
            allow="autoplay; encrypted-media; picture-in-picture"
            allowFullScreen
            style={{ position: "absolute", inset: 0, width: "100%", height: "100%", border: 0 }}
          />
        ) : (
          <button type="button" onClick={() => setPlay(true)} aria-label={`Play video: ${v.title}`}
            style={{ position: "absolute", inset: 0, width: "100%", height: "100%", border: 0, padding: 0, cursor: "pointer", background: "transparent" }}>
            <img src={`https://i.ytimg.com/vi/${v.id}/hqdefault.jpg`} alt="" loading="lazy"
              style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }} />
            <span style={{ position: "absolute", left: "50%", top: "50%", transform: "translate(-50%,-50%)", width: 64, height: 64,
              borderRadius: "50%", background: "rgba(0,0,0,.65)", color: "#fff", display: "grid", placeItems: "center", fontSize: 26 }}><Glyph name="play" /></span>
          </button>
        )}
      </div>
      <div style={{ fontWeight: 700, fontSize: 14, marginTop: 8 }}>{v.title}</div>
      <div className="muted" style={{ fontSize: 12.5 }}>
        Video by <strong>{v.channel}</strong> ·{" "}
        <a href={v.url} target="_blank" rel="noreferrer">open on YouTube</a>
      </div>
    </div>
  );
}

export default function Videos({ videos, compact = false }) {
  if (!videos?.length) return null;
  return (
    <div className="card">
      <h2 className="card-title" style={{ marginBottom: 4 }}><Glyph name="film" /> Watch a short explainer</h2>
      <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
        From official health organisations, matched to the sources above.{" "}
        <Link to="/library">See all videos in the Health Library →</Link>
      </p>
      <div style={{ display: "grid", gap: 16, gridTemplateColumns: compact ? "1fr" : "repeat(auto-fit, minmax(240px, 1fr))", marginTop: 10 }}>
        {videos.map((v) => <VideoCard key={v.id} v={v} />)}
      </div>
    </div>
  );
}


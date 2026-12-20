import { useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { motion } from "framer-motion";
import { HOSPITALS, DOCTORS, SPECIALTIES } from "../data/directory.js";
import { EmptyState } from "../components/ui.jsx";
import BookVisitDialog from "../components/BookVisitDialog.jsx";
import Glyph from "../components/Glyph.jsx";
import { Paged } from "../components/Panes.jsx";

function Stars({ rating }) {
  return (
    <span className="stars" aria-label={`${rating} out of 5`}>
      {"★".repeat(Math.round(rating))}
      <span className="stars-dim">{"★".repeat(5 - Math.round(rating))}</span>
      <b> {rating.toFixed(1)}</b>
    </span>
  );
}

export default function FindCare() {
  const location = useLocation();
  const preset = location.state?.specialty;
  const [tab, setTab] = useState(preset ? "doctors" : "hospitals");
  const [specialty, setSpecialty] = useState(preset && SPECIALTIES.includes(preset) ? preset : "All");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("rating"); // rating | distance | wait

  const hospitals = useMemo(() => {
    let rows = HOSPITALS.filter(
      (h) =>
        (specialty === "All" || h.specialties.includes(specialty)) &&
        h.name.toLowerCase().includes(query.trim().toLowerCase())
    );
    if (sort === "rating") rows = [...rows].sort((a, b) => b.rating - a.rating);
    if (sort === "distance") rows = [...rows].sort((a, b) => a.distanceKm - b.distanceKm);
    if (sort === "wait") rows = [...rows].sort((a, b) => a.waitMins - b.waitMins);
    return rows;
  }, [specialty, query, sort]);

  const doctors = useMemo(
    () =>
      DOCTORS.filter(
        (d) =>
          (specialty === "All" || d.specialty === specialty) &&
          (d.name.toLowerCase().includes(query.trim().toLowerCase()) ||
            d.hospital.toLowerCase().includes(query.trim().toLowerCase()))
      ).sort((a, b) => b.rating - a.rating),
    [specialty, query]
  );

  // Booking opens a dialog right here — you stay on Find a doctor.
  const [booking, setBooking] = useState(null);
  function bookAt(department, place, doctor) {
    setBooking({ department, place, doctor });
  }

  return (
    <div className="grid" style={{ gap: 22 }}>
      <div className="page-head">
        <h1>Find a doctor</h1>
        <p>
          Top-rated hospitals and doctors near you.{" "}
          <span className="badge gray">demo directory — fictional data</span>
        </p>
      </div>

      <div className="row wrap" style={{ gap: 10 }}>
        <div className="tabs" style={{ marginBottom: 0, borderBottom: "none" }}>
          <button className={"tab" + (tab === "hospitals" ? " active" : "")} onClick={() => setTab("hospitals")}><Glyph name="hospital" /> Hospitals</button>
          <button className={"tab" + (tab === "doctors" ? " active" : "")} onClick={() => setTab("doctors")}><Glyph name="doctor" /> Doctors</button>
        </div>
        <input
          type="search"
          aria-label="Search doctors and hospitals by name"
          className="clinical-search"
          style={{ flex: "1 1 200px", maxWidth: 240 }}
          placeholder="Search by name…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <select aria-label="Specialty" value={specialty} onChange={(e) => setSpecialty(e.target.value)} style={{ flex: "1 1 120px", maxWidth: 180, width: "auto" }}>
          {SPECIALTIES.map((s) => <option key={s}>{s}</option>)}
        </select>
        {tab === "hospitals" && (
          <select aria-label="Sort hospitals by" value={sort} onChange={(e) => setSort(e.target.value)} style={{ flex: "1 1 120px", maxWidth: 180, width: "auto" }}>
            <option value="rating">Best rated</option>
            <option value="distance">Nearest</option>
            <option value="wait">Shortest wait</option>
          </select>
        )}
      </div>

      {tab === "hospitals" && (
        hospitals.length === 0 ? <EmptyState icon="hospital" title="No hospitals match" hint="Try another specialty." /> : (
          <Paged items={hospitals} size={4} phone={2} resetKey={`${query}|${specialty}|${sort}`} className="grid cols-2">{(h, i) => (
              <motion.div
                key={h.id}
                className="card"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: i * 0.05 }}
              >
                <div className="row between" style={{ alignItems: "flex-start", gap: 10 }}>
                  <div>
                    <h3 className="card-title" style={{ marginBottom: 2 }}>{h.name}</h3>
                    <div className="muted" style={{ fontSize: ".82rem" }}>
                      <Glyph name="pin" /> {h.area} · {h.distanceKm} km away
                    </div>
                  </div>
                  <Stars rating={h.rating} />
                </div>
                <div className="row wrap" style={{ gap: 6, margin: "10px 0" }}>
                  {h.specialties.map((s) => (
                    <span key={s} className="badge">{s}</span>
                  ))}
                </div>
                <div className="muted" style={{ fontSize: ".8rem", marginBottom: 10 }}>
                  {h.perks.join(" · ")}
                </div>
                <div className="row between" style={{ flexWrap: "wrap", gap: 8 }}>
                  <span className="badge green"><Glyph name="timer" /> ~{h.waitMins} min wait</span>
                  <button
                    className="btn sm"
                    onClick={() => bookAt(h.specialties[0] === "General" ? "General" : h.specialties[0], h.name)}
                  >
                    <Glyph name="calendar" /> Book here
                  </button>
                </div>
              </motion.div>
            )}</Paged>
        )
      )}

      {tab === "doctors" && (
        doctors.length === 0 ? <EmptyState icon="doctor" title="No doctors match" hint="Try another specialty." /> : (
          <Paged items={doctors} size={4} phone={2} resetKey={`${query}|${specialty}`} className="grid cols-2">{(d, i) => (
              <motion.div
                key={d.id}
                className="card"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: i * 0.05 }}
              >
                <div className="row between" style={{ alignItems: "flex-start", gap: 10 }}>
                  <div className="row" style={{ gap: 12 }}>
                    <div className="avatar" style={{ background: "var(--gradient-primary)" }}>
                      {d.name.split(" ").slice(-1)[0][0]}
                    </div>
                    <div>
                      <h3 className="card-title" style={{ marginBottom: 2 }}>{d.name}</h3>
                      <div className="muted" style={{ fontSize: ".82rem" }}>{d.specialty} · {d.hospital}</div>
                    </div>
                  </div>
                  <Stars rating={d.rating} />
                </div>
                <div className="row wrap" style={{ gap: 6, margin: "12px 0" }}>
                  <span className="badge gray">{d.years} yrs experience</span>
                  <span className="badge gray"><Glyph name="languages" /> {d.languages.join(", ")}</span>
                  <span className="badge gray">{d.reviews} reviews</span>
                </div>
                <button className="btn sm" onClick={() => bookAt(d.specialty, d.hospital, d.name)}>
                  <Glyph name="calendar" /> Book with {d.name.split(" ")[0]} {d.name.split(" ").slice(-1)[0]}
                </button>
              </motion.div>
            )}</Paged>
        )
      )}
      <BookVisitDialog booking={booking} onClose={() => setBooking(null)} />
    </div>
  );
}

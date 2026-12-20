// Grouping and search for the Health Library page (plain JS so node tests can use it).

export const CATEGORIES = [
  { id: "emergency", label: "Emergencies", icon: "siren", color: "#dc2626" },
  { id: "heart", label: "Heart & blood", icon: "heart", color: "#e11d48" },
  { id: "diabetes", label: "Diabetes & sugar", icon: "droplet", color: "#9333ea" },
  { id: "medicines", label: "Medicines", icon: "pill", color: "#0891b2" },
  { id: "mind", label: "Mind & memory", icon: "brain", color: "#7c3aed" },
  { id: "move", label: "Bones & moving", icon: "bone", color: "#ea580c" },
  { id: "senses", label: "Eyes & ears", icon: "eye", color: "#2563eb" },
  { id: "lungs", label: "Lungs & infections", icon: "wind", color: "#0d9488" },
  { id: "everyday", label: "Everyday health", icon: "leaf", color: "#16a34a" },
];

const BY_ID = Object.fromEntries(CATEGORIES.map((c) => [c.id, c]));

// Topic id -> category. Anything unlisted falls back to "everyday".
const MAP = {
  emergency: ["stroke", "sepsis", "heart-attack", "chest-pain", "heat", "dvt", "falls-help"],
  heart: ["blood-pressure", "hypertension", "heart-rate", "af", "heart-failure", "angina", "low-bp", "cholesterol"],
  diabetes: ["diabetes", "hypo", "metformin"],
  medicines: ["paracetamol", "ibuprofen", "warfarin", "statins", "amlodipine"],
  mind: ["dementia", "depression", "loneliness", "anxiety", "insomnia", "sleep"],
  move: ["knee", "hip", "falls", "activity", "osteoporosis", "gout", "pressure", "back-pain"],
  senses: ["hearing", "cataract", "amd", "glaucoma", "dizziness"],
  lungs: ["copd", "chest-infection", "uti", "cellulitis", "flu", "shingles", "smoking", "asthma", "common-cold", "cough", "allergies"],
};

export function categoryOf(entry) {
  const id = entry.id.replace(/^(nhs|who|aha|bhf)-/, "");
  for (const [cat, keys] of Object.entries(MAP)) {
    if (keys.some((k) => id === k || id.startsWith(k + "-") || id.endsWith("-" + k) || id.includes(k))) return BY_ID[cat];
  }
  return BY_ID.everyday;
}

const ORG_COLORS = [
  [/nhs/i, "NHS", "#005EB8"],
  [/who\.int|world health/i, "WHO", "#0093D5"],
  [/heart\.org|american heart/i, "AHA", "#C10E21"],
  [/bhf|british heart/i, "BHF", "#D2002E"],
];

export function orgOf(entry) {
  const hay = `${entry.source} ${entry.org}`;
  for (const [re, name, color] of ORG_COLORS) if (re.test(hay)) return { name, color };
  return { name: entry.org, color: "#475569" };
}

const norm = (s) => s.toLowerCase().normalize("NFKD").replace(/[^\p{L}\p{N}\s]/gu, " ");

/** Rank topics for a free-text query: title and tags weigh most, then the text. */
export function searchTopics(entries, query) {
  const words = norm(query || "").split(/\s+/).filter((w) => w.length > 1);
  if (!words.length) return entries;
  const scored = [];
  for (const e of entries) {
    const title = norm(e.title);
    const tags = norm((e.tags || []).join(" "));
    const body = norm(e.passages.join(" ") + " " + (e.videos || []).map((v) => v.title).join(" "));
    let score = 0;
    for (const w of words) {
      if (title.includes(w)) score += 5;
      if (tags.includes(w)) score += 4;
      if (body.includes(w)) score += 1;
    }
    if (score) scored.push([score, e]);
  }
  return scored.sort((a, b) => b[0] - a[0]).map(([, e]) => e);
}

import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { AlertTriangle, BookOpen, Check, ExternalLink, Lightbulb, Phone, Square, Volume2 } from "lucide-react";
import { appLocale } from "../../i18n/translator.js";

// Section headings the agent always writes in English; shown in the UI language.
const LABELS = {
  en: { short: "In short", todo: "What you can do", help: "Get help straight away if", know: "Good to know",
        sources: "Where this advice comes from", read: "Read aloud", stop: "Stop", call: "Call 998", open: "Read the full page", quotes: "What the page says",
        checked: "Checked against NHS / WHO guidance", offline: "AI offline · based on your record", related: "Related guidance" },
  ar: { short: "باختصار", todo: "ما يمكنك فعله", help: "اطلب المساعدة فورًا إذا", know: "معلومة مفيدة",
        sources: "مصدر هذه النصيحة", read: "استمع", stop: "إيقاف", call: "اتصل بـ 998", open: "اقرأ الصفحة كاملة", quotes: "ماذا تقول الصفحة",
        checked: "تم التحقق وفق إرشادات NHS / منظمة الصحة العالمية", offline: "الذكاء الاصطناعي غير متصل · بناءً على سجلك", related: "إرشادات ذات صلة" },
  ur: { short: "مختصر یہ کہ", todo: "آپ کیا کر سکتے ہیں", help: "فوراً مدد لیں اگر", know: "جاننا مفید ہے",
        sources: "یہ مشورہ کہاں سے ہے", read: "سنیں", stop: "روکیں", call: "998 پر کال کریں", open: "پورا صفحہ پڑھیں", quotes: "صفحہ کیا کہتا ہے",
        checked: "NHS / WHO رہنمائی سے تصدیق شدہ", offline: "AI آف لائن · آپ کے ریکارڈ کی بنیاد پر", related: "متعلقہ رہنمائی" },
};
const KEYS = { "in short": "short", "what you can do": "todo", "get help straight away if": "help", "good to know": "know" };

// Colour badge per organisation, so sources are recognisable at a glance.
const ORG = [
  [/nhs/i, "NHS", "#005EB8"],
  [/who\b|world health/i, "WHO", "#0093D5"],
  [/heart association|aha/i, "AHA", "#C10E21"],
  [/british heart/i, "BHF", "#E4002B"],
];
function orgBadge(title, url) {
  const hit = ORG.find(([rx]) => rx.test(title) || rx.test(url));
  return hit ? { tag: hit[1], color: hit[2] } : { tag: "📚", color: "var(--color-primary)" };
}

function lang() {
  const l = document.documentElement.lang;
  return LABELS[l] ? l : "en";
}

/** Split the reply into its "## " sections; null if the agent didn't use them. */
export function parseSections(text) {
  const out = {};
  let key = null;
  let found = false;
  for (const raw of text.split("\n")) {
    const h = raw.trim().match(/^#{1,4}\s*(.+?)\s*:?\s*$/);
    const k = h && KEYS[h[1].replace(/\*/g, "").toLowerCase()];
    if (k) { key = k; found = true; out[k] = []; continue; }
    if (key) out[key].push(raw);
    else (out.intro ||= []).push(raw);
  }
  if (!found) return null;
  const clean = (lines) => (lines || []).map((l) => l.trim()).filter(Boolean);
  const items = (lines) => clean(lines).map((l) => l.replace(/^(?:[-*•]|\d+[.)])\s+/, ""));
  return {
    short: clean([...(out.intro || []), ...(out.short || [])]).join(" "),
    todo: items(out.todo),
    help: items(out.help),
    know: clean(out.know).join(" "),
  };
}

// Inline text: **bold** and [n] citations as small numbered bubbles.
export function Inline({ text }) {
  return text.split(/(\*\*[^*]+\*\*|\[\d+\])/g).map((part, j) => {
    const cite = part.match(/^\[(\d+)\]$/);
    if (cite)
      return (
        <a key={j} href={`#source-${cite[1]}`} className="cite-dot" aria-label={`Source ${cite[1]}`}
          onClick={(e) => {
            e.preventDefault();
            const el = document.getElementById(`source-${cite[1]}`);
            el?.scrollIntoView({ behavior: "smooth", block: "center" });
            el?.classList.add("flash");
            setTimeout(() => el?.classList.remove("flash"), 1200);
          }}>
          {cite[1]}
        </a>
      );
    const bold = part.match(/^\*\*([^*]+)\*\*$/);
    return bold ? <strong key={j}>{bold[1]}</strong> : <span key={j}>{part}</span>;
  });
}

// Plain fallback when the reply has no sections: paragraphs and bullet lists.
function PlainText({ text }) {
  const blocks = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) { blocks.push(null); continue; }
    const item = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    const last = blocks[blocks.length - 1];
    if (item) {
      if (last?.type === "ul") last.items.push(item[1]);
      else blocks.push({ type: "ul", items: [item[1]] });
    } else if (last?.type === "p") last.text += " " + line.replace(/^#+\s*/, "");
    else blocks.push({ type: "p", text: line.replace(/^#+\s*/, "") });
  }
  return blocks.filter(Boolean).map((b, i) =>
    b.type === "ul" ? (
      <ul key={i} className="ans-list">{b.items.map((t, k) => <li key={k}><Inline text={t} /></li>)}</ul>
    ) : (
      <p key={i} className="ans-p"><Inline text={b.text} /></p>
    )
  );
}

function speakable(text) {
  return text.replace(/\[\d+\]/g, "").replace(/\*\*/g, "").replace(/^#+\s*/gm, "").replace(/^\s*[-*•]\s+/gm, "").trim();
}

function ReadAloud({ text, L }) {
  const [on, setOn] = useState(false);
  useEffect(() => () => window.speechSynthesis?.cancel(), []);
  if (!("speechSynthesis" in window)) return null;
  const toggle = () => {
    if (on) { window.speechSynthesis.cancel(); setOn(false); return; }
    const u = new SpeechSynthesisUtterance(speakable(text));
    u.lang = appLocale();
    u.rate = 0.9;
    u.onend = () => setOn(false);
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
    setOn(true);
  };
  return (
    <button type="button" className="ans-read" onClick={toggle} aria-pressed={on}>
      {on ? <Square size={16} /> : <Volume2 size={18} />} {on ? L.stop : L.read}
    </button>
  );
}

function Sources({ sources, related, L }) {
  if (!sources?.length) return null;
  return (
    <div className="ans-sources">
      <div className="ans-sources-title"><BookOpen size={16} /> {related ? L.related : L.sources}</div>
      <div className="ans-source-grid">
        {sources.map((s) => {
          const b = orgBadge(s.title, s.url);
          return (
            <div key={s.n} id={`source-${s.n}`} className="ans-source">
              <span className="ans-source-num">{s.n}</span>
              <span className="ans-org" style={{ background: b.color }}>{b.tag}</span>
              <div style={{ minWidth: 0 }}>
                <a href={s.url} target="_blank" rel="noreferrer" className="ans-source-link">
                  {s.title.replace(/\s*\((NHS|WHO)\)\s*$/, "")} <ExternalLink size={13} aria-label={L.open} />
                </a>
                {s.quotes?.[0] && (
                  <details>
                    <summary>{L.quotes}</summary>
                    {s.quotes.slice(0, 2).map((q) => <blockquote key={q}>{q}</blockquote>)}
                  </details>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default function AnswerCard({ answer }) {
  const L = LABELS[lang()];
  const sec = parseSections(answer.reply || "");
  const offline = answer.agent === "rules-only";
  const item = { hidden: { opacity: 0, y: 8 }, show: { opacity: 1, y: 0 } };

  return (
    <motion.article className="ans-card" initial="hidden" animate="show"
      transition={{ staggerChildren: 0.09 }} aria-live="polite">
      <motion.header variants={item} className="ans-head">
        <div className="ans-avatar" aria-hidden="true">S</div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div className="ans-name">Sanadi</div>
          <div className="ans-badge">{offline ? L.offline : <><Check size={13} /> {L.checked}</>}</div>
        </div>
        <ReadAloud text={answer.reply || ""} L={L} />
      </motion.header>

      {sec ? (
        <>
          {sec.short && (
            <motion.section variants={item} className="ans-short">
              <div className="ans-label">{L.short}</div>
              <p><Inline text={sec.short} /></p>
            </motion.section>
          )}
          {sec.todo.length > 0 && (
            <motion.section variants={item} className="ans-block">
              <div className="ans-label">{L.todo}</div>
              <ul className="ans-steps">
                {sec.todo.map((t, i) => (
                  <li key={i}><span className="ans-tick"><Check size={16} strokeWidth={3} /></span><span><Inline text={t} /></span></li>
                ))}
              </ul>
            </motion.section>
          )}
          {sec.help.length > 0 && (
            <motion.section variants={item} className="ans-help" role="note">
              <div className="ans-label"><AlertTriangle size={17} /> {L.help}</div>
              <ul>{sec.help.map((t, i) => <li key={i}><Inline text={t} /></li>)}</ul>
              <a className="ans-call" href="tel:998"><Phone size={16} /> {L.call}</a>
            </motion.section>
          )}
          {sec.know && (
            <motion.section variants={item} className="ans-know">
              <Lightbulb size={18} aria-hidden="true" />
              <p><span className="ans-label" style={{ display: "inline" }}>{L.know}: </span><Inline text={sec.know} /></p>
            </motion.section>
          )}
        </>
      ) : (
        <motion.section variants={item} className="ans-block ans-plain"><PlainText text={answer.reply || ""} /></motion.section>
      )}

      <motion.div variants={item}>
        <Sources sources={answer.sources} related={offline} L={L} />
      </motion.div>
    </motion.article>
  );
}

// Emoji still arrive from the backend and the AI. The interface shows line icons
// instead (components/Glyph.jsx); this file has the shared, React-free part.

// One emoji, including joined ones such as 👨‍⚕️. Arrows, ticks and ★ are plain text.
const ONE = "(?:[\\u{1F000}-\\u{1FAFF}\\u2600-\\u2604\\u2607-\\u26FF\\u2705\\u270B\\u2728\\u2753-\\u2757\\u2764\\u23E9-\\u23FA\\u231A\\u231B\\u25B6\\u2B50\\u25D0\\u25CE\\u27A4]\\uFE0F?)";
export const EMOJI = new RegExp(`${ONE}(?:\\u200D(?:${ONE}|[\\u2695\\u2640\\u2642]\\uFE0F?))*`, "gu");

export const EMOJI_NAMES = {
  "🧠": "brain", "💊": "pill", "👥": "users", "👨‍⚕": "doctor", "🩺": "doctor", "❤": "heart", "📅": "calendar", "🗓": "calendar",
  "🛡": "shield", "📊": "chart", "🥧": "pie", "📈": "trend", "♿": "accessibility", "🥽": "headset", "◐": "contrast", "🔊": "volume",
  "👁": "eye", "👀": "eye", "📢": "megaphone", "🌿": "leaf", "🌱": "sprout", "⚠": "warning", "🔄": "restart", "🎉": "party", "🎊": "party",
  "📡": "offline", "💬": "chat", "🗣": "languages", "⏹": "stop", "📹": "video", "🎥": "video", "▶": "play", "🎬": "film", "🎞": "film",
  "📋": "clipboard", "📷": "camera", "➤": "send", "👋": "hand", "✋": "hand", "👉": "pointer", "👆": "pointer", "🧪": "lab", "🔬": "microscope",
  "⏳": "hourglass", "🎤": "mic", "🎙": "mic", "💡": "idea", "♀": "female", "♂": "male", "🚨": "siren", "🆘": "sos", "🏥": "hospital",
  "🔒": "lock", "🚑": "ambulance", "📝": "note", "🔔": "bell", "🔕": "bell-off", "📍": "pin", "🗺": "map", "💳": "card", "🔖": "tag", "🚩": "flag", "🏁": "flag",
  "🔍": "search", "🧍": "person", "🚶": "walk", "🏃": "walk", "🦵": "walk", "🦿": "walk", "🏠": "home", "🚚": "truck", "📦": "package", "⏱": "timer",
  "⭐": "star", "🌟": "star", "💫": "sparkles", "✨": "sparkles", "🆔": "id", "🟢": "ok", "✅": "ok", "🔴": "alert", "🔵": "circle", "⚪": "circle",
  "💾": "save", "🛑": "halt", "📵": "video-off", "🎯": "target", "⚙": "settings", "🏆": "trophy", "🥇": "medal", "🏅": "award", "💯": "gauge", "🔥": "flame",
  "📚": "book", "🤖": "bot", "📭": "inbox", "🔠": "text", "🧩": "puzzle", "⏰": "alarm", "🩸": "droplet", "🌬": "wind", "💨": "wind", "🫁": "wind",
  "💉": "syringe", "📏": "ruler", "🤰": "baby", "🧒": "baby", "🏋": "dumbbell", "💪": "arm", "🦴": "bone", "🩹": "bandage", "❔": "question",
  "🍽": "utensils", "🍴": "utensils", "🍎": "apple", "🛌": "bed", "🪑": "chair", "⏸": "pause", "◎": "target", "ℹ": "info",
};

export const emojiName = (e) => EMOJI_NAMES[e.replace(/\uFE0F/g, "").replace(/\u200D[\u2640\u2642]/g, "")];

/** The same text without emoji (for titles, toasts and spoken text). */
export const stripEmoji = (s) => (typeof s === "string" ? s.replace(EMOJI, "").replace(/ {2,}/g, " ").trim() : s);

/** Backend alert titles start with an emoji; the interface adds its own icon. */
export function cleanTitles(data) {
  if (Array.isArray(data)) data.forEach(cleanTitles);
  else if (data && typeof data === "object") {
    for (const k of Object.keys(data)) {
      if (k === "title") data[k] = stripEmoji(data[k]);
      else cleanTitles(data[k]);
    }
  }
  return data;
}

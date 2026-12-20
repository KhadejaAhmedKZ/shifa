import * as L from "./glyphIcons.js";
import { EMOJI, emojiName } from "../utils/emoji.js";

/** A line icon by name ("pill") or by the emoji the backend sends.
 *  Decorative by default: always keep a text label next to it. */
export default function Glyph({ name, size = "1.15em", className = "", ...rest }) {
  if (!name) return null;
  const Icon = L.ICONS[name] || L.ICONS[emojiName(String(name))] || L.ICONS.info;
  return <Icon size={size} strokeWidth={2} className={`glyph ${className}`.trim()} aria-hidden="true" {...rest} />;
}

/** Text from the AI or backend, with any emoji drawn as icons. */
export function glyphText(text, key = "g") {
  if (typeof text !== "string" || text.search(EMOJI) < 0) return text;
  const out = [];
  let last = 0;
  for (const m of text.matchAll(EMOJI)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    // Emoji without a matching icon are decoration and are dropped.
    const name = emojiName(m[0]);
    if (name) out.push(<Glyph key={`${key}-${m.index}`} name={name} />);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

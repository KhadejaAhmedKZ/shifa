// The interface uses line icons (Glyph), not emoji.
import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { EMOJI, EMOJI_NAMES, stripEmoji, emojiName, cleanTitles } from "../src/utils/emoji.js";

const src = new URL("../src/", import.meta.url);
const files = readdirSync(src, { recursive: true }).filter((f) => /\.(jsx?|json|css)$/.test(f) && !f.endsWith("utils/emoji.js"));

test("no emoji in the app's own code or translations", () => {
  for (const f of files) assert.equal((readFileSync(new URL(f, src), "utf8").match(EMOJI) || []).join(" "), "", f);
});

test("every icon name used has an icon", () => {
  const table = readFileSync(new URL("components/glyphIcons.js", src), "utf8");
  const known = new Set([...table.split("export const ICONS")[1].matchAll(/(?:"([\w-]+)"|\b(\w+)):/g)].map((m) => m[1] || m[2]));
  for (const n of Object.values(EMOJI_NAMES)) assert.ok(known.has(n), n);
  for (const f of files.filter((x) => x.endsWith(".jsx"))) {
    for (const m of readFileSync(new URL(f, src), "utf8").matchAll(/<Glyph name="([^"]+)"/g)) assert.ok(known.has(m[1]), `${f}: ${m[1]}`);
  }
});

test("backend emoji become icons and leave alert titles", () => {
  for (const e of ["📋", "💊", "📅", "📷", "📝", "🧪", "🏃", "🩺", "📚", "🧠", "🚨", "📈", "✅", "🥽", "❤️", "🫁", "🧒", "🤰", "✋", "◎"]) assert.ok(emojiName(e), e);
  assert.equal(stripEmoji("👨‍⚕️ Doctors"), "Doctors");
  assert.deepEqual(cleanTitles([{ title: "🚨 Urgent: possible emergency", note: "🙂" }]), [{ title: "Urgent: possible emergency", note: "🙂" }]);
});

test("shared layout pieces are imported where they are used", () => {
  for (const f of files.filter((x) => x.endsWith(".jsx"))) {
    const code = readFileSync(new URL(f, src), "utf8");
    for (const name of ["Panes", "Paged", "Glyph", "Markdown", "Link"]) {
      if (code.includes(`<${name} `)) assert.match(code, new RegExp(`(import[^;]*\\b${name}\\b|function ${name}\\b)`), `${f}: ${name}`);
    }
  }
});

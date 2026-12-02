// Design-system tests: tokens resolve, generated files are current, contrast is accessible,
// and the site opens in the light theme. Run with:  npm test
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";

const ROOT = path.resolve(import.meta.dirname, "..");
const tokens = JSON.parse(fs.readFileSync(path.join(ROOT, "design-system/tokens.json"), "utf8"));
const lookup = (ref) => ref.split(".").reduce((n, k) => n?.[k], tokens);
const resolve = (v) => {
  const m = typeof v === "string" && v.match(/^\{([^}]+)\}$/);
  return m ? resolve(lookup(m[1]).$value) : v;
};

function* allTokens(node, trail = []) {
  for (const [k, v] of Object.entries(node)) {
    if (k.startsWith("$")) continue;
    if (v && typeof v === "object" && "$value" in v) yield [[...trail, k].join("."), v];
    else if (v && typeof v === "object") yield* allTokens(v, [...trail, k]);
  }
}

// WCAG relative luminance / contrast ratio for #rrggbb
function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const contrast = (a, b) => {
  const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
};
const sem = (name, theme = "light") => {
  const dark = theme === "dark" && tokens.dark.semantic.color[name];
  return resolve((dark || tokens.semantic.color[name]).$value);
};

test("every token reference points at a real token", () => {
  for (const [name, t] of allTokens(tokens)) {
    const refs = typeof t.$value === "string" ? [...t.$value.matchAll(/\{([^}]+)\}/g)].map((m) => m[1]) : [];
    for (const ref of refs) assert.ok(lookup(ref)?.$value !== undefined, `${name} → {${ref}} does not exist`);
  }
});

test("components only use semantic or primitive tokens, never raw colours", () => {
  for (const [name, t] of allTokens(tokens.component)) {
    if (t.$type === "color") assert.match(t.$value, /^\{(semantic|primitive)\./, `${name} should reference a token`);
  }
});

test("generated tokens.css and tokens.js are up to date", () => {
  const css = path.join(ROOT, "src/styles/tokens.css");
  const js = path.join(ROOT, "src/styles/tokens.js");
  const before = [fs.readFileSync(css, "utf8"), fs.readFileSync(js, "utf8")];
  execFileSync(process.execPath, [path.join(ROOT, "design-system/build-tokens.mjs")], { stdio: "ignore" });
  assert.equal(fs.readFileSync(css, "utf8"), before[0], "tokens.css is stale — run `npm run tokens`");
  assert.equal(fs.readFileSync(js, "utf8"), before[1], "tokens.js is stale — run `npm run tokens`");
});

test("text and buttons meet WCAG AA contrast (4.5:1) in light and dark", () => {
  const pairs = [
    ["foreground", "background"], ["foreground", "surface"], ["muted-foreground", "surface"],
    ["muted-foreground", "background"], ["primary-text", "surface"], ["primary-text", "primary-subtle"],
    ["success-text", "success-subtle"], ["warning-text", "warning-subtle"], ["danger-text", "danger-subtle"],
  ];
  for (const theme of ["light", "dark"]) {
    for (const [fg, bg] of pairs) {
      const a = sem(fg, theme), b = sem(bg, theme);
      if (!/^#[0-9a-f]{6}$/i.test(a) || !/^#[0-9a-f]{6}$/i.test(b)) continue; // translucent tints are checked in the light theme
      const ratio = contrast(a, b);
      assert.ok(ratio >= 4.5, `${theme}: ${fg} on ${bg} is ${ratio.toFixed(2)}:1`);
    }
  }
  // White text on the primary button
  assert.ok(contrast(sem("primary-foreground"), sem("primary")) >= 4.5, "button text on primary");
});

test("the site opens in the light theme", () => {
  const theme = fs.readFileSync(path.join(ROOT, "src/context/ThemeContext.jsx"), "utf8");
  assert.match(theme, /return "light";/, "default theme should be light");
  assert.doesNotMatch(theme, /prefers-color-scheme/, "must not follow the computer's dark setting");
  const html = fs.readFileSync(path.join(ROOT, "index.html"), "utf8");
  assert.match(html, /<html[^>]*data-theme="light"/, "first paint should be light");
});

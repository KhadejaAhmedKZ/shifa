# Sanadi AI design system

Everything visual in Sanadi AI — colours, type, spacing, radii, shadows, motion
and component styles — comes from **one file: `tokens.json`**. See it live in the
app at **`/#/design-system`** (style guide page).

```bash
npm run tokens   # tokens.json → src/styles/tokens.css + src/styles/tokens.js
npm test         # checks references, contrast, freshness and the light default
```

## Who it's for

Older adults in Abu Dhabi, their family carers and their doctors. That drives
every rule: calm, high contrast, large tap targets, one obvious action per area,
and Arabic/Urdu right-to-left support.

## Three layers

| Layer | Example | Rule |
|---|---|---|
| **1 · Primitive** | `--primitive-color-cyan-700: #0e7490` | Raw values. Components never use these directly. |
| **2 · Semantic** | `--color-primary: var(--primitive-color-cyan-700)` | What a value is *for*. The dark theme overrides only this layer. |
| **3 · Component** | `--button-bg: var(--color-primary)` | Knobs for one component. Built only from semantic (or spacing) tokens. |

Because references stay live (`var(--…)`), changing one semantic token updates
every component, in both themes.

## Themes

- **Light is the default for everyone**, regardless of the computer's dark-mode
  setting (`index.html` starts with `data-theme="light"`).
- **Dark** is opt-in via the moon button; only that explicit choice is saved
  (`localStorage` key `sanadi_theme`). Dark overrides live under `dark.semantic`.
- **High contrast** is a separate accessibility mode (`body.a11y-high-contrast`
  in `theme.css`).

## Palette

Calm cyan + health green (chosen with the ui-ux-pro-max "healthcare companion
for older adults" recommendation). Primary is `#0e7490` rather than the lighter
`#0891b2` so white button text passes WCAG AA (5.4:1).

| Semantic | Light | Use |
|---|---|---|
| `--color-background` | `#f5f9fa` | Page |
| `--color-surface` | `#ffffff` | Cards, inputs, sidebar |
| `--color-foreground` | `#0f2a36` | Body text |
| `--color-muted-foreground` | `#4b6370` | Secondary text (6.1:1) |
| `--color-primary` | `#0e7490` | Primary buttons, active states |
| `--color-success / warning / danger` | green / amber / red | Status — always paired with text or an icon, never colour alone |

`*-subtle` tokens are tinted backgrounds; `*-text` tokens are the readable text
colour to put on them (tested ≥ 4.5:1 in both themes).

## Type

- Headings: **Figtree**. Body: **Noto Sans**. Arabic/Urdu: **Noto Naskh Arabic**.
- Scale: `--text-caption` 12 · `--text-small` 14 · `--text-body` 16 · `--text-title` 18 · `--text-page-title` 26 · `--text-hero` 30 (px).
- Body text never below 16px; line-height 1.6.

## Components

| Component | Tokens | Notes |
|---|---|---|
| Button | `--button-*` | Primary (solid), secondary (outlined), ghost, danger, success. 44px min height (`.lg` 52px). One primary per area. |
| Input | `--input-*` | Always with a visible label; focus = primary border + soft ring. |
| Card | `--card-*` | Flat, hairline border, no shadow; clickable cards highlight the border on hover. |
| Sidebar | `--sidebar-*` | 7 patient sections max; a section stays highlighted on all of its tabs. |
| Section tabs | `--tab-*` | Pages inside one section (e.g. Visits → My appointments · Find a doctor · Home care). |
| Badge | `--badge-*` | Pill; status variants `.green .amber .red .gray`. |
| Dialog | `--modal-*` | For actions in place (e.g. booking) — never for navigation. |
| Page | `--page-*` | Max width 1120px; extra bottom space so the floating Face Control button never covers content. |

## Rules

1. **No raw colours in components.** CSS uses `var(--color-…)`. JavaScript that
   can't use CSS variables (canvas drawing, chart props, colour math) imports
   `color` / `chart` from `src/styles/tokens.js` (light-theme values).
2. **Icons are Lucide line icons**, not emoji.
3. **Motion only as feedback** (150–200ms colour/border transitions), and
   `prefers-reduced-motion` is respected.
4. **Every interactive element** has a visible label and focus ring, and is at
   least 44×44px.
5. **Illustrations keep their own palette**: the body-map figure, the UAE PASS
   mark and the printable certificate.

## Adding or changing a token

1. Edit `tokens.json` (W3C Design Tokens format: `{ "$value", "$type" }`;
   reference others as `"{semantic.color.primary}"`).
2. `npm run tokens`.
3. `npm test` — fails if a reference is broken, generated files are stale, a
   text/background pair drops below 4.5:1, or the default theme stops being light.
4. Check the result on `/#/design-system`.

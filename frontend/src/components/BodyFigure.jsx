import HOTSPOTS from "../data/bodyHotspots.json";

// Interactive figure for the Body Map — illustrated male and female figures
// (front/back) with clickable region hotspots, color-coded by the latest
// reported intensity.

export const FRONT_REGIONS = [
  { region: "Head", cx: 110, cy: 25 },
  { region: "Right Eye", cx: 104, cy: 31 },
  { region: "Left Eye", cx: 116, cy: 31 },
  { region: "Nose", cx: 110, cy: 38 },
  { region: "Mouth", cx: 110, cy: 45 },
  { region: "Throat", cx: 110, cy: 58 },
  { region: "Neck", cx: 110, cy: 68 },
  { region: "Right Shoulder", cx: 78, cy: 87 },
  { region: "Left Shoulder", cx: 142, cy: 87 },
  { region: "Chest", cx: 101, cy: 104 },
  { region: "Heart", cx: 122, cy: 114 },
  { region: "Right Arm", cx: 61, cy: 122 },
  { region: "Left Arm", cx: 159, cy: 122 },
  { region: "Right Ribs", cx: 99, cy: 129 },
  { region: "Left Ribs", cx: 121, cy: 129 },
  { region: "Stomach", cx: 110, cy: 140 },
  { region: "Abdomen", cx: 110, cy: 158 },
  { region: "Right Elbow", cx: 55, cy: 155 },
  { region: "Left Elbow", cx: 165, cy: 155 },
  { region: "Lower Abdomen", cx: 110, cy: 178 },
  { region: "Right Forearm", cx: 50, cy: 186 },
  { region: "Left Forearm", cx: 170, cy: 186 },
  { region: "Right Hip", cx: 92, cy: 205 },
  { region: "Left Hip", cx: 128, cy: 205 },
  { region: "Pelvis", cx: 110, cy: 200 },
  { region: "Groin", cx: 110, cy: 222 },
  { region: "Right Wrist", cx: 45, cy: 216 },
  { region: "Left Wrist", cx: 175, cy: 216 },
  { region: "Right Hand", cx: 44, cy: 238 },
  { region: "Left Hand", cx: 176, cy: 238 },
  { region: "Right Fingers", cx: 42, cy: 254 },
  { region: "Left Fingers", cx: 178, cy: 254 },
  { region: "Right Thigh", cx: 97, cy: 265 },
  { region: "Left Thigh", cx: 123, cy: 265 },
  { region: "Right Knee", cx: 98, cy: 310 },
  { region: "Left Knee", cx: 122, cy: 310 },
  { region: "Right Shin", cx: 100, cy: 350 },
  { region: "Left Shin", cx: 120, cy: 350 },
  { region: "Right Ankle", cx: 100, cy: 386 },
  { region: "Left Ankle", cx: 120, cy: 386 },
  { region: "Right Foot", cx: 93, cy: 406 },
  { region: "Left Foot", cx: 127, cy: 406 },
  { region: "Right Toes", cx: 88, cy: 418 },
  { region: "Left Toes", cx: 132, cy: 418 },
  { region: "Chin", cx: 110, cy: 50 },
  { region: "Right Ear", cx: 100, cy: 30 },
  { region: "Left Ear", cx: 120, cy: 30 },
  { region: "Right Collarbone", cx: 96, cy: 80 },
  { region: "Left Collarbone", cx: 124, cy: 80 },
  { region: "Sternum", cx: 110, cy: 93 },
  { region: "Navel", cx: 110, cy: 150 },
];

export const BACK_REGIONS = [
  { region: "Head", cx: 110, cy: 28 },
  { region: "Neck", cx: 110, cy: 64 },
  { region: "Left Shoulder", cx: 78, cy: 87 },
  { region: "Right Shoulder", cx: 142, cy: 87 },
  { region: "Upper Back", cx: 110, cy: 100 },
  { region: "Left Shoulder Blade", cx: 96, cy: 106 },
  { region: "Right Shoulder Blade", cx: 124, cy: 106 },
  { region: "Left Arm", cx: 61, cy: 122 },
  { region: "Right Arm", cx: 159, cy: 122 },
  { region: "Mid Back", cx: 110, cy: 140 },
  { region: "Spine", cx: 110, cy: 162 },
  { region: "Left Elbow", cx: 56, cy: 155 },
  { region: "Right Elbow", cx: 164, cy: 155 },
  { region: "Lower Back", cx: 110, cy: 184 },
  { region: "Left Forearm", cx: 51, cy: 186 },
  { region: "Right Forearm", cx: 169, cy: 186 },
  { region: "Left Wrist", cx: 49, cy: 214 },
  { region: "Right Wrist", cx: 171, cy: 214 },
  { region: "Left Hip", cx: 92, cy: 210 },
  { region: "Right Hip", cx: 128, cy: 210 },
  { region: "Sacrum", cx: 110, cy: 202 },
  { region: "Left Glute", cx: 99, cy: 232 },
  { region: "Right Glute", cx: 121, cy: 232 },
  { region: "Left Hand", cx: 46, cy: 238 },
  { region: "Right Hand", cx: 174, cy: 238 },
  { region: "Left Thigh", cx: 97, cy: 272 },
  { region: "Right Thigh", cx: 123, cy: 272 },
  { region: "Left Calf", cx: 99, cy: 342 },
  { region: "Right Calf", cx: 121, cy: 342 },
  { region: "Left Ankle", cx: 99, cy: 384 },
  { region: "Right Ankle", cx: 121, cy: 384 },
  { region: "Left Heel", cx: 99, cy: 402 },
  { region: "Right Heel", cx: 121, cy: 402 },
  { region: "Base of Skull", cx: 110, cy: 46 },
  { region: "Left Flank", cx: 95, cy: 150 },
  { region: "Right Flank", cx: 125, cy: 150 },
  { region: "Coccyx", cx: 110, cy: 216 },
  { region: "Left Hamstring", cx: 99, cy: 302 },
  { region: "Right Hamstring", cx: 121, cy: 302 },
  { region: "Left Knee", cx: 99, cy: 318 },
  { region: "Right Knee", cx: 121, cy: 318 },
];

// Medical color scale: green / yellow / orange / red / purple(chronic-severe)
export function intensityColor(v) {
  if (v == null) return null;
  if (v === 0) return "#22c55e";
  if (v <= 3) return "#eab308";
  if (v <= 6) return "#f97316";
  if (v <= 8) return "#ef4444";
  return "#7c3aed";
}

// Illustrated figures (generated for Sanadi AI) — width/height ratio of each cut-out.
const FIGURE_RATIO = { "female-front": 0.363, "female-back": 0.364, "male-front": 0.384, "male-back": 0.354 };
const figureSrc = (sex, side) => `${import.meta.env.BASE_URL}body/${sex}-${side}.webp`;

// The illustrated figures have friendlier proportions (a larger head) than the
// original vector silhouette, so tap points are remapped onto them:
// vertical: piecewise-linear through head-top, chin, shoulders, feet;
// horizontal: upper arms and elbows pulled slightly toward the body.
const Y_KNOTS = { front: [[12, 12], [52, 72], [87, 90], [411, 411]], back: [[12, 12], [52, 66], [87, 90], [411, 411]] };
function mapY(y, side) {
  const k = Y_KNOTS[side];
  for (let i = 1; i < k.length; i++) {
    if (y <= k[i][0]) {
      const [x0, y0] = k[i - 1], [x1, y1] = k[i];
      return y0 + ((y - x0) / (x1 - x0)) * (y1 - y0);
    }
  }
  return y;
}
export function placeOnFigure(cx, cy, side) {
  const x = cy > 100 && cy < 200 && Math.abs(cx - 110) > 35 ? 110 + (cx - 110) * 0.9 : cx;
  return { x, y: mapY(cy, side) };
}

export default function BodyFigure({ side = "front", sex = "female", latest = {}, selected, onSelect }) {
  const regions = side === "front" ? FRONT_REGIONS : BACK_REGIONS;
  const key = `${sex}-${side}`;
  const figH = 399;
  const figW = figH * (FIGURE_RATIO[key] || 0.36);

  return (
    <svg viewBox="0 0 220 425" className="body-figure" role="group" aria-label={`Body map, ${sex} figure, ${side} view`}>
      <defs>
        <filter id="bm-glow" x="-80%" y="-80%" width="260%" height="260%">
          <feGaussianBlur stdDeviation="5" />
        </filter>
      </defs>

      <ellipse cx="110" cy="414" rx="52" ry="6" className="bm-ground" />
      <image
        className="bm-figure"
        href={figureSrc(sex, side)}
        x={110 - figW / 2}
        y={12}
        width={figW}
        height={figH}
        preserveAspectRatio="xMidYMid meet"
        style={{ pointerEvents: "none" }}
      />

      {regions.map(({ region, cx: rx, cy: ry }) => {
        // Measured positions keep every dot inside the figure (scripts/body-hotspots.py).
        const fixed = HOTSPOTS[key]?.[region];
        const { x: cx, y: cy } = fixed ? { x: fixed[0], y: fixed[1] } : placeOnFigure(rx, ry, side);
        const entry = latest[region];
        const color = entry ? intensityColor(entry.intensity) : null;
        const isSel = selected === region;
        const severe = entry && entry.intensity >= 7;
        return (
          <g
            key={region}
            className={`bm-hotspot${entry ? " has-entry" : ""}`}
            onClick={() => onSelect?.(region)}
            role="button"
            tabIndex={0}
            aria-label={`${region}${entry ? `, pain ${entry.intensity} out of 10` : ", tap to assess"}`}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect?.(region); } }}
          >
            <title>{region}{entry ? ` — ${entry.intensity}/10` : ""}</title>
            {/* Invisible hit target keeps small dots easy to tap despite the dense layout. */}
            <circle cx={cx} cy={cy} r="9" fill="transparent" />
            {entry && <circle cx={cx} cy={cy} r={severe ? 16 : 12} fill={color} opacity="0.35" filter="url(#bm-glow)" className={severe ? "bm-pulse" : undefined} />}
            {isSel && <circle cx={cx} cy={cy} r="13" fill="var(--color-primary)" opacity="0.28" filter="url(#bm-glow)" className="bm-sel-glow" />}
            {isSel && <circle cx={cx} cy={cy} r="9.5" fill="none" stroke="var(--color-primary)" strokeWidth="2.2" />}
            <circle
              className="bm-dot"
              cx={cx}
              cy={cy}
              r={entry ? 5.5 : 3.6}
              fill={color || "#ffffff"}
              stroke={color ? "#ffffff" : "var(--color-primary)"}
              strokeWidth={entry ? 1.4 : 1.3}
              opacity={entry ? 1 : 0.85}
            />
          </g>
        );
      })}
    </svg>
  );
}

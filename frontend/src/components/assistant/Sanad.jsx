// "Sanad" — Sanadi AI's little assistant character (original design).
// A round teal companion with big eyes, rosy cheeks and a heart sprout.
// mood: "idle" (gentle bob + blink), "wave" (greeting), "thinking" (looks up, dots).
// Colours come from the design tokens so it fits both themes.
export default function Sanad({ size = 64, mood = "idle", title }) {
  const thinking = mood === "thinking";
  return (
    <svg
      className={`sanad sanad-${mood}`}
      width={size}
      height={size}
      viewBox="0 0 120 120"
      role={title ? "img" : undefined}
      aria-hidden={title ? undefined : "true"}
      aria-label={title}
    >
      {/* soft ground shadow */}
      <ellipse className="sanad-shadow" cx="60" cy="112" rx="26" ry="5" fill="var(--color-foreground)" opacity=".12" />
      <g className="sanad-body">
        {/* heart sprout */}
        <path d="M60 30 C60 22 58 17 54 13" stroke="var(--color-success)" strokeWidth="4" strokeLinecap="round" fill="none" />
        <path className="sanad-heart" d="M54 12 c-3.5-6 -12-3 -9 3.5 c1.6 3.4 6 6 9 8 c3-2 7.4-4.6 9-8 c3-6.5 -5.5-9.5 -9-3.5z" fill="var(--color-danger)" />
        {/* body */}
        <path d="M60 30 C88 30 102 52 102 76 C102 98 84 108 60 108 C36 108 18 98 18 76 C18 52 32 30 60 30 Z" fill="var(--color-primary)" />
        {/* belly / face patch */}
        <path d="M60 44 C80 44 90 58 90 74 C90 92 77 100 60 100 C43 100 30 92 30 74 C30 58 40 44 60 44 Z" fill="var(--primitive-color-cyan-50)" />
        {/* little arms */}
        <path className="sanad-arm-left" d="M22 76 C12 74 8 66 11 60" stroke="var(--color-primary)" strokeWidth="9" strokeLinecap="round" fill="none" />
        <path className="sanad-arm-right" d="M98 76 C108 72 112 64 110 56" stroke="var(--color-primary)" strokeWidth="9" strokeLinecap="round" fill="none" />
        {/* eyes */}
        <g className="sanad-eyes" transform={thinking ? "translate(0 -3)" : undefined}>
          <ellipse cx="47" cy="68" rx="7" ry="8.5" fill="#12303b" />
          <ellipse cx="73" cy="68" rx="7" ry="8.5" fill="#12303b" />
          <circle cx="49.5" cy="64.5" r="2.6" fill="#ffffff" />
          <circle cx="75.5" cy="64.5" r="2.6" fill="#ffffff" />
        </g>
        {/* cheeks */}
        <ellipse cx="38" cy="80" rx="6" ry="3.6" fill="#f9a8b8" opacity=".85" />
        <ellipse cx="82" cy="80" rx="6" ry="3.6" fill="#f9a8b8" opacity=".85" />
        {/* mouth */}
        {thinking
          ? <circle cx="60" cy="84" r="3" fill="#12303b" />
          : <path d="M53 81 Q60 88 67 81" stroke="#12303b" strokeWidth="3" strokeLinecap="round" fill="none" />}
      </g>
      {thinking && (
        <g className="sanad-dots" fill="var(--color-accent)">
          <circle cx="92" cy="26" r="4" />
          <circle cx="102" cy="16" r="3" />
          <circle cx="110" cy="8" r="2" />
        </g>
      )}
    </svg>
  );
}

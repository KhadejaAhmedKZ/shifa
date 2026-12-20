import { useAccessibility } from "../context/AccessibilityContext.jsx";
import Glyph from "./Glyph.jsx";

export default function AccessibilityBar() {
  const { settings, toggle } = useAccessibility();
  return (
    <div className="a11y-bar" role="group" aria-label="Accessibility options">
      <button
        className={settings.largeText ? "on" : ""}
        onClick={() => toggle("largeText")}
        title="Large text"
        aria-pressed={settings.largeText}
      >
        A+
      </button>
      <button
        className={settings.highContrast ? "on" : ""}
        onClick={() => toggle("highContrast")}
        title="High contrast"
        aria-pressed={settings.highContrast}
      >
        <Glyph name="contrast" />
      </button>
      <button
        className={settings.voiceEnabled ? "on" : ""}
        onClick={() => toggle("voiceEnabled")}
        title="Read replies aloud"
        aria-pressed={settings.voiceEnabled}
      >
        <Glyph name="volume" />
      </button>
      <button
        className={settings.faceControl ? "on" : ""}
        onClick={() => toggle("faceControl")}
        title={settings.faceControl ? "Turn off face control" : "Hands-free face control (head + blink)"}
        aria-pressed={settings.faceControl}
      >
        <Glyph name="eye" />
      </button>
      <button
        className={settings.screenReader ? "on" : ""}
        onClick={() => toggle("screenReader")}
        title="Screen reader (speak the page aloud)"
        aria-pressed={settings.screenReader}
      >
        <Glyph name="megaphone" />
      </button>
    </div>
  );
}

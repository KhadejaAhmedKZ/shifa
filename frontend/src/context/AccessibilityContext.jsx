import { speechLang } from "../i18n/translator.js";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

const AccessibilityContext = createContext(null);

const DEFAULTS = {
  largeText: false,
  highContrast: false,
  voiceEnabled: false, // auto text-to-speech of assistant replies
  faceControl: false, // hands-free head-cursor + blink-to-click
  screenReader: false, // speak page + whatever the user focuses/points at
};

export function AccessibilityProvider({ children }) {
  const [settings, setSettings] = useState(() => {
    try {
      const raw = localStorage.getItem("shifa_a11y");
      return raw ? { ...DEFAULTS, ...JSON.parse(raw) } : DEFAULTS;
    } catch {
      return DEFAULTS;
    }
  });

  // Reflect settings on <body> so global CSS can respond.
  useEffect(() => {
    document.body.classList.toggle("a11y-large-text", settings.largeText);
    document.body.classList.toggle("a11y-high-contrast", settings.highContrast);
    localStorage.setItem("shifa_a11y", JSON.stringify(settings));
  }, [settings]);

  // Stable identities: consumers key effects/cleanups on these (e.g. the
  // breathing exercise cancels speech on `stopSpeaking` change), so they must
  // not be recreated whenever a setting toggles.
  const toggle = useCallback((key) => setSettings((s) => ({ ...s, [key]: !s[key] })), []);

  const speak = useCallback((text) => {
    if (!("speechSynthesis" in window) || !text) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = speechLang(document.documentElement.lang || "en");
    utter.rate = 0.98;
    window.speechSynthesis.speak(utter);
  }, []);

  const stopSpeaking = useCallback(() => window.speechSynthesis?.cancel(), []);

  // Immediate spoken confirmation when the read-aloud toggle flips — otherwise it
  // only affects future chat replies and feels dead when clicked.
  const prevVoiceRef = useRef(settings.voiceEnabled);
  useEffect(() => {
    if (prevVoiceRef.current === settings.voiceEnabled) return;
    prevVoiceRef.current = settings.voiceEnabled;
    speak(
      settings.voiceEnabled
        ? "Voice replies on. I'll read AI answers out loud."
        : "Voice replies off."
    );
  }, [settings.voiceEnabled, speak]);

  const value = useMemo(
    () => ({ settings, toggle, speak, stopSpeaking }),
    [settings, toggle, speak, stopSpeaking]
  );

  return (
    <AccessibilityContext.Provider value={value}>
      {children}
    </AccessibilityContext.Provider>
  );
}

export const useAccessibility = () => useContext(AccessibilityContext);

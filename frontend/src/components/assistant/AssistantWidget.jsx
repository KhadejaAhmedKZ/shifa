import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { X, Maximize2 } from "lucide-react";
import { useAuth } from "../../context/AuthContext.jsx";
import ChatPanel from "./ChatPanel.jsx";
import Sanad from "./Sanad.jsx";

export const OPEN_ASSISTANT = "sanadi:open-assistant";
/** Open the floating assistant from anywhere (top bar button, Home, …). */
export const openAssistant = () => window.dispatchEvent(new Event(OPEN_ASSISTANT));

const GREETED_KEY = "sanadi_assistant_greeted";

/**
 * Sanad, the small AI helper in the corner. Tap to chat; the conversation
 * stays while you move between pages. Hidden on the full-screen chat page.
 */
export default function AssistantWidget() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false); // keep the chat alive after first open
  const [busy, setBusy] = useState(false);
  const [greeting, setGreeting] = useState(false);
  const panelRef = useRef(null);
  const launcherRef = useRef(null);
  const firstName = user?.name?.split(" ")[0] || "";
  const isProvider = user?.role === "provider";

  // Say hi once per visit, a moment after the page loads.
  useEffect(() => {
    let seen = false;
    try { seen = sessionStorage.getItem(GREETED_KEY) === "1"; } catch { /* ignore */ }
    if (seen) return;
    // Mark as greeted only when the bubble really shows (dev mode runs effects twice).
    const show = setTimeout(() => {
      setGreeting(true);
      try { sessionStorage.setItem(GREETED_KEY, "1"); } catch { /* ignore */ }
    }, 1200);
    const hide = setTimeout(() => setGreeting(false), 10000);
    return () => { clearTimeout(show); clearTimeout(hide); };
  }, []);

  useEffect(() => {
    const onOpen = () => { setMounted(true); setOpen(true); setGreeting(false); };
    window.addEventListener(OPEN_ASSISTANT, onOpen);
    return () => window.removeEventListener(OPEN_ASSISTANT, onOpen);
  }, []);

  // While the chat is open, other floating buttons (Face Control) step aside.
  useEffect(() => {
    document.body.classList.toggle("assistant-open", open);
    return () => document.body.classList.remove("assistant-open");
  }, [open]);

  // Esc closes; focus the message box when opening, return focus to Sanad when closing.
  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => panelRef.current?.querySelector("textarea")?.focus(), 250);
    const onKey = (e) => { if (e.key === "Escape") { setOpen(false); launcherRef.current?.focus(); } };
    window.addEventListener("keydown", onKey);
    return () => { clearTimeout(t); window.removeEventListener("keydown", onKey); };
  }, [open]);

  if (!user || pathname === "/chat") return null;

  const toggle = () => { setMounted(true); setOpen((o) => !o); setGreeting(false); };

  return (
    <div className="assistant" data-open={open ? "true" : "false"}>
      {mounted && (
        <section
          ref={panelRef}
          className="assistant-panel"
          role="dialog"
          aria-label="Chat with Sanad"
          hidden={!open}
        >
          <header className="assistant-head">
            <Sanad size={38} mood={busy ? "thinking" : "idle"} />
            <div className="assistant-title">
              <strong>Sanad</strong>
              <span className="muted">{busy ? "Thinking…" : isProvider ? "Your clinical copilot" : "Your AI helper"}</span>
            </div>
            <Link to="/chat" className="btn ghost icon sm" aria-label="Open full screen" title="Open full screen" onClick={() => setOpen(false)}>
              <Maximize2 size={16} aria-hidden="true" />
            </Link>
            <button className="btn ghost icon sm" aria-label="Close chat" onClick={() => { setOpen(false); launcherRef.current?.focus(); }}>
              <X size={18} aria-hidden="true" />
            </button>
          </header>
          <ChatPanel compact onBusy={setBusy} />
        </section>
      )}

      <AnimatePresence>
        {greeting && !open && (
          <motion.div
            className="assistant-bubble"
            initial={{ opacity: 0, y: 8, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6 }}
            transition={{ duration: 0.2 }}
            role="status"
          >
            <button className="assistant-bubble-close" aria-label="Dismiss" onClick={() => setGreeting(false)}>×</button>
            <span>Hi{firstName ? ` ${firstName}` : ""}! I'm Sanad. Ask me anything about your health.</span>
          </motion.div>
        )}
      </AnimatePresence>

      <button
        ref={launcherRef}
        className="assistant-launcher"
        onClick={toggle}
        aria-expanded={open}
        aria-label={open ? "Close Sanad, your AI helper" : "Ask Sanad, your AI helper"}
        title="Ask Sanad"
      >
        {open ? <X size={26} aria-hidden="true" /> : <Sanad size={62} mood={busy ? "thinking" : "idle"} />}
      </button>
    </div>
  );
}

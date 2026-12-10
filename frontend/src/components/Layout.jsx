import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import Sidebar from "./Sidebar.jsx";
import TopBar from "./TopBar.jsx";
import ErrorBoundary from "./ErrorBoundary.jsx";
import SectionTabs from "./SectionTabs.jsx";
import AssistantWidget from "./assistant/AssistantWidget.jsx";
import { useLang } from "../context/LanguageContext.jsx";

const SELF_LANG_PAGES = new Set(["/check-in", "/check-in/about", "/exercise"]);

export default function Layout() {
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("shifa_sidebar_collapsed") === "1"; } catch { return false; }
  });
  const location = useLocation();
  const [lang] = useLang();

  useEffect(() => {
    try { localStorage.setItem("shifa_sidebar_collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  return (
    <div className={"app-shell" + (collapsed ? " sidebar-collapsed" : "")}>
      {/* HashRouter owns the URL hash, so the skip link moves focus itself instead of
          changing the hash (which would navigate to a "main-content" page). */}
      <a
        className="skip-link"
        href="#main-content"
        onClick={(e) => { e.preventDefault(); document.getElementById("main-content")?.focus(); }}
      >
        Skip to main content
      </a>
      {open && <div className="scrim" onClick={() => setOpen(false)} />}
      <Sidebar
        open={open}
        onNavigate={() => setOpen(false)}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
      />
      <div className="main">
        <TopBar onMenu={() => setOpen((o) => !o)} />
        <main className="content" id="main-content" tabIndex={-1}>
          <SectionTabs />
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.22, ease: "easeOut" }}
            >
              {/* Redraw the page when the language changes so dates and other formatted
                  values follow it. Pages that already react to the language themselves
                  (and hold in-progress camera sessions) are not remounted. */}
              <ErrorBoundary key={location.pathname + (SELF_LANG_PAGES.has(location.pathname) ? "" : `:${lang}`)}>
                <Outlet />
              </ErrorBoundary>
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
      <AssistantWidget />
    </div>
  );
}

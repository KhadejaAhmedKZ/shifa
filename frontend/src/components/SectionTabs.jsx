import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { sectionFor } from "../nav.js";

/**
 * The pages inside the current section, as tabs at the top of the page
 * (e.g. Visits → My appointments · Find a doctor · Home care). Real links, so
 * they work with keyboard, middle-click and the back button.
 */
export default function SectionTabs() {
  const { pathname } = useLocation();
  const { user } = useAuth();
  const section = user?.role === "patient" ? sectionFor(pathname) : null;
  if (!section) return null;
  return (
    <nav className="section-tabs" aria-label={section.label}>
      {section.tabs.map((t) => (
        <NavLink key={t.to} to={t.to} end className={({ isActive }) => "section-tab" + (isActive ? " active" : "")}>
          {t.label}
        </NavLink>
      ))}
    </nav>
  );
}

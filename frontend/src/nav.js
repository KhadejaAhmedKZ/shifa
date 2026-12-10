// Single source of truth for navigation — used by the Sidebar, the section tabs
// at the top of each page, and the TopBar quick-search.
//
// Design rule: the sidebar shows a few clear destinations. Pages that belong
// together (e.g. "My appointments" and "Find a doctor") are tabs inside one
// section instead of separate sidebar entries, so every click lands where you
// expect and nothing sends you somewhere unrelated.
import {
  Home,
  MessageCircleMore,
  ShieldAlert,
  Lock,
  ClipboardList,
  CalendarDays,
  Pill,
  GraduationCap,
  BarChart3,
  HeartPulse,
  Users,
  Stethoscope,
  Accessibility,
  Bell,
  BookOpen,
  Truck,
  HeartHandshake,
  ScanFace,
  Dumbbell,
  Sparkles,
  PersonStanding,
  LibraryBig,
} from "lucide-react";

// Sections: one sidebar entry each; `tabs` are the pages inside the section.
export const SECTIONS = {
  checkin: {
    to: "/check-in", icon: ScanFace, label: "Daily Check-in",
    tabs: [
      { to: "/check-in", label: "Check-in" },
      { to: "/check-in/about", label: "How it works" },
    ],
  },
  exercise: {
    to: "/exercise", icon: Dumbbell, label: "Exercise",
    tabs: [
      { to: "/exercise", label: "Camera coach" },
      { to: "/care/rehabilitation", label: "VR rehab" },
    ],
  },
  visits: {
    to: "/appointments", icon: CalendarDays, label: "Visits",
    tabs: [
      { to: "/appointments", label: "My appointments" },
      { to: "/find-care", label: "Find a doctor" },
      { to: "/home-care", label: "Home care" },
    ],
  },
  health: {
    to: "/dashboard", icon: ClipboardList, label: "My Health",
    tabs: [
      { to: "/dashboard", label: "Overview" },
      { to: "/labs", label: "Lab results" },
      { to: "/meals", label: "Meals" },
      { to: "/analytics", label: "Trends" },
    ],
  },
};

const S = SECTIONS;
const section = (s) => ({ to: s.to, icon: s.icon, label: s.label, match: s.tabs.map((t) => t.to) });

export const NAV = {
  patient: [
    {
      label: "Main",
      items: [
        { to: "/", icon: Home, label: "Home", end: true },
        { to: "/coordinator", icon: Sparkles, label: "Care Coordinator" },
        { to: "/body-map", icon: PersonStanding, label: "Body Map" },
        section(S.checkin),
        section(S.exercise),
        section(S.visits),
        { to: "/medications", icon: Pill, label: "Medicines" },
        { to: "/deliveries", icon: Truck, label: "Delivery" },
        section(S.health),
      ],
    },
    {
      label: "More",
      items: [
        { to: "/monitoring", icon: ShieldAlert, label: "Safety Monitor" },
        { to: "/care", icon: HeartPulse, label: "Specialized Care", matchPrefix: "/care/", exclude: ["/care/rehabilitation"] },
        { to: "/library", icon: LibraryBig, label: "Health Library" },
        { to: "/learn", icon: GraduationCap, label: "Learning Hub" },
      ],
    },
  ],
  caregiver: [
    {
      label: "Main",
      items: [
        { to: "/caregiver", icon: Users, label: "Overview", end: true },
        { to: "/caregiver/alerts", icon: Bell, label: "Safety Alerts" },
        { to: "/caregiver/understand", icon: BookOpen, label: "Understand" },
        { to: "/caregiver/calendar", icon: CalendarDays, label: "Calendar & Routine" },
      ],
    },
    {
      label: "Services",
      items: [
        { to: "/home-care", icon: HeartHandshake, label: "Book Home Care" },
        { to: "/deliveries", icon: Truck, label: "Medication Delivery" },
        { to: "/library", icon: LibraryBig, label: "Health Library" },
        { to: "/learn", icon: GraduationCap, label: "Learning Hub" },
      ],
    },
  ],
  provider: [
    {
      label: "Main",
      items: [
        { to: "/provider", icon: Stethoscope, label: "Patients", end: true },
        { to: "/provider/queue", icon: CalendarDays, label: "Appointment Queue" },
        { to: "/provider/escalations", icon: ShieldAlert, label: "Urgent Reviews" },
        { to: "/provider/analytics", icon: BarChart3, label: "Population Analytics" },
        { to: "/chat", icon: MessageCircleMore, label: "Clinical Copilot" },
        { to: "/library", icon: LibraryBig, label: "Health Library" },
        { to: "/learn", icon: GraduationCap, label: "Learning Hub" },
      ],
    },
  ],
};

export { Accessibility as AccessibilityIcon };

/** Is this sidebar item the one the user is currently inside? */
export function isItemActive(item, pathname) {
  if (item.end) return pathname === item.to;
  if (item.match?.includes(pathname)) return true;
  if (item.matchPrefix && pathname.startsWith(item.matchPrefix) && !item.exclude?.includes(pathname)) return true;
  return pathname === item.to;
}

/** Tabs to show at the top of the current page (patients only), or null. */
export function sectionFor(pathname) {
  return Object.values(SECTIONS).find((s) => s.tabs.some((t) => t.to === pathname)) || null;
}

/** Flat list for the top-bar search: every reachable page, including tabs. */
export function flatNav(role) {
  const groups = NAV[role] || NAV.patient;
  const items = groups.flatMap((g) => g.items.map(({ to, icon, label }) => ({ to, icon, label })));
  if (role === "patient" || !role) {
    for (const s of Object.values(SECTIONS)) {
      for (const t of s.tabs) if (!items.some((i) => i.to === t.to)) items.push({ to: t.to, icon: s.icon, label: `${s.label} · ${t.label}` });
    }
  }
  items.push({ to: "/accessibility", icon: Accessibility, label: "Accessibility" });
  if (!items.some((i) => i.to === "/chat")) items.push({ to: "/chat", icon: MessageCircleMore, label: "AI chat (full screen)" });
  items.push({ to: "/privacy", icon: Lock, label: "Security & Privacy" });
  items.push({ to: "/design-system", icon: Accessibility, label: "Design system (style guide)" });
  return items;
}

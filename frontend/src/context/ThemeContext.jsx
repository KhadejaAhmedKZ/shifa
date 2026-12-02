import { createContext, useContext, useEffect, useState } from "react";

const ThemeContext = createContext(null);

// Light is the default for everyone, whatever their computer's setting.
// Dark mode only applies when the person chooses it with the moon button;
// that choice is remembered under a new key, so the old automatic "dark"
// saved by earlier versions no longer sticks.
const THEME_KEY = "sanadi_theme";

function getInitialTheme() {
  try {
    if (localStorage.getItem(THEME_KEY) === "dark") return "dark";
  } catch { /* ignore */ }
  return "light";
}

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(getInitialTheme);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  // Only an explicit choice is saved.
  const choose = (next) => {
    setTheme(next);
    try {
      if (next === "dark") localStorage.setItem(THEME_KEY, "dark");
      else localStorage.removeItem(THEME_KEY);
      localStorage.removeItem("shifa_theme");
    } catch { /* ignore */ }
  };
  const toggle = () => choose(theme === "dark" ? "light" : "dark");

  return (
    <ThemeContext.Provider value={{ theme, setTheme: choose, toggle, isDark: theme === "dark" }}>
      {children}
    </ThemeContext.Provider>
  );
}

export const useTheme = () => useContext(ThemeContext);

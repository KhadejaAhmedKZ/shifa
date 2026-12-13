import React from "react";
import ReactDOM from "react-dom/client";
import { HashRouter } from "react-router-dom";
import App from "./App.jsx";
import FaceControl from "./components/FaceControl.jsx";
import SpeechAnnouncer from "./components/SpeechAnnouncer.jsx";
import OfflineNotice from "./components/OfflineNotice.jsx";
import { AuthProvider } from "./context/AuthContext.jsx";
import { AccessibilityProvider } from "./context/AccessibilityContext.jsx";
import { ThemeProvider } from "./context/ThemeContext.jsx";
import { ToastProvider } from "./context/ToastContext.jsx";
import { LanguageProvider } from "./context/LanguageContext.jsx";
import { wakeServer } from "./api/client.js";
import "./styles/tokens.css";
import "./styles/theme.css";
import "./styles/layout.css";
import "./styles/components.css";
import "./styles/pages.css";
import "./styles/facecontrol.css";
import "./styles/minimal.css";

wakeServer();

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ThemeProvider>
      <HashRouter>
        <AuthProvider>
          <AccessibilityProvider>
            <LanguageProvider>
            <ToastProvider>
              <OfflineNotice />
              <App />
              <FaceControl />
              <SpeechAnnouncer />
            </ToastProvider>
            </LanguageProvider>
          </AccessibilityProvider>
        </AuthProvider>
      </HashRouter>
    </ThemeProvider>
  </React.StrictMode>
);

// Installable app + opens offline (production build only).
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`).catch(() => {});
  });
}

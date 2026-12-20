import { useEffect, useState } from "react";
import Glyph from "./Glyph.jsx";

export default function OfflineNotice() {
  const [online, setOnline] = useState(navigator.onLine);

  useEffect(() => {
    const goOnline = () => setOnline(true);
    const goOffline = () => setOnline(false);
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
    };
  }, []);

  if (online) return null;

  return (
    <div className="offline-banner">
      <Glyph name="offline" /> You're offline — some features (AI chat, live data) won't work until your connection returns.
    </div>
  );
}

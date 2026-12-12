import { useState } from "react";
import { Download, Trash2, Loader2 } from "lucide-react";
import { api } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";
import { useToast } from "../context/ToastContext.jsx";

// Item 22: "download my data" and "delete my account and all my data".
export default function DataControls() {
  const { user, logout } = useAuth();
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const [asking, setAsking] = useState(false);
  const [password, setPassword] = useState("");
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");

  if (!user || user.role === "provider") return null;

  async function download() {
    setBusy("download");
    try {
      const data = await api.myData();
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = Object.assign(document.createElement("a"), { href: url, download: "sanadi-my-data.json" });
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      toast.success("Your data was downloaded");
    } catch (err) {
      toast.error(err.message || "Could not download your data");
    } finally {
      setBusy("");
    }
  }

  async function remove(e) {
    e.preventDefault();
    setError("");
    setBusy("delete");
    try {
      await api.deleteAccount(password);
      logout("Your account and data were deleted.");
    } catch (err) {
      setError(err.message || "Could not delete your account");
      setBusy("");
    }
  }

  return (
    <section className="card data-controls" aria-label="Your data">
      <h2 className="card-title"><Download size={18} aria-hidden="true" /> Your data</h2>
      <p className="muted">Download a copy of everything Sanadi stores about you, in a file you can keep.</p>
      <button className="btn" onClick={download} disabled={busy === "download"}>
        {busy === "download" ? <Loader2 size={16} className="spin" aria-hidden="true" /> : <Download size={16} aria-hidden="true" />}
        Download my data
      </button>

      <div className="danger-zone">
        <h3><Trash2 size={16} aria-hidden="true" /> Delete my account and all my data</h3>
        <p className="muted">
          {user.role === "patient"
            ? "This removes your profile, medicines, visits, symptoms, readings, chats and carer links. It cannot be undone."
            : "This removes your links to patients, your messages and sign-in details, and closes your account. It cannot be undone."}
        </p>
        {!asking ? (
          <button className="btn danger" onClick={() => setAsking(true)}>Delete my account…</button>
        ) : (
          <form onSubmit={remove}>
            <label className="field">
              <span>Your password</span>
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
            </label>
            <label className="field">
              <span>Type DELETE to confirm</span>
              <input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" required />
            </label>
            {error && <p className="error" role="alert">{error}</p>}
            <div className="row gap">
              <button className="btn danger" disabled={busy === "delete" || typed.trim().toUpperCase() !== "DELETE" || !password}>
                {busy === "delete" ? "Deleting…" : "Delete everything"}
              </button>
              <button type="button" className="btn ghost" onClick={() => { setAsking(false); setPassword(""); setTyped(""); setError(""); }}>Cancel</button>
            </div>
          </form>
        )}
      </div>
    </section>
  );
}

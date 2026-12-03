import { useEffect, useState } from "react";
import { api } from "../api/client";
import { HOUR_MARKS, sessionState } from "../session";

function SessionClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 15_000);
    return () => window.clearInterval(id);
  }, []);
  const s = sessionState(now);
  return (
    <section className="login-clock" aria-label="India time and trading hours">
      <p className="login-date">{s.date}, India time</p>
      <p className="login-time">{s.time}</p>
      <div
        className={`session-bar ${s.phase}`}
        role="img"
        aria-label={`Trading day 09:15 to 15:30. ${s.text}`}
      >
        <div className="session-fill" style={{ width: `${s.frac * 100}%` }} />
        {s.phase === "trading" && <div className="session-now" style={{ left: `${s.frac * 100}%` }} />}
        {HOUR_MARKS.map((m) => (
          <span key={m.label} className="session-mark" style={{ left: `${m.at * 100}%` }}>
            {m.label}
          </span>
        ))}
      </div>
      <div className="session-ends">
        <span>09:15</span>
        <span>15:30</span>
      </div>
      <p className="login-status">{s.text}</p>
    </section>
  );
}

export function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/login", { body: { password } });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed. Check the password and try again.");
    } finally {
      setBusy(false);
    }
  };
  return (
    <main className="login">
      <SessionClock />
      <form className="login-form" onSubmit={(e) => void submit(e)}>
        <h1>NIFTY Platform</h1>
        <p className="muted">Charts, signals and paper trades for NIFTY and SENSEX options.</p>
        <label>
          Password
          <input
            type="password"
            autoFocus
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" disabled={busy || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </form>
    </main>
  );
}

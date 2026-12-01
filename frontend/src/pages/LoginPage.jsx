// ─── LoginPage.jsx ───────────────────────────────────────────────────────────
// Shown when the server has APP_PASSWORD set and there's no valid session.

import { useState } from "react";
import { api } from "../utils/api";
import { CometLogo } from "../components/Icons";

export default function LoginPage({ onLogin, offline, onRetry }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(password);
      onLogin();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-screen">
      <form className="card login-card" onSubmit={submit}>
        <div className="brand login-brand">
          <span className="brand-mark" aria-hidden="true"><CometLogo /></span>
          <span className="brand-name">Outpace</span>
          <span className="brand-tag">AI SDR</span>
        </div>

        {offline ? (
          <>
            <p className="sub">Can't reach the Outpace server.</p>
            <button type="button" className="btn btn-secondary" onClick={onRetry}>Retry</button>
          </>
        ) : (
          <>
            <div className="field">
              <label htmlFor="password">Password</label>
              <input
                id="password"
                type="password"
                autoFocus
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            {error && <p className="login-error">{error}</p>}
            <button className="btn btn-primary" type="submit" disabled={busy || !password}>
              {busy ? "Signing in…" : "Sign in"}
            </button>
          </>
        )}
      </form>
    </div>
  );
}

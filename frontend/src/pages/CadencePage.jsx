// ─── CadencePage.jsx ────────────────────────────────────────────────────────
// Step 5: the follow-up cadence. After the first email, each account gets a
// sequence of follow-ups (e.g. +3, +7, +14 days). The server's scheduler
// sends due follow-ups automatically and stops an account's cadence when the
// inbox shows a reply or bounce. The rep can also send now, mark an account
// replied / won / lost, or run all due follow-ups by hand.

import { useState } from "react";
import { api } from "../utils/api";
import { formatTime } from "../utils/helpers";
import { Sparkle } from "../components/Icons";
import "./CadencePage.css";

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const STATE_OPTIONS = ["active", "replied", "won", "lost"];

const STATE_LABELS = {
  active: "Active",
  replied: "Replied",
  won: "Won",
  lost: "Lost",
  completed: "Completed",
  bounced: "Bounced",
};

const STATE_TAG_CLASS = {
  active: "tag-cyan",
  replied: "tag-green",
  won: "tag-green",
  lost: "tag-red",
  bounced: "tag-red",
  completed: "tag-purple",
};

function parseCadenceSteps(text) {
  const steps = String(text ?? "")
    .split(",")
    .map((part) => parseInt(part.trim(), 10))
    .filter((n) => Number.isInteger(n) && n > 0);
  return steps.length > 0 ? steps : null;
}

export default function CadencePage({ campaign, config = {}, setConfig, refresh, backendStatus }) {
  const { accounts, messages, activity, job, cadenceSteps } = campaign;

  const [stepsInput, setStepsInput] = useState(cadenceSteps.join(", "));
  const [syncedSteps, setSyncedSteps] = useState(cadenceSteps.join(","));
  if (cadenceSteps.join(",") !== syncedSteps) {
    // Resync when the campaign (or its saved cadence) changes underneath us.
    setSyncedSteps(cadenceSteps.join(","));
    setStepsInput(cadenceSteps.join(", "));
  }

  const [expandedId, setExpandedId] = useState(null);
  const [fastForwardDays, setFastForwardDays] = useState("3");
  const [actionError, setActionError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);

  const running = job.state !== "idle" && job.kind === "followups";
  const jobBusy = job.state !== "idle";
  const logs = activity.filter((entry) => entry.kind === "followups" || entry.kind === "inbox");
  const autoFollowUps = config.autoFollowUps !== false;
  const schedulerOn = backendStatus?.scheduler?.enabled;
  const inboxStatus = backendStatus?.inbox;
  const deliveryMode = config.deliveryMode || "simulate";

  const act = async (fn, successText) => {
    setBusy(true);
    setActionError(null);
    setNotice(null);
    try {
      const result = await fn();
      await refresh();
      const text = typeof successText === "function" ? successText(result) : successText;
      if (text) setNotice(text);
    } catch (error) {
      setActionError(error.message);
    } finally {
      setBusy(false);
    }
  };

  const nowMs = new Date(campaign.serverTime).getTime(); // server clock, refreshed each poll
  const isDue = (a) =>
    a.cadenceState === "active" &&
    a.nextFollowUpAt &&
    a.cadenceStep < cadenceSteps.length &&
    new Date(a.nextFollowUpAt).getTime() <= nowMs;

  const sentAccounts = accounts.filter((a) => a.status === "sent");
  const activeCount = sentAccounts.filter((a) => a.cadenceState === "active").length;
  const dueCount = sentAccounts.filter(isDue).length;
  const stoppedCount = sentAccounts.filter((a) => ["replied", "won", "lost", "bounced"].includes(a.cadenceState)).length;
  const completedCount = sentAccounts.filter((a) => a.cadenceState === "completed").length;

  const saveSteps = () => {
    const steps = parseCadenceSteps(stepsInput);
    if (!steps) {
      setActionError("Enter at least one positive number of days, e.g. 3, 7, 14");
      return;
    }
    setConfig((prev) => ({ ...prev, cadenceSteps: steps }));
    setNotice("Cadence saved");
  };

  const dueLabel = (account) => {
    if (account.cadenceState === "completed") return "Cadence complete";
    if (account.cadenceState !== "active" || !account.nextFollowUpAt) return "—";
    const diffDays = Math.ceil((new Date(account.nextFollowUpAt) - nowMs) / MS_PER_DAY);
    if (diffDays <= 0) return "Due now";
    return `Due in ${diffDays} day${diffDays === 1 ? "" : "s"}`;
  };

  if (sentAccounts.length === 0) {
    return (
      <div>
        <div className="page-header">
          <h2>Follow-up cadence</h2>
          <p>Run a campaign first — accounts appear here once their first email is sent.</p>
        </div>
        <div className="card cadence-empty">No sent accounts yet.</div>
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <h2>Follow-up cadence</h2>
        <p>
          The agent follows up on schedule and stops as soon as a prospect replies. You can also mark
          accounts replied, won or lost yourself.
        </p>
      </div>

      {/* ── Settings ── */}
      <div className="card">
        <h3>Cadence schedule</h3>
        <p className="sub">Days between touches, e.g. 3, 7, 14 — the last one is the final (breakup) email.</p>
        <div className="row cadence-settings-row">
          <input type="text" value={stepsInput} onChange={(e) => setStepsInput(e.target.value)} placeholder="3, 7, 14" />
          <button className="btn btn-secondary btn-sm" onClick={saveSteps}>Save</button>
        </div>

        <label className="cadence-toggle">
          <input
            type="checkbox"
            checked={autoFollowUps}
            onChange={(e) => setConfig((prev) => ({ ...prev, autoFollowUps: e.target.checked }))}
          />
          Send due follow-ups automatically
          <span className="sub">
            {!schedulerOn
              ? " — the server's scheduler is off, so use “Run due follow-ups” below."
              : autoFollowUps
                ? ` — checked every ${backendStatus.scheduler.followupMinutes} minutes${
                    deliveryMode === "live" ? ", sending LIVE to prospects" : ""
                  }.`
                : " — off: follow-ups wait until you send them."}
          </span>
        </label>

        <div className="cadence-inbox-row">
          <span className={`dot-inline ${inboxStatus?.configured && !inboxStatus?.lastError ? "ok" : "warn"}`} />
          <span className="sub">
            {!inboxStatus?.configured
              ? "Reply detection is off — set IMAP credentials on the server to stop cadences automatically when prospects reply."
              : inboxStatus.lastError
                ? `Inbox check failed: ${inboxStatus.lastError}`
                : `Watching ${inboxStatus.user} for replies and bounces${
                    inboxStatus.lastCheck ? ` · last checked ${formatTime(inboxStatus.lastCheck)}` : ""
                  }.`}
          </span>
          {inboxStatus?.configured && (
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() =>
                act(api.checkInbox, (r) =>
                  r.checked ? `Inbox checked — ${r.replies} repl${r.replies === 1 ? "y" : "ies"}, ${r.bounces} bounce${r.bounces === 1 ? "" : "s"}` : `Inbox check failed: ${r.reason}`
                )
              }
            >
              Check inbox now
            </button>
          )}
        </div>
      </div>

      {/* ── Stats ── */}
      <div className="grid-4 cadence-stats">
        <div className="stat-card"><div className="num cadence-stat-active">{activeCount}</div><div className="lbl">active</div></div>
        <div className="stat-card"><div className="num cadence-stat-due">{dueCount}</div><div className="lbl">due now</div></div>
        <div className="stat-card"><div className="num cadence-stat-stopped">{stoppedCount}</div><div className="lbl">replied / won / lost / bounced</div></div>
        <div className="stat-card"><div className="num cadence-stat-completed">{completedCount}</div><div className="lbl">completed</div></div>
      </div>

      {/* ── Controls ── */}
      <div className="card">
        <div className="row-between cadence-controls-header">
          <div>
            <h3>Cadence run</h3>
            <p className="sub cadence-controls-sub">{dueCount} follow-up{dueCount === 1 ? "" : "s"} due now</p>
          </div>
          <div className="row">
            {running ? (
              <button className="btn btn-danger btn-sm" onClick={() => act(() => api.stop(campaign.id))} disabled={job.state === "stopping"}>
                {job.state === "stopping" ? "Stopping…" : "Stop"}
              </button>
            ) : (
              <button className="btn btn-ai" onClick={() => act(() => api.runFollowUps(campaign.id))} disabled={busy || jobBusy || dueCount === 0}>
                <Sparkle />
                Run due follow-ups
              </button>
            )}
          </div>
        </div>

        {/* Testing tool: makes follow-ups due without waiting real days. */}
        <div className="row-between cadence-controls-header">
          <p className="sub cadence-controls-sub">
            Testing: pretend days have passed so follow-ups become due
            {deliveryMode === "simulate" ? " (with simulated replies)" : ""}.
          </p>
          <div className="row">
            <input
              type="number"
              min="1"
              value={fastForwardDays}
              onChange={(e) => setFastForwardDays(e.target.value)}
              disabled={busy}
              style={{ width: "4rem" }}
              aria-label="Days to simulate"
            />
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy || jobBusy}
              onClick={() => act(() => api.simulateDays(campaign.id, Math.max(1, parseInt(fastForwardDays, 10) || 1)))}
            >
              ⏩ Simulate days passing
            </button>
          </div>
        </div>

        {actionError && <div className="banner banner-error">{actionError}</div>}
        {notice && <div className="banner banner-ok">{notice}</div>}

        {running && (
          <div className="progress-row">
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${job.total ? Math.round((job.done / job.total) * 100) : 0}%` }} />
            </div>
            <span className="run-progress-label">{job.done}/{job.total || "…"}</span>
          </div>
        )}

        {logs.length > 0 && (
          <div className="run-log-container">
            {logs.map((entry) => (
              <div key={entry.id} className="log-entry">
                <span className="log-time">{formatTime(entry.time)}</span>
                <span className={`log-msg ${entry.type}`}>{entry.msg}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ── Accounts ── */}
      <div className="card">
        <h3 className="cadence-list-heading">
          {sentAccounts.length} account{sentAccounts.length > 1 ? "s" : ""} in cadence
        </h3>

        {sentAccounts.map((account) => {
          const touches = messages.filter((m) => m.accountId === account.id).sort((a, b) => a.step - b.step);
          const tagClass = STATE_TAG_CLASS[account.cadenceState] || "tag-cyan";
          const canSend = account.cadenceState === "active" && account.cadenceStep < cadenceSteps.length;

          return (
            <div key={account.id} className="cadence-account-row">
              <div className="row-between">
                <div>
                  <strong className="cadence-company">{account.company}</strong>
                  <span className="cadence-contact">{account.contact} · {account.email}</span>
                </div>

                <div className="row cadence-actions">
                  <span className={`tag ${tagClass}`}>{STATE_LABELS[account.cadenceState] || "Active"}</span>
                  <span className="cadence-step-label">{account.cadenceStep || 0}/{cadenceSteps.length}</span>
                  <span className="cadence-due-label">{dueLabel(account)}</span>

                  <select
                    value={STATE_OPTIONS.includes(account.cadenceState) ? account.cadenceState : "active"}
                    onChange={(e) => act(() => api.updateAccount(account.id, { cadenceState: e.target.value }))}
                    disabled={busy}
                    aria-label={`Cadence state for ${account.company}`}
                  >
                    {STATE_OPTIONS.map((opt) => <option key={opt} value={opt}>{STATE_LABELS[opt]}</option>)}
                  </select>

                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={() => act(() => api.followUpNow(account.id))}
                    disabled={busy || jobBusy || !canSend}
                  >
                    Send now
                  </button>

                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={() => setExpandedId((current) => (current === account.id ? null : account.id))}
                  >
                    {expandedId === account.id ? "Hide" : "History"}
                  </button>
                </div>
              </div>

              {account.replySnippet && (
                <div className="cadence-reply">
                  ✉ Reply{account.repliedAt ? ` · ${formatTime(account.repliedAt)}` : ""}: “{account.replySnippet}”
                </div>
              )}

              {expandedId === account.id && (
                <div className="cadence-history">
                  {touches.map((touch) => (
                    <div key={touch.id} className="email-preview cadence-touch-preview">
                      <div className="subject-line">
                        {touch.step === 0 ? "Initial email" : `Follow-up ${touch.step}`} · {formatTime(touch.sentAt)} — Subject: {touch.subject}
                      </div>
                      {touch.body}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

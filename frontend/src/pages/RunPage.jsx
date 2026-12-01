// ─── RunPage.jsx ──────────────────────────────────────────────────────────────
// Step 3 of the workflow.
// Starts the campaign job on the server: for each pending account the agent
// researches, drafts, sends, and schedules the first follow-up. The job keeps
// running if this tab is closed; this page just shows its progress and log.

import { useState } from "react";
import { api } from "../utils/api";
import { formatTime } from "../utils/helpers";
import { Sparkle } from "../components/Icons";
import "./RunPage.css";

const DELIVERY_LABELS = {
  simulate: "simulated (nothing is sent)",
  test: "test inbox",
  live: "LIVE to prospects",
};

export default function RunPage({ campaign, config = {}, refresh, onAddAccounts }) {
  const [activePreview, setActivePreview] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [busy, setBusy] = useState(false);

  const { accounts, messages, activity, job } = campaign;
  const running = job.state !== "idle" && job.kind === "run";
  const otherJobRunning = job.state !== "idle" && job.kind !== "run";
  const logs = activity.filter((entry) => entry.kind === "run");

  const act = async (fn) => {
    setBusy(true);
    setActionError(null);
    try {
      await fn();
      await refresh();
    } catch (error) {
      setActionError(error.message);
    } finally {
      setBusy(false);
    }
  };

  const runCampaign = () => {
    if (
      (config.deliveryMode || "simulate") === "live" &&
      !window.confirm(`Live mode: real emails will go to ${pendingCount} prospect${pendingCount === 1 ? "" : "s"}. Start?`)
    ) {
      return;
    }
    act(() => api.run(campaign.id));
  };

  // ── Statistics ───────────────────────────────────────────────────────────
  const count = (status) => accounts.filter((a) => a.status === status).length;
  const pendingCount = count("pending");
  const sentCount = count("sent");
  const errorCount = count("error");
  const inProgressCount = count("researching") + count("drafting");

  const initialEmail = (accountId) => messages.find((m) => m.accountId === accountId && m.step === 0);
  const processed = accounts.filter((a) => a.status === "sent" || a.status === "error");
  const progress = job.total ? Math.round((job.done / job.total) * 100) : 0;

  return (
    <div>
      <div className="page-header">
        <h2>Run campaign</h2>
        <p>
          The agent researches, drafts and sends to every pending account. It runs on the
          server, so you can close this tab and come back.
        </p>
      </div>

      <div className="grid-4 run-stats">
        <Stat value={pendingCount} label="pending" className="run-stat-pending" />
        <Stat value={inProgressCount} label="in progress" className="run-stat-progress" />
        <Stat value={sentCount} label="sent" className="run-stat-sent" />
        <Stat value={errorCount} label="errors" className="run-stat-error" />
      </div>

      <div className="card">
        <div className="row-between run-controls-header">
          <div>
            <h3>Campaign controls</h3>
            <p className="sub run-controls-sub">
              {accounts.length} total accounts · {pendingCount} waiting · delivery:{" "}
              {DELIVERY_LABELS[config.deliveryMode || "simulate"]}
            </p>
          </div>

          <div className="row">
            {running ? (
              <button className="btn btn-danger btn-sm" onClick={() => act(() => api.stop(campaign.id))} disabled={job.state === "stopping"}>
                {job.state === "stopping" ? "Stopping…" : "Stop"}
              </button>
            ) : (
              <>
                {errorCount + inProgressCount > 0 && (
                  <button className="btn btn-secondary btn-sm" onClick={() => act(() => api.retryFailed(campaign.id))} disabled={busy || otherJobRunning}>
                    ↻ Retry {errorCount + inProgressCount} failed
                  </button>
                )}
                {accounts.length === 0 ? (
                  <button className="btn btn-secondary" onClick={onAddAccounts}>Add accounts →</button>
                ) : (
                  <button className="btn btn-ai" onClick={runCampaign} disabled={busy || pendingCount === 0 || otherJobRunning}>
                    <Sparkle />
                    {processed.length > 0 ? "Run pending accounts" : "Start campaign"}
                  </button>
                )}
              </>
            )}
          </div>
        </div>

        {actionError && <div className="banner banner-error">{actionError}</div>}
        {otherJobRunning && <p className="sub">Follow-ups are being sent right now — the campaign can run once they finish.</p>}

        {running && (
          <div className="progress-row">
            <div className="progress-bar">
              <div className="progress-fill" style={{ width: `${progress}%` }} />
            </div>
            <span className="run-progress-label">{job.done}/{job.total || "…"}</span>
          </div>
        )}

        <div className="status-bar">
          <div className={`status-dot ${running ? "working" : processed.length ? "done" : "idle"}`} />
          <span>
            {running
              ? "Agent working..."
              : pendingCount > 0
                ? `${pendingCount} pending account${pendingCount === 1 ? "" : "s"} ready`
                : processed.length
                  ? `Done — ${sentCount} sent across ${accounts.length} accounts`
                  : "No pending accounts"}
          </span>
        </div>

        {processed.length > 0 && (
          <div className="run-summary">
            <div className="run-summary-title">Campaign Summary</div>
            <div>Total Accounts: {accounts.length}</div>
            <div>Accounts Processed: {processed.length}</div>
            <div>Emails Sent: {sentCount}</div>
            <div>Errors: {errorCount}</div>
            <div>Success Rate: {Math.round((sentCount / processed.length) * 100)}%</div>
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

      {processed.length > 0 && (
        <div className="card">
          <div className="row-between">
            <h3 className="run-results-heading">
              Results — {processed.length} of {accounts.length} accounts processed
            </h3>
            <a className="btn btn-secondary btn-sm" href={api.exportUrl(campaign.id)}>Export CSV</a>
          </div>

          {processed.map((account, index) => {
            const email = initialEmail(account.id) || account.research?.unsent_draft;
            return (
              <div
                key={account.id}
                className="run-result-row"
                style={{ borderBottom: index < processed.length - 1 ? "1px solid var(--border-subtle)" : "none" }}
              >
                <div className="row-between">
                  <div>
                    <strong className="run-result-company">{account.company}</strong>
                    <span className="run-result-contact">{account.contact} · {account.email}</span>
                  </div>
                  {email && (
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => setActivePreview((current) => (current === account.id ? null : account.id))}
                    >
                      {activePreview === account.id ? "Hide" : account.status === "error" ? "View unsent draft" : "View email"}
                    </button>
                  )}
                </div>

                {account.status === "error" && <p className="run-result-angle">Error: {account.errorMessage}</p>}
                {account.research?.angle && <p className="run-result-angle">Angle: {account.research.angle}</p>}

                {activePreview === account.id && email && (
                  <div className="email-preview run-email-preview">
                    <div className="subject-line">Subject: {email.subject}</div>
                    {email.body}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function Stat({ value, label, className }) {
  return (
    <div className="stat-card">
      <div className={`num ${className}`}>{value}</div>
      <div className="lbl">{label}</div>
    </div>
  );
}

// ─── FeedbackPage.jsx ─────────────────────────────────────────────────────────
// Step 4 of the workflow.
// Every email the agent sent (first touches and follow-ups) can be rated
// Approved / Needs Revision / Reject, with notes. The last 10 reviews are fed
// into every future drafting prompt — this is the learning loop.

import { useEffect, useRef, useState } from "react";
import { api } from "../utils/api";
import "./FeedbackPage.css";

const RATING_OPTIONS = ["✓ Approved", "~ Needs Revision", "✗ Reject"];
const NOTES_SAVE_DELAY_MS = 600;

export default function FeedbackPage({ campaign, refresh }) {
  const { accounts, messages } = campaign;
  const [filter, setFilter] = useState("all"); // all | pending | initial | followups
  const accountById = Object.fromEntries(accounts.map((a) => [a.id, a]));
  const failed = accounts.filter((a) => a.status === "error");

  if (messages.length === 0 && failed.length === 0) {
    return (
      <div>
        <div className="page-header">
          <h2>Feedback</h2>
          <p>Run a campaign first — then review and annotate each email here.</p>
        </div>
        <div className="card feedback-empty">No emails yet.</div>
      </div>
    );
  }

  const summary = {
    total: messages.length,
    pending: messages.filter((m) => !m.rating).length,
    approved: messages.filter((m) => m.rating === RATING_OPTIONS[0]).length,
    needsRevision: messages.filter((m) => m.rating === RATING_OPTIONS[1]).length,
    rejected: messages.filter((m) => m.rating === RATING_OPTIONS[2]).length,
    followUps: messages.filter((m) => m.step > 0).length,
    errors: failed.length,
  };

  const visible = [...messages]
    .filter((m) =>
      filter === "pending" ? !m.rating : filter === "initial" ? m.step === 0 : filter === "followups" ? m.step > 0 : true
    )
    .reverse(); // newest first

  return (
    <div>
      <div className="page-header">
        <h2>Review &amp; feedback</h2>
        <p>Rate each email and say what to change. The agent applies your last 10 reviews to every new draft.</p>
      </div>

      <div className="summary-grid">
        <SummaryCard label="Emails" value={summary.total} />
        <SummaryCard label="Pending Review" value={summary.pending} />
        <SummaryCard label="Approved" value={summary.approved} />
        <SummaryCard label="Needs Revision" value={summary.needsRevision} />
        <SummaryCard label="Rejected" value={summary.rejected} />
        <SummaryCard label="Follow-ups" value={summary.followUps} />
        <SummaryCard label="Errors" value={summary.errors} />
      </div>

      <div className="feedback-filters" role="tablist" aria-label="Filter emails">
        {[
          ["all", "All"],
          ["pending", `To review (${summary.pending})`],
          ["initial", "First emails"],
          ["followups", "Follow-ups"],
        ].map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={filter === id}
            className={`btn btn-secondary btn-sm ${filter === id ? "feedback-filter-active" : ""}`}
            onClick={() => setFilter(id)}
          >
            {label}
          </button>
        ))}
      </div>

      {filter === "all" &&
        failed.map((account) => (
          <div className="card" key={`err-${account.id}`}>
            <strong className="feedback-company">{account.company}</strong>
            <div className="feedback-error-box">
              <strong>Generation failed</strong>
              <div>{account.errorMessage || "Unknown error occurred."}</div>
            </div>
          </div>
        ))}

      {visible.map((message) => (
        <MessageReview
          key={message.id}
          message={message}
          account={accountById[message.accountId]}
          refresh={refresh}
        />
      ))}
    </div>
  );
}

function SummaryCard({ label, value }) {
  return (
    <div className="summary-card">
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function MessageReview({ message, account, refresh }) {
  const [rating, setRating] = useState(message.rating);
  const [notes, setNotes] = useState(message.notes || "");
  const [error, setError] = useState(null);
  const timerRef = useRef(null);

  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  const save = async (body) => {
    try {
      await api.updateMessage(message.id, body);
      setError(null);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const chooseRating = (label) => {
    const next = rating === label ? null : label; // click again to clear
    setRating(next);
    save({ rating: next });
  };

  const changeNotes = (value) => {
    setNotes(value);
    window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => save({ notes: value }), NOTES_SAVE_DELAY_MS);
  };

  const research = account?.research;

  return (
    <div className="card">
      <div className="row-between feedback-card-header">
        <div>
          <strong className="feedback-company">{account?.company || "Deleted account"}</strong>
          <span className={`tag ${message.step === 0 ? "tag-cyan" : "tag-purple"} feedback-step-tag`}>
            {message.step === 0 ? "First email" : `Follow-up ${message.step}`}
          </span>
          <div className="feedback-contact">
            {[account?.contact, account?.title, account?.industry].filter(Boolean).join(" • ")}
          </div>
        </div>

        <div className="row">
          {RATING_OPTIONS.map((label) => (
            <button
              key={label}
              className="btn btn-secondary btn-sm"
              aria-pressed={rating === label}
              style={
                rating === label
                  ? { borderColor: "var(--accent-border)", color: "var(--accent-text)", background: "var(--accent-soft)" }
                  : {}
              }
              onClick={() => chooseRating(label)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {message.step === 0 && research && (
        <div className="feedback-research-panel">
          <div className="feedback-research-title">Research Summary</div>
          {research.pain_points?.length > 0 && (
            <div className="feedback-research-section">
              <strong>Pain Points</strong>
              <ul className="feedback-pain-list">
                {research.pain_points.map((point, i) => <li key={i}>{point}</li>)}
              </ul>
            </div>
          )}
          {research.opportunity && (
            <div className="feedback-research-section">
              <strong>Opportunity</strong>
              <div className="feedback-research-body">{research.opportunity}</div>
            </div>
          )}
          {research.angle && (
            <div className="feedback-research-section">
              <strong>Recommended Angle</strong>
              <div className="feedback-research-body">{research.angle}</div>
            </div>
          )}
          {research.tone_notes && (
            <div>
              <strong>Tone Guidance</strong>
              <div className="feedback-research-body">{research.tone_notes}</div>
            </div>
          )}
        </div>
      )}

      <div className="email-preview feedback-email-preview">
        <div className="subject-line">Subject: {message.subject}</div>
        {message.body}
      </div>

      <div className="field feedback-notes-field">
        <label>What should the agent do differently?</label>
        <textarea
          rows={2}
          placeholder="E.g. Lead with the ROI angle, not the pain point. Subject line too long. Missing CTA."
          value={notes}
          onChange={(e) => changeNotes(e.target.value)}
        />
      </div>
      {error && <div className="banner banner-error">{error}</div>}
    </div>
  );
}

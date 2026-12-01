// ─── AccountsPage.jsx ─────────────────────────────────────────────────────────
// Step 2 of the workflow.
// Accounts come from three places: pasted CSV, the manual form, or the
// prospecting agent (which finds new companies that match the ICP).
// Duplicates (same email) are skipped by the server.

import { useState } from "react";
import { api } from "../utils/api";
import { Sparkle } from "../components/Icons";
import "./AccountsPage.css";

const EMPTY_FORM = { company: "", contact: "", title: "", email: "", industry: "", notes: "" };
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

const STATUS_TAG = {
  sent: "tag-green",
  error: "tag-red",
  researching: "tag-amber",
  drafting: "tag-amber",
};

function importSummary({ added, duplicates, invalid }) {
  const parts = [`Added ${added} account${added === 1 ? "" : "s"}`];
  if (duplicates) parts.push(`${duplicates} duplicate${duplicates === 1 ? "" : "s"} skipped`);
  if (invalid) parts.push(`${invalid} row${invalid === 1 ? "" : "s"} missing a company or valid email`);
  return parts.join(" · ");
}

export default function AccountsPage({ campaign, config, refresh, onNext }) {
  const accounts = campaign.accounts;
  const jobRunning = campaign.job.state !== "idle";

  const [csvText, setCsvText] = useState("");
  const [showManual, setShowManual] = useState(false);
  const [manualForm, setManualForm] = useState(EMPTY_FORM);
  const [notice, setNotice] = useState(null); // { type: "ok" | "err", text }
  const [busy, setBusy] = useState(false);

  const act = async (fn, successText) => {
    setBusy(true);
    setNotice(null);
    try {
      const result = await fn();
      await refresh();
      const text = typeof successText === "function" ? successText(result) : successText;
      if (text) setNotice({ type: "ok", text });
      return result;
    } catch (error) {
      setNotice({ type: "err", text: error.message });
      return null;
    } finally {
      setBusy(false);
    }
  };

  const importCsv = async () => {
    if (!csvText.trim()) return;
    const result = await act(() => api.importCsv(campaign.id, csvText), importSummary);
    if (result) setCsvText("");
  };

  const addManual = async () => {
    if (!manualForm.company.trim() || !EMAIL_RE.test(manualForm.email.trim())) {
      setNotice({ type: "err", text: "Company and a valid email are required." });
      return;
    }
    const result = await act(() => api.addAccounts(campaign.id, [manualForm]), importSummary);
    if (result?.added) {
      setManualForm(EMPTY_FORM);
      setShowManual(false);
    }
  };

  const clearAll = () => {
    if (!window.confirm("Delete all accounts, their emails and feedback in this campaign?")) return;
    act(() => api.clearAccounts(campaign.id), "All accounts cleared");
  };

  const removeAccount = (account) => {
    if (!window.confirm(`Remove ${account.company} and its email history?`)) return;
    act(() => api.deleteAccount(account.id));
  };

  return (
    <div>
      <div className="page-header">
        <h2>Account list</h2>
        <p>Add the accounts your agents will research and contact — or let the agent find them.</p>
      </div>

      {notice && <div className={`banner ${notice.type === "err" ? "banner-error" : "banner-ok"}`}>{notice.text}</div>}

      <ProspectFinder campaign={campaign} config={config} refresh={refresh} onNotice={setNotice} />

      <div className="card">
        <div className="row-between accounts-import-header">
          <div>
            <h3>Import CSV</h3>
            <p className="sub accounts-import-sub">
              Header row required. Columns: Company, Contact Name, Title, Email, Industry, Notes
            </p>
          </div>
        </div>

        <textarea
          rows={4}
          placeholder={
            "Company,Contact Name,Title,Email,Industry,Notes\n" +
            "Acme Corp,Jane Smith,VP Sales,jane@acme.com,SaaS,Recent funding"
          }
          value={csvText}
          onChange={(e) => setCsvText(e.target.value)}
        />

        <div className="accounts-import-actions">
          <button className="btn btn-secondary btn-sm" onClick={importCsv} disabled={busy || !csvText.trim()}>
            Import CSV
          </button>
          <button className="btn btn-secondary btn-sm" onClick={() => setShowManual((v) => !v)}>
            {showManual ? "Close" : "+ Add manually"}
          </button>
        </div>
      </div>

      {showManual && (
        <div className="card">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <h3>Add account</h3>
            <button className="btn btn-secondary btn-sm" onClick={() => setShowManual(false)}>Close</button>
          </div>

          <div className="grid-2 accounts-manual-fields">
            {["company", "contact", "title", "email", "industry"].map((fieldName) => (
              <div className="field" key={fieldName}>
                <label>{fieldName.charAt(0).toUpperCase() + fieldName.slice(1)}</label>
                <input
                  type={fieldName === "email" ? "email" : "text"}
                  value={manualForm[fieldName]}
                  onChange={(e) => setManualForm((prev) => ({ ...prev, [fieldName]: e.target.value }))}
                />
              </div>
            ))}
          </div>

          <div className="field">
            <label>Notes / context</label>
            <input
              type="text"
              value={manualForm.notes}
              onChange={(e) => setManualForm((prev) => ({ ...prev, notes: e.target.value }))}
            />
          </div>

          <button className="btn btn-primary btn-sm" onClick={addManual} disabled={busy}>Add account</button>
        </div>
      )}

      {accounts.length > 0 && (
        <div className="card">
          <div className="row-between accounts-table-header">
            <h3>{accounts.length} account{accounts.length > 1 ? "s" : ""} loaded</h3>
            <button className="btn btn-danger btn-sm" onClick={clearAll} disabled={busy || jobRunning}>
              Clear all
            </button>
          </div>

          <table className="account-table">
            <thead>
              <tr>
                <th>Company</th>
                <th>Contact</th>
                <th>Email</th>
                <th>Industry</th>
                <th>Status</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {accounts.map((account, index) => (
                <tr key={account.id}>
                  <td>
                    <span className={`data-dot data-dot-${index % 4}`} aria-hidden="true" />
                    <strong className="accounts-company-name">{account.company}</strong>
                    {account.source === "prospecting" && <span className="tag tag-purple accounts-source-tag">found by agent</span>}
                    {account.notes && <div className="accounts-company-notes">{account.notes}</div>}
                  </td>
                  <td>
                    {account.contact}
                    <div className="accounts-contact-title">{account.title}</div>
                  </td>
                  <td className="accounts-email">{account.email}</td>
                  <td><span className="tag tag-purple">{account.industry || "—"}</span></td>
                  <td><span className={`tag ${STATUS_TAG[account.status] || "tag-cyan"}`}>{account.status}</span></td>
                  <td>
                    <button
                      className="campaign-delete-btn accounts-remove-btn"
                      onClick={() => removeAccount(account)}
                      disabled={busy || account.status === "researching" || account.status === "drafting"}
                      title="Remove account"
                      aria-label={`Remove ${account.company}`}
                    >
                      ✕
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="accounts-footer">
        <button className="btn btn-primary" disabled={accounts.length === 0} onClick={onNext}>
          Run campaign →
        </button>
      </div>
    </div>
  );
}

// ── Prospecting (Phase 3) ────────────────────────────────────────────────────
// The agent searches the web for companies that match the ICP. The rep reviews
// each candidate, fills in any missing email, and adds the ones they want.

function ProspectFinder({ campaign, config, refresh, onNotice }) {
  const [count, setCount] = useState(5);
  const [criteria, setCriteria] = useState("");
  const [searching, setSearching] = useState(false);
  const [candidates, setCandidates] = useState([]);
  const [note, setNote] = useState(null);
  const [error, setError] = useState(null);

  const hasIcp = !!config.icp?.trim();

  const search = async () => {
    setSearching(true);
    setError(null);
    setNote(null);
    try {
      const result = await api.findProspects(campaign.id, Number(count) || 5, criteria);
      setCandidates(result.prospects.map((p) => ({ ...p, selected: EMAIL_RE.test(p.email) })));
      setNote(result.note || (result.prospects.length === 0 ? "No new prospects found — try different criteria." : null));
    } catch (err) {
      setError(err.message);
    } finally {
      setSearching(false);
    }
  };

  const update = (index, changes) =>
    setCandidates((prev) => prev.map((c, i) => (i === index ? { ...c, ...changes } : c)));

  const selected = candidates.filter((c) => c.selected);
  const selectedValid = selected.filter((c) => EMAIL_RE.test(c.email.trim()));

  const addSelected = async () => {
    try {
      const result = await api.addAccounts(
        campaign.id,
        selectedValid.map((c) => ({
          company: c.company,
          contact: c.contact,
          title: c.title,
          email: c.email.trim(),
          industry: c.industry,
          notes: [c.whyFit, c.website, c.source && c.source !== c.website ? `Source: ${c.source}` : ""]
            .filter(Boolean)
            .join(" · "),
        })),
        "prospecting"
      );
      await refresh();
      onNotice({ type: "ok", text: importSummary(result) });
      setCandidates((prev) => prev.filter((c) => !(c.selected && EMAIL_RE.test(c.email.trim()))));
    } catch (err) {
      onNotice({ type: "err", text: err.message });
    }
  };

  return (
    <div className="card">
      <h3>Find prospects with AI</h3>
      <p className="sub">
        The agent searches the web for real companies matching your ideal customer profile and, where
        published, a relevant contact. It never guesses email addresses — fill in any that are missing.
      </p>

      {!hasIcp ? (
        <p className="sub">Add your ideal customer profile in step 1 to enable prospecting.</p>
      ) : (
        <>
          <div className="prospect-controls">
            <div className="field prospect-count">
              <label htmlFor="prospect-count">How many</label>
              <input
                id="prospect-count"
                type="number"
                min="1"
                max="15"
                value={count}
                onChange={(e) => setCount(e.target.value)}
              />
            </div>
            <div className="field prospect-criteria">
              <label htmlFor="prospect-criteria">Extra criteria (optional)</label>
              <input
                id="prospect-criteria"
                type="text"
                placeholder="e.g. based in Europe, raised a Series A this year"
                value={criteria}
                onChange={(e) => setCriteria(e.target.value)}
              />
            </div>
            <button className="btn btn-ai" onClick={search} disabled={searching}>
              <Sparkle />
              {searching ? "Searching the web…" : "Find prospects"}
            </button>
          </div>

          {error && <div className="banner banner-error">{error}</div>}
          {note && <p className="sub">{note}</p>}

          {candidates.length > 0 && (
            <>
              <div className="prospect-list">
                {candidates.map((c, index) => (
                  <div key={`${c.company}-${index}`} className={`prospect-row ${c.selected ? "selected" : ""}`}>
                    <input
                      type="checkbox"
                      checked={c.selected}
                      onChange={(e) => update(index, { selected: e.target.checked })}
                      aria-label={`Select ${c.company}`}
                    />
                    <div className="prospect-info">
                      <strong>{c.company}</strong>
                      {c.industry && <span className="tag tag-purple">{c.industry}</span>}
                      <div className="prospect-meta">
                        {[c.contact, c.title].filter(Boolean).join(", ") || "No contact found"}
                        {c.website && (
                          <> · <a href={c.website} target="_blank" rel="noreferrer">{c.website.replace(/^https?:\/\//, "")}</a></>
                        )}
                      </div>
                      {c.whyFit && <div className="prospect-why">{c.whyFit}</div>}
                    </div>
                    <input
                      type="email"
                      className="prospect-email"
                      placeholder="email (required to add)"
                      value={c.email}
                      onChange={(e) =>
                        update(index, { email: e.target.value, selected: c.selected || EMAIL_RE.test(e.target.value.trim()) })
                      }
                    />
                  </div>
                ))}
              </div>
              <div className="accounts-import-actions">
                <button className="btn btn-primary btn-sm" onClick={addSelected} disabled={selectedValid.length === 0}>
                  Add {selectedValid.length} selected
                </button>
                {selected.length > selectedValid.length && (
                  <span className="sub">{selected.length - selectedValid.length} selected without a valid email</span>
                )}
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}

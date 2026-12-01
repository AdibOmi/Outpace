// ─── App.jsx ──────────────────────────────────────────────────────────────────
// Root component. Responsible for:
//   1. Signing in (when the server has a password set).
//   2. Loading campaigns from the server and keeping the active one fresh —
//      polled every 1.5s while a job runs, every 15s otherwise, so follow-ups
//      the scheduler sends and replies it detects show up on their own.
//   3. The sidebar and navigation, and rendering the current page.
//
// All campaign data and the agent pipeline live on the backend (see
// backend/api.py and backend/jobs.py). Pages call `api` and then `refresh`.

import { useCallback, useEffect, useRef, useState } from "react";
import { api, UNAUTHORIZED_EVENT } from "./utils/api";
import { loadFromStorage, saveToStorage } from "./utils/helpers";
import { collectLegacyCampaigns, markLegacyImported } from "./utils/legacy";
import { NavIcon, ChevronRight, CometLogo } from "./components/Icons";

import LoginPage    from "./pages/LoginPage";
import SetupPage    from "./pages/SetupPage";
import AccountsPage from "./pages/AccountsPage";
import RunPage      from "./pages/RunPage";
import FeedbackPage from "./pages/FeedbackPage";
import CadencePage  from "./pages/CadencePage";

import "./App.css";

const FAST_POLL_MS = 1500;
const SLOW_POLL_MS = 15000;
const STATUS_POLL_MS = 30000;
const CONFIG_SAVE_DELAY_MS = 500;

export default function App() {
  // ── Auth ──────────────────────────────────────────────────────────────────
  const [session, setSession] = useState(null); // { authenticated, authRequired }

  useEffect(() => {
    api.session().then(setSession).catch(() => setSession({ authenticated: false, offline: true }));
    const onUnauthorized = () => setSession((s) => ({ ...(s || {}), authenticated: false }));
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  if (!session) {
    return <div className="boot-screen">Loading Outpace…</div>;
  }
  if (!session.authenticated) {
    return (
      <LoginPage
        offline={session.offline}
        onRetry={() => api.session().then(setSession).catch(() => {})}
        onLogin={() => setSession({ ...session, authenticated: true })}
      />
    );
  }
  return (
    <Workspace
      authRequired={session.authRequired}
      onLogout={async () => {
        await api.logout().catch(() => {});
        setSession({ ...session, authenticated: false });
      }}
    />
  );
}

function Workspace({ authRequired, onLogout }) {
  const [page, setPage] = useState("setup");
  const [campaigns, setCampaigns] = useState(null);
  const [activeCampaignId, setActiveCampaignId] = useState(
    () => localStorage.getItem("activeCampaignId") || null
  );
  const [campaign, setCampaign] = useState(null); // full detail of the active campaign
  const [config, setConfigState] = useState({});
  const [loadError, setLoadError] = useState(null);
  const [backendStatus, setBackendStatus] = useState(null);
  const [completedPages, setCompletedPages] = useState(new Set());
  // True once the campaign list is loaded and a valid campaign is selected —
  // until then a remembered activeCampaignId may be stale.
  const [ready, setReady] = useState(false);

  // ── Status (AI / email / inbox / scheduler) ──────────────────────────────
  useEffect(() => {
    let cancelled = false;
    const check = () =>
      api
        .status()
        .then((s) => !cancelled && setBackendStatus({ online: true, ...s }))
        .catch(() => !cancelled && setBackendStatus({ online: false }));
    check();
    const interval = window.setInterval(check, STATUS_POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  // ── Initial load: import old browser data once, ensure a campaign exists ──
  useEffect(() => {
    (async () => {
      try {
        let list = await api.listCampaigns();
        const legacy = collectLegacyCampaigns();
        if (legacy.length) {
          await api.importLocal(legacy);
          markLegacyImported();
          list = await api.listCampaigns();
        }
        if (list.length === 0) {
          const created = await api.createCampaign({});
          list = [created];
        }
        setCampaigns(list);
        setActiveCampaignId((current) =>
          list.some((c) => c.id === current) ? current : list[list.length - 1].id
        );
        setReady(true);
      } catch (error) {
        setLoadError(error.message);
      }
    })();
  }, []);

  useEffect(() => {
    if (activeCampaignId) localStorage.setItem("activeCampaignId", activeCampaignId);
  }, [activeCampaignId]);

  // ── Active campaign: load + poll ──────────────────────────────────────────
  const loadedIdRef = useRef(null);
  const activeIdRef = useRef(activeCampaignId);
  useEffect(() => {
    activeIdRef.current = activeCampaignId;
  }, [activeCampaignId]);

  const refresh = useCallback(async () => {
    if (!ready || !activeCampaignId) return;
    try {
      const detail = await api.getCampaign(activeCampaignId);
      // Ignore a slow response for a campaign the user has already left.
      if (activeIdRef.current !== detail.id) return;
      setCampaign(detail);
      // Only take config from the server when switching campaigns, so a poll
      // never clobbers what the user is typing.
      if (loadedIdRef.current !== detail.id) {
        loadedIdRef.current = detail.id;
        setConfigState(detail.config || {});
        setCompletedPages(new Set(loadFromStorage(`outpace_completed_${detail.id}`, [])));
      }
      setCampaigns((prev) =>
        prev?.map((c) => (c.id === detail.id ? { ...c, name: detail.name, accountCount: detail.accounts.length } : c))
      );
      setLoadError(null);
    } catch (error) {
      if (error.status === 404) {
        // Deleted elsewhere (another tab): fall back to the newest campaign.
        const list = await api.listCampaigns().catch(() => []);
        const fallback = list.length ? list : [await api.createCampaign({})];
        loadedIdRef.current = null;
        setCampaigns(fallback);
        setCampaign(null);
        setActiveCampaignId(fallback[fallback.length - 1].id);
      } else {
        setLoadError(error.message);
      }
    }
  }, [ready, activeCampaignId]);

  const jobRunning = campaign?.job?.state && campaign.job.state !== "idle";

  useEffect(() => {
    // Initial fetch for this campaign, then poll at a pace that depends on
    // whether a job is running.
    const first = window.setTimeout(refresh, 0);
    const interval = window.setInterval(refresh, jobRunning ? FAST_POLL_MS : SLOW_POLL_MS);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(interval);
    };
  }, [refresh, jobRunning]);

  // ── Config: edit locally, save to the server after a short pause ─────────
  const saveTimerRef = useRef(null);
  const pendingConfigRef = useRef(null);
  const [saveState, setSaveState] = useState("saved"); // saved | saving | error

  const flushConfig = useCallback(async () => {
    window.clearTimeout(saveTimerRef.current);
    const pending = pendingConfigRef.current;
    if (!pending) return;
    pendingConfigRef.current = null;
    try {
      const res = await api.updateCampaign(pending.id, { config: pending.config });
      setCampaign((c) => (c && c.id === pending.id ? { ...c, config: pending.config, cadenceSteps: res.cadenceSteps } : c));
      setSaveState("saved");
    } catch {
      setSaveState("error");
    }
  }, []);

  const setConfig = useCallback(
    (updater) => {
      setConfigState((prev) => {
        const nextConfig = typeof updater === "function" ? updater(prev) : updater;
        pendingConfigRef.current = { id: loadedIdRef.current, config: nextConfig };
        return nextConfig;
      });
      setSaveState("saving");
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = window.setTimeout(flushConfig, CONFIG_SAVE_DELAY_MS);
    },
    [flushConfig]
  );

  // Save immediately before switching campaigns or leaving the page.
  useEffect(() => {
    const onUnload = () => flushConfig();
    window.addEventListener("beforeunload", onUnload);
    return () => window.removeEventListener("beforeunload", onUnload);
  }, [flushConfig]);

  // ── Navigation ────────────────────────────────────────────────────────────
  const next = (from, to) => {
    setCompletedPages((prev) => {
      const updated = new Set([...prev, from]);
      if (campaign) saveToStorage(`outpace_completed_${campaign.id}`, Array.from(updated));
      return updated;
    });
    setPage(to);
  };

  // ── Campaign actions ──────────────────────────────────────────────────────
  const switchCampaign = async (id) => {
    if (id === activeCampaignId) return;
    await flushConfig();
    setCampaign(null);
    setActiveCampaignId(id);
  };

  const handleNewCampaign = async () => {
    await flushConfig();
    try {
      // A new campaign starts from the current playbook, with no accounts.
      const created = await api.createCampaign({ config });
      setCampaigns((prev) => [...(prev || []), created]);
      setCampaign(null);
      setActiveCampaignId(created.id);
      setPage("setup");
    } catch (error) {
      window.alert(error.message);
    }
  };

  const deleteCampaign = async (id) => {
    if (!window.confirm("Delete this campaign? This cannot be undone.")) return;
    try {
      await api.deleteCampaign(id);
    } catch (error) {
      window.alert(error.message);
      return;
    }
    localStorage.removeItem(`outpace_completed_${id}`);
    let remaining = (campaigns || []).filter((c) => c.id !== id);
    if (remaining.length === 0) {
      remaining = [await api.createCampaign({})];
    }
    setCampaigns(remaining);
    if (id === activeCampaignId) {
      setCampaign(null);
      setActiveCampaignId(remaining[remaining.length - 1].id);
      setPage("setup");
    }
  };

  const [renamingId, setRenamingId] = useState(null);
  const [renameValue, setRenameValue] = useState("");
  const renameInputRef = useRef(null);

  const startRename = (e, c) => {
    e.stopPropagation();
    setRenamingId(c.id);
    setRenameValue(c.name);
    setTimeout(() => renameInputRef.current?.focus(), 0);
  };

  const commitRename = async (id) => {
    const trimmed = renameValue.trim();
    setRenamingId(null);
    setRenameValue("");
    if (!trimmed) return;
    setCampaigns((prev) => prev.map((c) => (c.id === id ? { ...c, name: trimmed } : c)));
    if (campaign?.id === id) setCampaign((c) => ({ ...c, name: trimmed }));
    await api.updateCampaign(id, { name: trimmed }).catch((error) => window.alert(error.message));
  };

  const handleRenameKeyDown = (e, id) => {
    if (e.key === "Enter") commitRename(id);
    if (e.key === "Escape") {
      setRenamingId(null);
      setRenameValue("");
    }
  };

  const handleReset = async () => {
    if (!window.confirm("Delete ALL campaigns, accounts, emails and feedback on the server? This cannot be undone.")) return;
    try {
      await api.resetAll();
    } catch (error) {
      window.alert(error.message);
      return;
    }
    Object.keys(localStorage)
      .filter((k) => k.startsWith("outpace_completed_"))
      .forEach((k) => localStorage.removeItem(k));
    const created = await api.createCampaign({});
    loadedIdRef.current = null;
    setCampaigns([created]);
    setCampaign(null);
    setActiveCampaignId(created.id);
    setPage("setup");
  };

  // ── Derived state for the sidebar and agent strip ────────────────────────
  const accounts = campaign?.accounts || [];
  const messages = campaign?.messages || [];
  const cadenceSteps = campaign?.cadenceSteps || [3, 7, 14];
  const briefFilled = ["serviceDescription", "icp", "researchGuide", "outreachGuide"].filter(
    (key) => config[key]?.trim()
  ).length;
  const pendingCount = accounts.filter((a) => a.status === "pending").length;
  const sentCount = accounts.filter((a) => a.status === "sent").length;
  const toReviewCount = messages.filter((m) => !m.rating).length;
  const nowMs = campaign ? new Date(campaign.serverTime).getTime() : 0; // server clock, refreshed each poll
  const dueCount = accounts.filter(
    (a) =>
      a.cadenceState === "active" &&
      a.nextFollowUpAt &&
      a.cadenceStep < cadenceSteps.length &&
      new Date(a.nextFollowUpAt).getTime() <= nowMs
  ).length;
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

  const navItems = [
    { id: "setup", label: "Brief the agent", meta: briefFilled === 4 ? "Brief complete" : `${briefFilled} of 4 required filled` },
    { id: "accounts", label: "Add accounts", meta: accounts.length ? plural(accounts.length, "account") : "No accounts yet" },
    { id: "run", label: "Run outreach", meta: accounts.length ? `${sentCount} sent · ${pendingCount} waiting` : "Add accounts first" },
    { id: "feedback", label: "Review drafts", meta: messages.length ? `${toReviewCount} to review` : "Nothing to review yet" },
    { id: "cadence", label: "Follow-ups", meta: sentCount ? `${dueCount} due now` : "Starts after first send" },
  ];
  const pageIndex = navItems.findIndex((item) => item.id === page);

  const job = campaign?.job;
  const agentActivity = jobRunning
    ? job.state === "stopping"
      ? "Stopping after the current account…"
      : job.kind === "run"
        ? `Researching, drafting and sending — ${job.done} of ${job.total || "…"} accounts`
        : `Sending follow-ups — ${job.done} of ${job.total || "…"}`
    : null;

  const idleHint =
    briefFilled < 4
      ? "Waiting for your brief"
      : accounts.length === 0
        ? "Brief received — add accounts to contact"
        : pendingCount > 0
          ? `Ready to contact ${plural(pendingCount, "account")}`
          : dueCount > 0
            ? `${plural(dueCount, "follow-up")} due — the scheduler will send them`
            : "All caught up";

  const deliveryMode = config.deliveryMode || "simulate";
  const aiStatus = backendStatus?.ai;
  const aiChip = !backendStatus
    ? "Connecting…"
    : !backendStatus.online
      ? "Backend offline"
      : aiStatus?.configured
        ? aiStatus.model
        : "Demo AI";

  const activeCampaignName = campaign?.name || campaigns?.find((c) => c.id === activeCampaignId)?.name || "…";

  // ── Render ────────────────────────────────────────────────────────────────
  if (!campaigns && loadError) {
    return (
      <div className="boot-screen">
        <p>Couldn't load your campaigns: {loadError}</p>
        <button className="btn btn-secondary" onClick={() => window.location.reload()}>Retry</button>
      </div>
    );
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><CometLogo /></span>
          <span className="brand-name">Outpace</span>
          <span className="brand-tag">AI SDR</span>
        </div>

        <nav aria-label="Workflow">
          <div className="sidebar-label">Workflow</div>
          <div className="steps">
            {navItems.map((item, index) => {
              const isDone = completedPages.has(item.id) && page !== item.id;
              return (
                <button
                  key={item.id}
                  className={["step-link", page === item.id ? "active" : "", isDone ? "done" : ""].join(" ").trim()}
                  aria-current={page === item.id ? "page" : undefined}
                  onClick={() => setPage(item.id)}
                >
                  <span className="step-icon"><NavIcon id={item.id} /></span>
                  <span className="step-text">
                    <span className="step-title">
                      <span className="visually-hidden">Step {index + 1}: </span>
                      {item.label}
                    </span>
                    <span className="step-meta">{item.meta}</span>
                  </span>
                  {isDone && <span className="step-done">Done</span>}
                </button>
              );
            })}
          </div>
        </nav>

        <div>
          <div className="sidebar-label">
            Campaigns
            <button className="campaign-new-btn" onClick={handleNewCampaign}>+ New</button>
          </div>
          <div className="campaign-history-list">
            {[...(campaigns || [])].reverse().map((c) => (
              <div
                key={c.id}
                className={c.id === activeCampaignId ? "campaign-history-row active" : "campaign-history-row"}
              >
                {renamingId === c.id ? (
                  <input
                    ref={renameInputRef}
                    type="text"
                    className="campaign-rename-input"
                    value={renameValue}
                    onChange={(e) => setRenameValue(e.target.value)}
                    onBlur={() => commitRename(c.id)}
                    onKeyDown={(e) => handleRenameKeyDown(e, c.id)}
                  />
                ) : (
                  <button className="campaign-history-name" onClick={() => switchCampaign(c.id)}>
                    {c.name}
                    <small>{plural(c.accountCount || 0, "account")}</small>
                  </button>
                )}
                <button className="campaign-rename-btn" onClick={(e) => startRename(e, c)} title="Rename campaign" aria-label={`Rename ${c.name}`}>✎</button>
                <button className="campaign-delete-btn" onClick={() => deleteCampaign(c.id)} title="Delete campaign" aria-label={`Delete ${c.name}`}>✕</button>
              </div>
            ))}
          </div>
        </div>

        <div className="sidebar-spacer" />

        <div>
          <div className="sidebar-label">Connections</div>
          <div className="system-status">
            <StatusRow ok={aiStatus?.configured}>
              {!backendStatus
                ? "Checking backend…"
                : !backendStatus.online
                  ? "Backend offline"
                  : aiStatus?.configured
                    ? `${aiStatus.provider === "gemini" ? "Gemini" : "Claude"} connected`
                    : "No AI key — using demo AI"}
            </StatusRow>
            <StatusRow ok={backendStatus?.email}>
              {backendStatus?.email
                ? `Sending as ${backendStatus.emailFrom}${backendStatus.emailProvider === "sendgrid" ? " (SendGrid)" : ""}`
                : "Email sending not set up"}
            </StatusRow>
            <StatusRow ok={backendStatus?.inbox?.configured && !backendStatus?.inbox?.lastError}>
              {!backendStatus?.inbox?.configured
                ? "Reply detection off (no inbox)"
                : backendStatus.inbox.lastError
                  ? "Inbox check failing"
                  : "Watching inbox for replies"}
            </StatusRow>
            <StatusRow ok={backendStatus?.scheduler?.enabled}>
              {backendStatus?.scheduler?.enabled ? "Auto follow-ups on" : "Scheduler off"}
            </StatusRow>
            {backendStatus?.online && !backendStatus.authRequired && (
              <StatusRow ok={false}>No password set — app is open</StatusRow>
            )}
          </div>
        </div>

        <div className="sidebar-footer-actions">
          <button className="sidebar-reset-btn" onClick={handleReset}>Reset all data</button>
          {authRequired && (
            <button className="sidebar-reset-btn" onClick={onLogout}>Sign out</button>
          )}
        </div>
      </aside>

      <main className="main">
        <div className={`agent-strip ${agentActivity ? "working" : "idle"}`} role="status" aria-live="polite">
          {agentActivity ? (
            <span className="agent-dots" aria-hidden="true"><i /><i /><i /></span>
          ) : (
            <span className="agent-light" aria-hidden="true" />
          )}
          <span className="agent-state">{agentActivity ? "Working" : "Idle"}</span>
          <span className="agent-text">{agentActivity || idleHint}</span>
          <span className="agent-chips">
            {saveState !== "saved" && (
              <span className="agent-chip">{saveState === "saving" ? "Saving…" : "Save failed"}</span>
            )}
            <span className="agent-chip">{activeCampaignName}</span>
            <span className="agent-chip">{aiChip}</span>
            <span className={`agent-chip ${deliveryMode === "live" ? "live" : ""}`}>
              {deliveryMode === "simulate" ? "Simulated sends" : deliveryMode === "test" ? "Test inbox" : "Live sends"}
            </span>
          </span>
        </div>

        <div className="page">
          <nav className="breadcrumb" aria-label="Breadcrumb">
            <span>{activeCampaignName}</span>
            <ChevronRight />
            <span aria-current="page">{navItems[pageIndex]?.label}</span>
            <span className="breadcrumb-step">Step {pageIndex + 1} of {navItems.length}</span>
          </nav>

          {loadError && <div className="banner banner-error">{loadError}</div>}

          {!campaign ? (
            <div className="card">Loading campaign…</div>
          ) : (
            <>
              {page === "setup" && (
                <SetupPage config={config} setConfig={setConfig} onNext={() => next("setup", "accounts")} />
              )}
              {page === "accounts" && (
                <AccountsPage
                  campaign={campaign}
                  config={config}
                  refresh={refresh}
                  onNext={() => next("accounts", "run")}
                />
              )}
              {page === "run" && (
                <RunPage campaign={campaign} config={config} refresh={refresh} onAddAccounts={() => setPage("accounts")} />
              )}
              {page === "feedback" && <FeedbackPage campaign={campaign} refresh={refresh} />}
              {page === "cadence" && (
                <CadencePage
                  campaign={campaign}
                  config={config}
                  setConfig={setConfig}
                  refresh={refresh}
                  backendStatus={backendStatus}
                />
              )}
            </>
          )}

          {campaign && (page === "run" || page === "feedback") && (
            <div className="page-next">
              <button
                className="btn btn-secondary"
                onClick={() => (page === "run" ? next("run", "feedback") : next("feedback", "cadence"))}
              >
                {page === "run" ? "Next: review drafts →" : "Next: follow-ups →"}
              </button>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

function StatusRow({ ok, children }) {
  return (
    <div className={`system-status-row ${ok ? "ok" : "warn"}`}>
      <span className="dot" />
      {children}
    </div>
  );
}

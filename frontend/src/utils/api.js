// ─── api.js ──────────────────────────────────────────────────────────────────
// The one place the frontend talks to the FastAPI backend. All campaign data,
// the agent pipeline and the scheduler live on the server; this is a thin
// client. In dev, Vite proxies /api to the backend (see vite.config.js); in
// production the backend serves this app, so the same relative URLs work.

const API = "/api";

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// Fired on any 401 so the app can drop back to the login screen.
export const UNAUTHORIZED_EVENT = "outpace:unauthorized";

async function request(method, path, body) {
  let res;
  try {
    res = await fetch(`${API}${path}`, {
      method,
      credentials: "same-origin",
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Can't reach the Outpace server. Is the backend running?");
  }

  const data = await res.json().catch(() => ({}));

  if (res.status === 401 && !path.startsWith("/auth/")) {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join("; ")
      : data.detail;
    throw new ApiError(res.status, detail || `Request failed (${res.status})`);
  }
  return data;
}

const get = (path) => request("GET", path);
const post = (path, body = {}) => request("POST", path, body);
const patch = (path, body) => request("PATCH", path, body);
const del = (path) => request("DELETE", path);

export const api = {
  // Auth
  session: () => get("/auth/session"),
  login: (password) => post("/auth/login", { password }),
  logout: () => post("/auth/logout"),

  // System
  status: () => get("/status"),
  checkInbox: () => post("/inbox/check"),
  resetAll: () => del("/data"),
  importLocal: (campaigns) => post("/import-local", { campaigns }),

  // Campaigns
  listCampaigns: () => get("/campaigns"),
  createCampaign: (body) => post("/campaigns", body),
  getCampaign: (id) => get(`/campaigns/${id}`),
  updateCampaign: (id, body) => patch(`/campaigns/${id}`, body),
  deleteCampaign: (id) => del(`/campaigns/${id}`),
  exportUrl: (id) => `${API}/campaigns/${id}/export.csv`,

  // Accounts
  addAccounts: (id, accounts, source = "manual") =>
    post(`/campaigns/${id}/accounts`, { accounts, source }),
  importCsv: (id, csv) => post(`/campaigns/${id}/accounts/import-csv`, { csv }),
  clearAccounts: (id) => del(`/campaigns/${id}/accounts`),
  deleteAccount: (accountId) => del(`/accounts/${accountId}`),
  updateAccount: (accountId, body) => patch(`/accounts/${accountId}`, body),

  // Jobs
  run: (id) => post(`/campaigns/${id}/run`),
  stop: (id) => post(`/campaigns/${id}/stop`),
  retryFailed: (id) => post(`/campaigns/${id}/retry-failed`),
  runFollowUps: (id) => post(`/campaigns/${id}/followups/run`),
  followUpNow: (accountId) => post(`/accounts/${accountId}/follow-up`),
  simulateDays: (id, days) => post(`/campaigns/${id}/simulate-days`, { days }),

  // Feedback
  updateMessage: (messageId, body) => patch(`/messages/${messageId}`, body),

  // Prospecting
  findProspects: (id, count, criteria) => post(`/campaigns/${id}/prospects`, { count, criteria }),
};

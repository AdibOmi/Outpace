// ─── legacy.js ───────────────────────────────────────────────────────────────
// Earlier versions kept everything in the browser's localStorage. On first
// load against the server, those campaigns are sent to /api/import-local
// once, then flagged so they're never imported twice. The old keys are left
// in place as a backup.

import { loadFromStorage } from "./helpers";

const FLAG = "outpace_migrated_to_server";

export function collectLegacyCampaigns() {
  if (localStorage.getItem(FLAG)) return [];

  const campaigns = loadFromStorage("campaigns", []).filter(
    (c) => c && typeof c === "object" && ((c.accounts || []).length > 0 || Object.keys(c.config || {}).length > 0)
  );

  // Work done before any campaign was created lived in loose keys.
  const looseAccounts = loadFromStorage("outpace_accounts", []);
  const looseConfig = loadFromStorage("outpace_config", {});
  const alreadyInCampaign = new Set(campaigns.flatMap((c) => (c.accounts || []).map((a) => a.id)));
  if (looseAccounts.length > 0 && !looseAccounts.every((a) => alreadyInCampaign.has(a.id))) {
    campaigns.push({
      name: "Imported work",
      config: looseConfig,
      accounts: looseAccounts,
      results: loadFromStorage("outpace_runResults", []),
      followUps: loadFromStorage("outpace_followUps", []),
      feedback: {},
    });
  }

  if (campaigns.length === 0) markLegacyImported();
  return campaigns;
}

export function markLegacyImported() {
  localStorage.setItem(FLAG, new Date().toISOString());
}

# Graph Report - Outpace  (2026-12-02)

## Corpus Check
- 55 files · ~79,500 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 573 nodes · 1068 edges · 31 communities (27 shown, 4 thin omitted)
- Extraction: 94% EXTRACTED · 6% INFERRED · 0% AMBIGUOUS · INFERRED: 69 edges (avg confidence: 0.5)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `274143ae`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- server.cjs
- App.jsx
- devDependencies
- llm.py
- Message
- Codebase Design
- helper.js
- main.py
- stop-server.sh
- jobs.py
- dependencies
- start-server.sh
- agent.py
- test_api.py
- Visual Companion Guide
- HTML Report Format
- conftest.py
- test_inbox.py
- Writing Plans
- api.py
- Outpace — Agentic SDR
- Brainstorming Ideas Into Designs
- Frontend Design
- React + Vite
- CLAUDE.md
- spec-document-reviewer-prompt.md
- plan-document-reviewer-prompt.md

## God Nodes (most connected - your core abstractions)
1. `Message` - 27 edges
2. `utcnow()` - 23 edges
3. `session_scope()` - 23 edges
4. `Account` - 22 edges
5. `Activity` - 21 edges
6. `Campaign` - 20 edges
7. `_campaign()` - 17 edges
8. `handleRequest()` - 14 edges
9. `Meta` - 13 edges
10. `iso()` - 12 edges

## Surprising Connections (you probably didn't know these)
- `_SyncThread` --uses--> `Base`  [INFERRED]
  backend/tests/conftest.py → backend/db.py
- `JobBusy` --uses--> `EmailNotConfigured`  [INFERRED]
  backend/jobs.py → backend/email_sender.py
- `_next_campaign_number()` --calls--> `Meta`  [EXTRACTED]
  backend/api.py → backend/models.py
- `campaign_detail()` --calls--> `iso()`  [EXTRACTED]
  backend/api.py → backend/db.py
- `campaign_detail()` --calls--> `utcnow()`  [EXTRACTED]
  backend/api.py → backend/db.py

## Import Cycles
- None detected.

## Communities (31 total, 4 thin omitted)

### Community 0 - "server.cjs"
Cohesion: 0.06
Nodes (56): bootstrapPage(), brandMarkup(), broadcast(), browserLauncherForPlatform(), chmodOwnerOnly(), clients, companionUrl(), computeAcceptKey() (+48 more)

### Community 1 - "App.jsx"
Cohesion: 0.07
Nodes (38): App(), PALETTES, Workspace(), ChevronRight(), CometLogo(), NAV_PATHS, NavIcon(), Sparkle() (+30 more)

### Community 2 - "devDependencies"
Cohesion: 0.06
Nodes (33): eslint, @eslint/js, eslint-plugin-react-hooks, eslint-plugin-react-refresh, dependencies, react, react-dom, devDependencies (+25 more)

### Community 3 - "llm.py"
Cohesion: 0.11
Nodes (20): _claude(), _configured(), _finish_reason(), _gemini(), generate(), _generate_once(), is_configured(), LLMError (+12 more)

### Community 4 - "Message"
Cohesion: 0.08
Nodes (53): AccountPatch, AccountsIn, CampaignCreate, CampaignPatch, CsvIn, LegacyIn, MessagePatch, ProspectIn (+45 more)

### Community 5 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 6 - "helper.js"
Cohesion: 0.42
Nodes (7): connect(), nextReconnectDelay(), reloadAfterRecovery(), sessionKey(), setStatus(), showTombstone(), websocketUrl()

### Community 7 - "main.py"
Cohesion: 0.07
Nodes (37): check_password(), clear_cookie(), enabled(), is_authenticated(), make_token(), Request, Response, Single-user login: one password (APP_PASSWORD), a signed session cookie. With… (+29 more)

### Community 8 - "stop-server.sh"
Cohesion: 0.43
Nodes (4): command_has_server_id(), is_brainstorm_server(), mark_stopped(), stop-server.sh script

### Community 9 - "jobs.py"
Cohesion: 0.11
Nodes (41): Naive UTC — stored identically by SQLite and Postgres., For background jobs: commits on success, rolls back on error., session_scope(), utcnow(), build_message(), _credentials(), EmailNotConfigured, is_configured() (+33 more)

### Community 10 - "dependencies"
Cohesion: 0.50
Nodes (3): lucide-react, dependencies, lucide-react

### Community 14 - "agent.py"
Cohesion: 0.19
Nodes (22): _account_block(), _demo_email(), _demo_followup(), _demo_research(), draft_email(), draft_followup(), _email_from(), _email_system() (+14 more)

### Community 15 - "test_api.py"
Cohesion: 0.19
Nodes (12): detail(), make_all_due(), test_csv_import_handles_quotes_dedupes_and_rejects_bad_rows(), test_feedback_is_saved_and_fed_into_later_drafts(), test_followups_run_when_due_then_complete_cadence(), test_legacy_import(), test_marking_replied_stops_followups_and_reactivate_reschedules(), test_run_researches_drafts_sends_and_schedules() (+4 more)

### Community 16 - "Visual Companion Guide"
Cohesion: 0.10
Nodes (19): Browser Events Format, Cards (visual designs), Cleaning Up, CSS Classes Available, Design Tips, File Naming, How It Works, Mock elements (wireframe building blocks) (+11 more)

### Community 17 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 18 - "conftest.py"
Cohesion: 0.28
Nodes (6): campaign(), client(), fresh_db(), Test setup: a throwaway SQLite DB, no AI/email/IMAP credentials (demo mode), no…, _SyncThread, fixture

### Community 19 - "test_inbox.py"
Cohesion: 0.60
Nodes (5): _msg(), test_bounce_matches_quoted_message_id(), test_threaded_reply_matches_by_in_reply_to(), test_unrelated_mail_is_ignored(), test_unthreaded_reply_matches_by_sender()

### Community 20 - "Writing Plans"
Cohesion: 0.17
Nodes (11): Bite-Sized Task Granularity, Execution Handoff, File Structure, No Placeholders, Overview, Plan Document Header, Scope Check, Self-Review (+3 more)

### Community 21 - "api.py"
Cohesion: 0.13
Nodes (41): _account(), add_accounts(), _campaign(), campaign_detail(), check_inbox_now(), clean_account(), clear_accounts(), create_campaign() (+33 more)

### Community 22 - "Outpace — Agentic SDR"
Cohesion: 0.13
Nodes (14): Any server with Docker (VPS, home server, Railway, Fly…), Architecture, Current Status, Demo / Screenshots, Deployment, Email setup, Key Features, Outpace — Agentic SDR (+6 more)

### Community 23 - "Brainstorming Ideas Into Designs"
Cohesion: 0.25
Nodes (7): After the Design, Anti-Pattern: "This Is Too Simple To Need A Design", Brainstorming Ideas Into Designs, Checklist, Process Flow, The Process, Visual Companion

### Community 24 - "Frontend Design"
Cohesion: 0.29
Nodes (6): Design principles, Frontend Design, Ground it in the subject, More on writing in design, Process: brainstorm, explore, plan, critique, build, critique again, Restraint and self-critique

### Community 25 - "React + Vite"
Cohesion: 0.50
Nodes (3): Expanding the ESLint configuration, React Compiler, React + Vite

## Knowledge Gaps
- **135 isolated node(s):** `crypto`, `http`, `fs`, `path`, `OPCODES` (+130 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **4 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Message` connect `Message` to `jobs.py`, `api.py`, `test_api.py`?**
  _High betweenness centrality (0.014) - this node is a cross-community bridge._
- **Why does `utcnow()` connect `jobs.py` to `Message`, `api.py`, `test_api.py`?**
  _High betweenness centrality (0.013) - this node is a cross-community bridge._
- **Why does `session_scope()` connect `jobs.py` to `Message`, `test_api.py`?**
  _High betweenness centrality (0.008) - this node is a cross-community bridge._
- **Are the 11 inferred relationships involving `Message` (e.g. with `AccountPatch` and `AccountsIn`) actually correct?**
  _`Message` has 11 INFERRED edges - model-reasoned connections that need verification._
- **Are the 11 inferred relationships involving `Account` (e.g. with `AccountPatch` and `AccountsIn`) actually correct?**
  _`Account` has 11 INFERRED edges - model-reasoned connections that need verification._
- **What connects `crypto`, `http`, `fs` to the rest of the system?**
  _135 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `server.cjs` be split into smaller, more focused modules?**
  _Cohesion score 0.060496067755595885 - nodes in this community are weakly interconnected._
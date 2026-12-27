# Project context — NubrixAI / MicroStar on Metabase

Last updated: 2026-12-27 on `mvp/enterprise-readiness` (this file was added in the commit that contains it).

This document is the single place to recover the story of what this fork is,
why it was built the way it was, and where things stand. It is written from
the working session record; where a detail was never independently verified
it is marked as such.

## 1. What this is

A fork of Metabase (`ReviveAnalyticsPvtLtd/metabase`) being turned into an
AI-driven BI and supply-chain product:

- **NubrixAI / Nubrix Bot** — the product branding for the Metabase surface
  (login, navigation, AI copilot, white-label logo).
- **MicroStar** — the operations workspace built inside Metabase for an
  **empty-keg supply chain** demo: a Control Tower, an Order Fulfillment
  queue, an Exceptions triage view, Network Inventory, a Scenario Lab, and
  (Phase 1) a **Connections** page for enterprise tool integration.

The application is Metabase's own stack: Clojure backend, React 18 +
TypeScript + Mantine (`metabase/ui`) frontend, Bun build, OR-Tools CP-SAT
planner in Python. It is deployed on a VPS behind Caddy at
the deployed site (hostname and access details are kept in the
workspace credentials file, not in this repo).

## 2. The domain problem

Empty kegs move between breweries, distributors and shared maintenance
facilities in four Indian regions — **North, South, East, West**.

Demo dataset shape (the current live data is the **12-order** fixture, 3 per
region; an older 20-order local fixture also exists in history):

| Entity | Count |
|---|---|
| Regions | 4 (North, South, East, West) |
| Breweries | 2 per region |
| Distributors | 1 per region |
| Shared maintenance facilities | 3 |
| Carriers | 3 (CAR-01 SwiftHaul, CAR-02 Deccan Freight, CAR-03 BlueRoute) |
| Orders | 12 in the live Railway dataset (5 per region in the 20-order fixture) |
| SKUs | 20L, 30L, 50L kegs |

Carriers have a modeled `CostPerKegKmINR` (2.10 / 1.85 / 2.35) and a max load
(900 / 280 / 1200 kegs), all flagged `SyntheticRateFlag = Y`. **These are
synthetic modeled demo rates, not carrier quotes.**

## 3. The planning contract (what the user decided)

These were explicit owner decisions and they override anything older in the
git history:

1. **Empty kegs only.** The planner plans empty-keg fulfillment.
2. **Objective: maximize feasible on-time keg quantity first, then minimize
   modeled freight.** No source-role preference — maintenance facilities,
   distributors and breweries are all eligible. (Older "service-first" /
   role-priority handoffs in history are superseded; the default policy is
   `cost_service_optimal`.)
3. **Carriers arrange the vehicles.** The user rejected a universal
   "544-keg truck" rule: capacity is the carrier's concern. There is no
   fabricated fleet ownership, booking, reservation, dispatch, or live GPS.
   "Tracks" in the UI means **planned journeys** (persisted trips and stops),
   shown as schematic straight lines on a Leaflet map — not road routes.
4. **Split allocations are allowed.** Multiple sources per order and
   multiple trips are fine.
5. **Shortfalls must be clear.** Exceptions show uncovered kegs and
   on-time-infeasible orders; the exceptions queue is run-pinned.
6. **Honesty rules.**
   - Demo data, rates and distances are synthetic/modeled.
   - Unknown freight must never display or persist as ₹0 ("Not quoted").
   - A plan is a **proposal**: not reserved, not booked, not dispatched.
   - The Operations assistant is deterministic and grounded (no external LLM
     transmission of order/location data without explicit approval).

## 4. Architecture

### Data (Railway MySQL)

- Hosted MySQL instance, database `railway` (connection details live in the
  workspace `CREDS.md`, which is gitignored and never committed).
- **Seven source tables are read-only** and must not be modified:
  `FreightRoadDistance`, `KegOrder`, `ReportedInventory`, `dimCarrier`,
  `dimCustomer`, `dimProductSize` (plus the Metabase app database).
- Derived planning tables are `nubrix_poc_*`: `runs`, `run_pointer`,
  `snapshots`, `allocations`, `allocation_lines`, `candidate_evidence`,
  `trips`, `trip_stops`, `distance_matrix`.
- Active run pointer lives in `nubrix_poc_run_pointer`; the latest known
  active run was `RUN-20261206-160324-2861B8` (12 orders, 3,539 ordered,
  2,540 allocated, 999 uncovered, ₹1,515,538.5 modeled freight).
- An export of every table is in the workspace as `Railway_Database_Export.xlsx`.

### Planner (Python, `bin/nubrix/`)

| File | Role |
|---|---|
| `adapters.py` | `RailwayWarehouseAdapter` builds an immutable snapshot from Railway |
| `fulfillment_planner.py` | OR-Tools CP-SAT allocation (on-time kegs → modeled freight) |
| `trip_consolidator.py` | Consolidates allocations into planned trips/stops |
| `poc_storage.py` | Writes derived `nubrix_poc_*` tables, active-run pointer |
| `run_snapshot_pipeline.py` | End-to-end: snapshot → solve → persist |
| `solve_what_if.py`, `what_if_simulator.py` | Scenario re-solve on a copied snapshot |
| `snapshot_validator.py`, `validate_demo_dataset.py` | Contract checks |
| `domain_contract.py`, `gen_demo_dataset.py`, `demo_dataset.json` | Fixture + schema |
| `roi_model.py`, `grounded_ai.py`, `allocate_routes.py` | Supporting models |
| `test_*.py` | Python unit tests |

Run the Python tests with:

```bash
../.venv/bin/python -m unittest discover -s bin/nubrix -p "test_*.py" -q
```

### API (Clojure, `src/metabase/operations/`)

`api.clj` — authenticated `/api/operations/*` endpoints, all run-scoped:

- `GET /run`, `GET /overview`, `GET /orders`, `GET /orders/:order-id`,
  `GET /orders/:order-id/alternatives`, `GET /orders/:order-id/counterfactual`,
  `POST /orders/:order-id/override`, `GET /exceptions`, `GET /inventory`,
  `GET /scenarios/compare`, `POST /scenarios/run`, `POST /assistant`
- `GET /connections` — connector catalog: database gateways (real Metabase
  databases), the instance's own MCP server + Agent API harness, saved
  external connectors, and connector templates
- `POST /connections/mcp`, `DELETE /connections/mcp/:id`,
  `POST /connections/mcp/test`
- `POST /connections/rest`, `DELETE /connections/rest/:id`,
  `POST /connections/rest/test`
- `POST /connections/harness/test`
- `POST /connections/rest/detect-schema` — infer PostgreSQL column types from
  a pasted JSON sample (no outbound call)

`connectors.clj` — local connector store persisted to
`resources/nubrix/connectors.edn` (gitignored, secrets redacted on every
public response), http(s)-only URL validation, live MCP/REST probes, and the
harness describing the instance's MCP endpoint (`/api/metabase-mcp`) and
Agent API (`/api/agent`).

Backend tests: `test/metabase/operations/api_test.clj` (run on the VM with
`./bin/test-agent :only "[metabase.operations.api-test]"`; 6 tests / 29
assertions pass).

### Frontend (React 18 + Mantine, `frontend/src/metabase/operations/`)

Routes under `/operations/*` (lazy chunk `operations`):

| Route | Page | Purpose |
|---|---|---|
| `/operations/overview` | `ControlTowerPage` | KPIs, region breakdown, top exceptions, map |
| `/operations/orders` | `OrdersPage` | Order queue + per-order map pins + selected-order panel |
| `/operations/orders/:orderId` | `OrderDetailPage` | Journey, why-this-plan, alternatives, override |
| `/operations/exceptions` | `ExceptionsPage` | Shortfall triage |
| `/operations/inventory` | `InventoryPage` | Network inventory by facility |
| `/operations/scenarios` | `ScenariosPage` | Policy comparison + what-if simulation |
| `/operations/connections` | `ConnectionsPage` | Database gateway / MCP / REST connectors + schema auto-detect |

Components: `FulfillmentMap.tsx` (Leaflet), `OpsCopilotPanel.tsx`,
`SelectedOrderPanel.tsx`, `SimulationBanner.tsx`, `StatusBadge.tsx`.
The nav rail entry lives in `nav/containers/PbiRail/PbiRail.tsx`.

Frontend checks:

```bash
bun run type-check-pure
bun run test-unit-keep-cljs --testPathPatterns='operations\.unit\.spec' \
  --modulePathIgnorePatterns='<rootDir>/.claude/worktrees/'
bun run build-release:js   # production bundle → resources/frontend_client/app/dist
```

## 5. The Connections feature (Phase 1 enterprise architecture)

From the Sanjeev architecture call, Phase 1 has three pillars:

1. **On-premises deployment** — platform runs in the customer's own cloud,
   data never leaves the boundary.
2. **Model-agnostic** — any approved LLM via secure API.
3. **Tool ecosystem connectivity** — existing enterprise tools connected via
   **MCP** (for MCP-capable tools) or **REST API** (for legacy tools), plus
   **database gateways** for databases.

The meeting asked for a working placeholder / auto-detect implementation by
the next call. That became:

- **Database gateway** — lists the real Metabase databases (live:
  `MicroStar Railway`, engine `mysql`).
- **MCP** — the instance's own MCP server + Agent API harness, plus an
  enterprise MCP catalog of templates (Slack, GitHub, …) that stay
  "template" until an admin saves a real customer URL.
- **REST API** — starter templates plus a working **auto-detect schema**:
  paste a JSON sample payload; it infers snake_case column names and
  PostgreSQL types (`bigint`, `double precision`, `boolean`, `date`,
  `timestamptz`, `text`), flattens nested objects one level, stores deeper
  nesting as `jsonb`, marks nullability, and emits `CREATE TABLE` DDL.
  No outbound network call is made from the page.

Design constraints kept: no arbitrary-scheme URLs (http/https only), secrets
never returned in public responses, local EDN store gitignored.

## 6. Design and tooling decisions

- The user asked for an immersive, distinctive control tower and pointed at
  Astryx, Hallmark, Unslop and Hairline. **None were installed**: Astryx
  requires React 19 (this repo is React 18 + Mantine), Hallmark/Unslop are
  design guidance, Hairline is an optional illustration library. Their
  principles were applied directly instead.
- An attempt to route implementation through Antigravity was denied by a
  permission check; it was not bypassed. Work proceeded locally.
- Leaflet map lines are schematic, not road routes; OpenStreetMap tiles are
  used.
- Known UI gaps noted during review: the order detail page does not consume
  `selected`; alternates are detail-only; the map line contract is straight
  endpoints; multiple alternates from one source collapse; alternates error
  handling is silent; no synchronized-interaction tests.

## 7. Environment and deployment

| Thing | Value |
|---|---|
| GitHub repo | `https://github.com/ReviveAnalyticsPvtLtd/metabase.git` |
| Canonical branch | `mvp/enterprise-readiness` |
| VPS | SSH access details are in the workspace `CREDS.md` (not committed) |
| VPS path | the app checkout on the VM (see `CREDS.md` for the host/user) |
| Service | systemd `metabase-dev.service` (Clojure `-M:run`, `Restart=always`), port 3000 |
| Reverse proxy | Caddy → the Metabase app on port 3000 |
| App database | PostgreSQL 16 `nubrixai` on the VPS |
| Railway MySQL | the hosted MySQL instance, db `railway` |
| Credentials | `CREDS.md` in the workspace folder (outside the repo; also listed in `.gitignore` so a copy inside the repo is never committed) |

Deploy procedure used:

1. Build JS locally: `bun run build-release:js` → `resources/frontend_client/app/dist`
2. Upload changed source files + new hashed dist assets + `resources/frontend_client/index.html`
3. Restart the service (the JVM caches `index.html` and the Clojure source).
   `sudo` needs a password that automation cannot supply, so the restart is
   done by sending `TERM` to the service's main PID as the service user;
   systemd `Restart=always` brings it back. Verify with
   `curl -H 'X-Forwarded-Proto: https' http://127.0.0.1:3000/api/health`.
4. The VM's origin fetch refspec was fixed to all branches
   (`+refs/heads/*:refs/remotes/origin/*`); it used to fetch only `dev-rauhan`.

## 8. State of the three copies (as of 2026-12-27)

All three are identical at commit `1057985696` (tree `f8158b93`), branch
`mvp/enterprise-readiness`, tracked tree clean:

- **Local**: `/Users/apple/Downloads/Metabase Clone/metabase`
- **GitHub origin**: `mvp/enterprise-readiness`
- **VM**: the app checkout on the VM, service active and healthy

Local untracked extras (not in git, not in a fresh clone): `video/`,
`digest.txt`, `bin/nubrix/pre_drop_ddl_backup.json`,
`bin/nubrix/reset_execution_log.json`.

The VM's built `resources/frontend_client/app/dist` (gitignored) is the
Dec 24 build and is what the live site serves.

## 9. History summary (what happened, in order)

1. **Foundation** — Metabase fork rebranded to NubrixAI; MicroStar operations
   workspace (Control Tower, orders, exceptions, inventory, scenarios)
   built on the Railway dataset; planner hardened over many commits
   (service-first → cost-first objective, immutable snapshots, trip
   consolidation, explainability, counterfactuals, run pinning).
2. **UI/design pass** — control tower, map pins per order, selected-order
   panel, planned journeys, honesty banners, synthetic-rate attestation,
   carrier-arranged capacity (no 544 rule), 4-region demo fixture.
3. **Connections page** (Dec 23, `c7b30707c2`) — database gateway / MCP /
   REST tabs + `detect-schema` endpoint; first version.
4. **Connector store** (Dec 24, `4bd3756699`) — persisted EDN store, live
   MCP/REST probes, harness panel, save/remove/test endpoints.
5. **VM sync** (Dec 27, `58df2c486d`) — captured the VM's live working tree
   (old divergent checkout + ~95 modified + untracked work:
   NubrixAI rebrand assets, PbiRail, VM-only components, search page-title
   tweaks, `bin/nubrix`) as a commit on top of the mvp branch, excluding the
   secret store and junk; restored 12 mvp-only files; renamed the VM branch
   to `mvp/enterprise-readiness`.
6. **Hygiene** (Dec 27, `1057985696`) — `CREDS.md` added to `.gitignore`.

## 10. Open items / known limitations

- Real connector *configuration* (saving a customer MCP/REST endpoint with
  credentials) is implemented but has not been exercised against a real
  external endpoint in this workspace.
- The Railway database still holds the 12-order dataset; replacing it with
  a newer fixture was requested earlier but never completed (the destructive
  reset script `bin/nubrix/execute_reset.py` must not be run casually).
- No dedicated backend operations API tests beyond
  `metabase.operations.api-test`.
- The plan is a proposal only — nothing is reserved, booked or dispatched.
- LLM provider configuration exists in Metabase, but the Operations assistant
  endpoint is deterministic and does not call it.

## 11. Where to look first

- `src/metabase/operations/api.clj` — all operations endpoints
- `src/metabase/operations/connectors.clj` — connector store + probes
- `bin/nubrix/fulfillment_planner.py` — the optimizer
- `bin/nubrix/poc_storage.py` — derived tables + active run pointer
- `frontend/src/metabase/operations/` — the whole UI
- `bin/nubrix/demo_dataset.json` — the 20-order fixture
- `Railway_Database_Export.xlsx` (workspace) — snapshot of the live DB

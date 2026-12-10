# Past "Build an HTTP/JSON API to Spec" Competitions: Practice Problems, Grading Patterns, Failure Modes

Scope: Code Samurai (BD), other South Asian tech-fest API hackathons, Rinha de Backend (BR, 2023-2025), grader behaviours, and lessons learned. Primary sources were read directly where possible: official statement PDFs, official repos, and results tables. The PDFs were retrieved from team repos with `gh` and converted with `pdftotext`. Statistics marked "computed" were counted by me from the official results tables.

---

## Q1. Code Samurai (Bangladesh) preliminary rounds: problem statements, grading, edge cases, GitHub material

### Takeaway
The only Code Samurai edition I could confirm with an API-to-spec preliminary is **Code Samurai 2024** (prelim on 9 Feb 2024, 4 hours). Its problem was **"Samurai Train Services"**: users and wallets, stations, trains with stop schedules, ticket purchase with the cheapest route (train changes allowed), and route planning optimised for cost or time. Teams submitted a zipped Docker/compose project, served on port 8000, that had to start with an empty DB. A mandatory mock round (a Books CRUD/search API) came a week earlier. The full official statement PDF, about ten team solutions and one team-built "judge" script are public on GitHub. The organisers were DU CSE and BJIT, not DSi/BUET. The 2019 and 2022 editions used different formats. I found no 2023 or 2025 edition.

### Cited Findings

#### Editions, organisers, timeline
- Code Samurai 2024 was run by Dhaka University's CSE department in partnership with BJIT. Key dates: registration 10 Dec 2023 to 29 Jan 2024; Q&A on problem settings 31 Jan 2024; mock contest 2 Feb 2024, 4-7 PM, **"Mandatory for Preliminary Round eligibility"**; preliminary 9 Feb 2024, 4-8 PM; final 10-11 May 2024. Teams were told to know "REST API development, JSON, database management and server deployment". — [codesamuraibd.net guideline](https://codesamuraibd.net/public/hackathon-guideline); [codesamuraibd.net](https://codesamuraibd.net/)
- The sources disagree on how many teams advanced:
  - BSS News: 120 teams to the first part of the final stage, then the top 40 to the onsite final. — [BSS News](https://www.bssnews.net/news/162118)
  - Official guideline: around 90-100 teams. — [guideline](https://codesamuraibd.net/public/hackathon-guideline)
  - A participant's account: about 300 teams in round 1, about 90 advanced. — [abdullahalmahmud.com/hackathon](https://www.abdullahalmahmud.com/hackathon)
  - The Observer: a secondary selection on 23 Mar, and 46 teams from 27 universities reached the final. — [Observer BD](https://www.observerbd.com/news/471905)
- The 2024 final stage was a multi-week full-stack build, not API grading. The task was "EcoSync", a waste-management system for Dhaka North City Corporation. The champion was SUST team DefineCoders. — [definecoder/CS24-p2-define-coders](https://github.com/definecoder/CS24-p2-define-coders); [Quantum-Guys/EcoSync](https://github.com/Quantum-Guys/EcoSync)
- **2019 edition (not an API format):** DU + BJIT set six routing problems on Dhaka road, metro and bus datasets. The required outputs were KML files plus text directions, and teams used Dijkstra variants. — [zarif98sjs/Route-de-Dhaka](https://github.com/zarif98sjs/Route-de-Dhaka) (contains "Code Samurai 2019 - Problem Set.pdf"); [Ashik590/Code-Samurai-2019-Problem](https://github.com/Ashik590/Code-Samurai-2019-Problem)
- **2022 edition:** the task was "public project planning", starting with loading `projects.csv` and `proposals.csv` into a database. Format and grading are not documented in the repo. — [BrickedSoft/public_project_planning_codesamurai2022](https://github.com/BrickedSoft/public_project_planning_codesamurai2022)

#### 2024 preliminary: full spec ("[Updated] Preliminary Round Problem Statement.pdf", 8 pages)
Source for every bullet in this subsection: [official statement PDF in fahadPathan7/CodeSamurai-Preli](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
- **Data models:**
  - User: `user_id` int, `user_name` string, `balance` int.
  - Station: `station_id` int, `station_name` string, `longitude` float, `latitude` float.
  - Train: `train_id`, `train_name`, `capacity`, plus a `stops[]` list. Each stop has `station_id`, `arrival_time` ("hh:mm" 24-hour or null), `departure_time` ("hh:mm" or null) and `fare` (int, fare from the previous stop).
  - Stop rules: the first stop has fare 0 and arrival null; the last stop has departure null; every train has at least 2 stops; a train may visit the same station several times.
- **Endpoints and contracts:**
  - `POST /api/users` returns 201 and echoes the user.
  - `POST /api/stations` returns 201 and echoes the station.
  - `POST /api/trains` returns 201 with a **derived** object, not an echo: `{train_id, train_name, capacity, service_start, service_ends, num_stations}`.
  - `GET /api/stations` returns 200 `{"stations":[...]}` sorted by `station_id` ascending. An empty list `{"stations": []}` still counts as success.
  - `GET /api/stations/{station_id}/trains` returns 200 `{station_id, trains:[{train_id, arrival_time, departure_time}]}`.
    - Sort by departure_time ascending, then arrival_time ascending, **with nulls before times**, then train_id ascending.
    - Unknown station: 404 `{"message": "station with id: {station_id} was not found"}`.
  - `GET /api/wallets/{wallet_id}` returns 200 `{wallet_id, balance, wallet_user:{user_id, user_name}}`. The wallet ID equals the user ID. Unknown wallet: 404 `"wallet with id: {wallet_id} was not found"`.
  - `PUT /api/wallets/{wallet_id}` with body `{"recharge": int}` returns 200 and the updated wallet.
    - Recharge outside 100-10000: 400 `{"message": "invalid amount: {recharge_amount}"}`.
    - Unknown wallet: 404.
  - `POST /api/tickets` takes `{wallet_id, time_after:"hh:mm", station_from, station_to}`. It returns 201 `{ticket_id, wallet_id, balance, stations:[{station_id, train_id, arrival_time, departure_time}]}`.
    - Cheapest fare; changing trains is allowed; the trip must finish the same day.
    - Insufficient balance: 402 `{"message": "recharge amount: {shortage_amount} to purchase the ticket"}`.
    - Unreachable destination: 403 `{"message": "no ticket available for station: {station_from} to station: {station_to}"}`.
  - `GET /api/routes?from={id}&to={id}&optimize={cost|time}` returns 200 `{total_cost, total_time (minutes), stations:[...]}`. Unreachable: 403 `"no routes available from station: {from} to station: {to}"`.
- **Scope and scoring hints:**
  - Out of scope: external wallets and login/auth. "Managing concurrency is not included in the current scope."
  - "We anticipate the implementation of an optimized algorithm for calculating routes."
  - "Partial scoring will be awarded if your API fails to find an optimal route." Also: "Sub-optimal solutions may be awarded with partial scores."
- **Submission rules ("Dos and Don'ts"):**
  - The zip must contain a `readme.md` with team name, institution and member emails. Instructions in it "will not [be used] in the judging process".
  - The Dockerfile and docker-compose file must be in the root.
  - "Make sure your dockerfile launches the application with an empty database."
  - Environment variables go in `.env` and must be mentioned in the Dockerfile.
  - Use `compose.yaml` for local dependencies; `.dockerignore` is optional.
  - "**We will use port 8000**."
  - "**DO NOT explicitly declare a custom network in your docker compose file.**"
- **Inconsistencies and traps inside the official statement:**
  - The PUT-wallet example response uses `"wallet_balance": 250`, but the response model says `balance`.
  - The route-planning example ends with `"train_id": null` at the last station, while the ticket example shows `train_id: 2` there.
  - Several example bodies contain trailing commas, which is invalid JSON.
  - Examples list `departure_time` before `arrival_time`.
  - The filename says "[Updated]", which suggests the statement was revised.

#### Mock round (2 Feb 2024): "Books" API
- The official sample problem is hosted in a Google Drive folder linked from the guideline page: [Drive folder](https://drive.google.com/drive/folders/1EnQkIiU6f974GlmM-VO_bWdBEBVlYQPR). I did not open it.
- Team code implies the following spec (inferred, not the official text):
  - Book fields: `id, title, author, genre, price`.
  - `POST /api/books` returns 201.
  - `PUT /api/books/{id}` and `GET /api/books/{id}` return 200, or 404 `{"message": "book with id: {id} was not found"}`.
  - `GET /api/books` returns `{"books":[...]}`, with filter params `title/author/genre` and `sort` + `order=ASC|DESC`.
  - Sources: [Sadman-Mehrab mock controller](https://github.com/Sadman-Mehrab/code-samurai-2024/tree/main/code-samurai-mock); [FarhanaIslamSaima/codesamurai apiController.js](https://github.com/FarhanaIslamSaima/codesamurai)

#### Public team repos (practice solutions) and a local judge harness
- **Team-built judge, closest to the organiser workflow:** [hepnox/codesamurai-preli](https://github.com/hepnox/codesamurai-preli) (Express + Prisma). Its `judge.sh` does the following:
  1. `git archive` the repo into a zip, then unzip it.
  2. Run `docker compose down`, then `docker compose up -d --build`.
  3. Run `npm test`, then `docker compose down`.
  - `npm test` runs `prisma migrate reset -f` first, so every run starts from a fresh DB.
  - `test/api.test.js` uses Node's built-in `node:test`. It sends `fetch` requests to `http://localhost:8000` and checks `assert.deepStrictEqual({status, body}, expected)`.
  - The ordered cases live in `test/data.js`; there are also `test/api.http` and Dijkstra/Floyd utilities.
- Other full preliminary solutions:
  - [hyadess/Code-Samurai-Preliminary-Round](https://github.com/hyadess/Code-Samurai-Preliminary-Round): BUET team; Node with an SQL `init.sql`; route, ticket and wallet controllers.
  - [tmdh/preli-cs24](https://github.com/tmdh/preli-cs24): CUET team; `src/dij.js` Dijkstra.
  - [fahadPathan7/CodeSamurai-Preli](https://github.com/fahadPathan7/CodeSamurai-Preli): Go; includes the statement PDF; run with `docker build ... && docker run -p 8000:8000`.
  - [jsureka/CodeSamurai.API](https://github.com/jsureka/CodeSamurai.API): .NET + MongoDB.
  - [smammahdi/Code_Samurai_2024_Preliminary_Round](https://github.com/smammahdi/Code_Samurai_2024_Preliminary_Round): Node + SQL `database.sql`.
  - [motiullahsajit/CodeSamurai-Preliminary](https://github.com/motiullahsajit/CodeSamurai-Preliminary).
  - [abuhasan60a2/CUET_ACCESS_DENIED_CODE_SAMURAI](https://github.com/abuhasan60a2/CUET_ACCESS_DENIED_CODE_SAMURAI).
  - [Ajor-Saha/CodeSam-Preliminary-Contest-2024](https://github.com/Ajor-Saha/CodeSam-Preliminary-Contest-2024): partial; stations and users only.
  - [Sadman-Mehrab/code-samurai-2024](https://github.com/Sadman-Mehrab/code-samurai-2024): Express + MongoDB; mock + preliminary; the preliminary covers stations, trains, users and wallets but **no ticket or route** endpoints.
  - [Apurbo5057/Code-Samurai-Preliminary-Contest-](https://github.com/Apurbo5057/Code-Samurai-Preliminary-Contest-): a full re-implementation pushed Nov 2026.

#### Failure patterns visible in public team code (how these scored is unknown)
- Sadman-Mehrab mock `getBooks`:
  - It sorts by `createdAt` descending instead of by ID.
  - It returns raw Mongoose documents, which adds `_id`, `__v` and timestamps to the body.
  - On create it returns 400 with `error.message`.
  - [bookController.js](https://github.com/Sadman-Mehrab/code-samurai-2024/blob/main/code-samurai-mock/controllers/bookController.js)
- FarhanaIslamSaima mock:
  - `GET /api/books/{id}` returns an **array** instead of an object.
  - The 404 body is a bare JSON string (`"message:book with 1 not found"`) rather than `{"message": ...}`.
  - `save()` is not awaited, and the response echoes `req.body`.
  - The "update" handler never updates.
  - [apiController.js](https://github.com/FarhanaIslamSaima/codesamurai)

### Inferences
- The grader evidently builds state through earlier POSTs: users, stations and trains are created first, then wallets, tickets and routes are queried. That is why the statement demands an empty DB at launch. Treat each test run as "fresh container, ordered scenario", the same pattern the hepnox judge reproduces.
- Exact message strings with interpolated request values, explicit tie-break orders and "null first" rules strongly suggest the grader compares status and body content exactly. Team harnesses assumed deep equality, so extra keys from an ORM (such as `_id`) or wrong wrapper shapes would likely fail.
- The statement explicitly puts concurrency out of scope, which points to sequential functional tests. Algorithmic optimality (cheapest or fastest path in a time-dependent graph with transfers) was the main differentiator, with partial credit available.
- Where the spec contradicts itself (`balance` vs `wallet_balance`), teams had to guess or ask in the Q&A. Watch for an "[Updated]" statement and clarifications during the event.

### Gaps
- I found no official grader code, scoring breakdown, hidden-test count or result table for the 2024 preliminary. It is unknown whether key order, extra fields or float formatting (for example `23.733330` vs `23.73333`) affected scoring.
- I found no evidence of a "Code Samurai" run by DSi with BUET, and no 2023 or 2025 edition. The 2024 edition's registration opened in Dec 2023, which may explain a "2023" label. If the brief means a different event (for example a DSi-sponsored BUET contest), it needs a separate search.
- The official mock statement (Drive) and the 2018/2022 formats were not verified.
- I found no participant post-mortems describing which edge cases failed in the 2024 preliminary.

---

## Q2. Other South Asian tech-fest API hackathons with automated HTTP grading, and similar international formats

### Takeaway
The closest recent analogue is the **BUP CSE Fest 2026 Hackathon online preliminary** (Bangladesh University of Professionals, Sept 2026, 4 hours), whose official Participant Guide & Evaluation Rubric is public in a team repo. Teams had to deploy a public HTTP API (`GET /health` and `POST /optimize-energy`) in which an LLM interprets operator notes, deterministic guardrails validate the result, and an optimizer builds a 24-hour plan. Automated hidden tests decided all 100 points, with explicit timeouts, p95 latency tiers, health readiness and Docker-fallback checks. Other Bangladeshi analogues: the **BUET CSE Fest 2026 preliminary** (a "FrostByte" cold-chain logistics validation API on port 8000 with `/health`) and the **KUET BitFest 2025 preliminary** ("Mofa's Kitchen Buddy" API with an LLM chatbot). Internationally, Rinha de Backend (Q3) is the best-documented automated format.

### Cited Findings

#### BUP CSE Fest 2026: Online Preliminary "GridWise" (LLM + optimizer API). Official guide PDF
Source for every bullet in this subsection unless noted: [BUP_CSE_FEST_2026_Participant_Guide_&_Evaluation_Rubric_GridWise_LLM.pdf (in abdullahalyf/bup-hackathon-preli)](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Format:**
  - Window: 7:00-11:00 PM (4 hours).
  - Required service: one "Deployed Public HTTP API" exposing `GET /health` and `POST /optimize-energy`.
  - An LLM is mandatory for interpreting `operator_notes`.
  - Document pack: Problem Statement, Participant Guide, and a Public Sample Cases JSON. "Public cases are references, not the hidden judge set."
- **Deliverables:**
  - A working public endpoint.
  - A GitHub repo, created after the question reveal, private during the event and public after the deadline.
  - A self-contained README.
  - A **Docker fallback image** with a pullable registry reference and exact tag or digest. It must "expose the documented service port, bind to 0.0.0.0, and must not contain baked-in secrets".
  - A video of at most 3 minutes, used only as a tie-break.
- **Judge access:**
  - "No login, dashboard access, manual approval, VPN, or private-network access".
  - JSON in and out "using the exact endpoint names and fields".
  - The service "must remain reachable throughout the evaluation window, including repeated LLM-backed requests".
- **Scoring (100 points, all automated or fixed-criteria):**

  | Category | Points | Breakdown |
  | --- | --- | --- |
  | LLM Directive Interpretation | 25 | 5 relevance/no_op + 5 type + 5 hours + 5 numeric values/shape + 5 paraphrase robustness |
  | Directive Application & Constraint Correctness | 25 | Rule-following of the returned plan |
  | Optimization Quality | 10 | `min(1, organizer_optimal_cost / team_cost)`, averaged |
  | API Contract & Schema | 10 | 2 endpoints/status behaviour + 2 request validation + 3 interpretation schema/order/types + 3 top-level schema and `scenario_id` echo |
  | Performance & Reliability | 10 | 2 health readiness + 3 p95 latency + 3 valid-request stability/failure rate + 2 malformed-input/model-provider failure handling and secret safety |
  | Deployment & Docker Fallback | 10 | 3 live endpoint reachability + 4 pullable image reaching `/health` + 2 clean startup + 1 no judge debugging |
  | Documentation & Local Reproducibility | 10 | — |

- **Hard operational thresholds:**
  - `GET /health` must return `{"status":"ok"}` **within 60 seconds of service start**.
  - `POST /optimize-energy` must **complete within 30 seconds**; slower responses count as failures.
  - p95 tiers: 5 s or less earns 3/3; over 5-15 s 2/3; over 15-30 s 1/3; over 30 s 0/3.
  - "Valid requests should not return 5xx, invalid JSON, or no response."
  - Malformed input gets "a controlled error or safe failure; do not crash or invent an unsupported directive".
  - Numeric tolerance: absolute 0.01.
- **Hidden tests:**
  - "The exact hidden case list, wording, distribution, and expected answers will not be published."
  - Notes are paraphrased, and demand, solar, tariff and battery values vary.
  - "Teams should not hard-code public phrases." "Hard-coded phrase matching as the sole interpreter" is "Not compliant".
  - "Equivalent valid optimal schedules are accepted."
  - The judge "independently replays" the plan; "hourly_plan is the source of truth for totals."
- **Hosted-model responsibility:**
  - Teams "are responsible for keys, quota, rate limits, and provider availability. Judges are not expected to repair an unavailable dependency. A local or backup model is allowed."
- **AI coding assistants are permitted:** "core architecture and logic should be the team's own work. Credit all external tools." Team repos show agent tooling:
  - [abdullahalyf/bup-hackathon-preli](https://github.com/abdullahalyf/bup-hackathon-preli) has `AGENTS.md`, `CLAUDE.md` and `docs/CODEX_TEAM_SETUP_PROMPT.md`.
  - [mdhabibullahmahmudncs13/BUP-Hackathon-Preliminary-Round](https://github.com/mdhabibullahmahmudncs13/BUP-Hackathon-Preliminary-Round) has a `.agents/` directory and a FastAPI + PuLP/CBC stack.
- **Public sample pack:** [`data/public_samples.json`](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/data/public_samples.json), version 2.0, `case_count: 10`. Each case includes the expected interpretation and one valid optimal reference schedule. It says: "Do not hard-code public note wording, case IDs, numeric values, or reference schedules."
- **Team-derived contract (the team's reading of the unseen Problem Statement, not official):** [docs/CONTRACTS.md](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/CONTRACTS.md)
  - The response has exactly seven keys in a fixed order.
  - Malformed JSON returns 400 `{"error":"..."}`.
  - Unexpected failure returns 500 `{"error":"internal error"}`.
  - Time windows include the start hour and exclude the end hour (1-3 PM maps to `[13,14]`).
  - The judge replays energy balance with a 0.01 tolerance.
- **Participation:** a GitHub search shows dozens of team repos created on 2026-09-18 (for example IUT and NITER teams). Examples: [rezwan-ahmed-l7/Gridwise-LLM-BUP-Hackathon](https://github.com/rezwan-ahmed-l7/Gridwise-LLM-BUP-Hackathon) and [rafidahad/gridwise-bup-cse-fest-2026](https://github.com/rafidahad/gridwise-bup-cse-fest-2026).

#### BUET CSE Fest 2026: Hackathon Preliminary "FrostByte Logistics"
- This was a cold-chain logistics **validation API**:
  - CRUD endpoints: `POST/GET /locations`, `/products`, `/storage-units`, `/routes`, `/demands`.
  - `GET /network/summary`.
  - Critical validators: `POST /temps/validate` (temperature compatibility) and `POST /network/validate` (capacity).
  - Served on port 8000 with `GET /health`; "The platform will start with an empty database".
  - The repo includes a GitHub Actions workflow `automate_tests.yaml` (unit tests, Docker build verification, integration tests).
  - Source: [nowsadmunna/BuetCseFestHackathonPreli2026 README](https://github.com/nowsadmunna/BuetCseFestHackathonPreli2026), repo created 2026-01-23.
- Earlier BUET CSE Fest hackathons were onsite 24-hour sprints with DevOps, "API & Cloud Services" and Web3 tracks. — [BUET CSE outreach](https://cse.buet.ac.bd/home/outreach). Example: a 2024 "Train-Ticket-Booking-System" microservice project. — [ChyYasir/Train-Ticket-Booking-System](https://github.com/ChyYasir/Train-Ticket-Booking-System)

#### KUET BitFest 2025: Hackathon Preliminary (Dec 2024)
- Challenge 1 was a Banglish-to-Bangla transliteration model (ML).
- Challenge 2 was the "Mofa's Kitchen Buddy" REST API:
  - Ingredient CRUD (`/api/ingredients`) and recipes (`/api/recipes`).
  - `/api/chatbot` takes `{preference, available_ingredients}` and returns LLM recipe suggestions.
  - Teams documented their own endpoint designs, which suggests the API surface was not a fixed spec.
  - Sources: [CodeWithIsmail/KUET-Hackathon-Preliminary-Round-BitFest-2025](https://github.com/CodeWithIsmail/KUET-Hackathon-Preliminary-Round-BitFest-2025); [MahirHamiAbrar/BitfestTeamExpelledSolutions](https://github.com/MahirHamiAbrar/BitfestTeamExpelledSolutions); [yeakiniqra/kuetBitfest-Hackathon-Preli](https://github.com/yeakiniqra/kuetBitfest-Hackathon-Preli)

#### International analogues
- **Rinha de Backend (Brazil):** fixed HTTP spec, docker-compose under CPU/RAM caps, automated Gatling (2023/2024) or k6 (2025) load tests, and published per-participant results. Details are in Q3. — [rinha-de-backend-2025](https://github.com/zanfranceschi/rinha-de-backend-2025)
- **TechEmpower Framework Benchmarks:** spec'd test types verified automatically.
  - All test types require `Server` and `Date` response headers, plus `Content-Length` or `Transfer-Encoding`.
  - The JSON test must return `{"message":"Hello, World!"}` with `Content-Type: application/json` from a freshly instantiated object.
  - [TFB wiki: Framework Tests Overview](https://github.com/TechEmpower/FrameworkBenchmarks/wiki/Project-Information-Framework-Tests-Overview)

#### Practice catalogue (all events)

| Event / year | Problem | Spec / test material | Notes |
| --- | --- | --- | --- |
| Code Samurai 2024 prelim | Samurai Train Services (users, wallets, stations, trains, tickets, cost/time routing) | [Official statement PDF](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf); [team judge + tests](https://github.com/hepnox/codesamurai-preli) | Port 8000, Docker zip, empty DB, exact messages, 400/402/403/404 |
| Code Samurai 2024 mock | Books CRUD + filter/sort | [Drive folder](https://drive.google.com/drive/folders/1EnQkIiU6f974GlmM-VO_bWdBEBVlYQPR); [team impl](https://github.com/Sadman-Mehrab/code-samurai-2024) | Good 1-hour warm-up |
| Code Samurai 2019 | Dhaka routing (6 problems, KML output) | [Problem set PDF repo](https://github.com/zarif98sjs/Route-de-Dhaka) | Algorithmic practice, not HTTP |
| BUP CSE Fest 2026 prelim | GridWise: LLM directive extraction + 24-hour energy MILP | [Guide/rubric PDF](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf); [10 public cases](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/data/public_samples.json) | Public deploy, 30 s timeout, p95 tiers, Docker fallback |
| BUET CSE Fest 2026 prelim | FrostByte cold-chain validation API | [team repo/README](https://github.com/nowsadmunna/BuetCseFestHackathonPreli2026) | Port 8000, /health, CI workflow |
| KUET BitFest 2025 prelim | Kitchen Buddy API + LLM chatbot | [team repo](https://github.com/CodeWithIsmail/KUET-Hackathon-Preliminary-Round-BitFest-2025) | Looser spec |
| Rinha 2023 | People API (create/get/search) | [INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md); [stress-test](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/tree/main/stress-test) | 422 vs 400 semantics, Location header |
| Rinha 2024 | Credits/debits with concurrency | [README spec](https://github.com/zanfranceschi/rinha-de-backend-2024-q1); [Gatling load-test + run scripts](https://github.com/zanfranceschi/rinha-de-backend-2024-q1/tree/main/load-test) | 1.5 CPU/550 MB, 98% < 250 ms SLA |
| Rinha 2025 | Payment intermediary with flaky upstreams | [INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md); [k6 rinha-test + payment-processor compose](https://github.com/zanfranceschi/rinha-de-backend-2025) | 1.5 CPU/350 MB, p99 bonus, consistency audit |

### Inferences
- BD tech-fest preliminaries in 2026 have moved from "build CRUD to spec" (Code Samurai 2024) to "**publicly deployed API + LLM-in-the-loop + deterministic validation + hidden paraphrased tests + latency/reliability points**" (BUP 2026). The BUP rubric is the most explicit public example of how such a grader allocates points. It is the best template to rehearse against: exact schema, health readiness, p95 under 5 s, zero 5xx, Docker fallback.
- In the BUP rubric, Performance & Reliability plus Deployment come to 20% of the score, and a missing or sleeping endpoint can also zero the functional categories. Uptime during the evaluation window is therefore worth more than optimisation polish (Optimization Quality is only 10%).

### Gaps
- I found no published results, grader code or post-mortems for BUP CSE Fest 2026, BUET CSE Fest 2026 or KUET BitFest 2025. The BUP **Problem Statement** PDF itself was not located; only the guide and samples were.
- No API-graded preliminaries were found for IUT, SUST, NSU or KUET beyond the above. IUT and NITER teams appear as BUP participants. Company take-home graders (HackerRank REST projects, CodeCrafters) were not researched in this pass.

---

## Q3. Rinha de Backend (2023, 2024, 2025): rules, load tests, top stacks, and lessons for tiny resources

### Takeaway
Each edition fixed an HTTP spec and required a docker-compose setup: a load balancer on port 9999, two or more API instances, and (in 2023/2024) a database, all under a total cap. The caps were 1.5 CPU with 3 GB RAM (2023), 550 MB (2024) and 350 MB (2025). An automated load test then scored persisted records (2023), SLA plus consistency fines (2024), or profit plus p99 bonus minus consistency fines (2025). Winners came from many languages: Rust in 2023; many tied perfect scores in 2024; Node/TypeScript, .NET and Go at the top in 2025. What separated entries was architecture: one DB round-trip per request or in-memory state, Unix sockets, small fixed pools, CPU given to the hot path, async/batched writes, and fast startup. The biggest losses came from failing to start, data races and CPU starvation.

### Cited Findings

#### 2023 (first edition): "pessoas" API
- Dates: 28 Jul to 25 Aug 2023.
- Endpoints:
  - `POST /pessoas` returns 201 with a `Location: /pessoas/{id}` header (UUID).
  - `GET /pessoas/{id}` returns 200 or 404.
  - `GET /pessoas?t=term` searches `apelido`, `nome` and `stack`, returns up to 50 results, and **always returns 200**, including when empty. A missing `t` returns 400.
  - `GET /contagem-pessoas` returns a plain-text count. It is not load-tested, but "do not use cache or eventually consistent" materialisation.
  - [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md)
- Validation semantics: invalid requests return **422**, and syntactically invalid ones (wrong types) return **400**. Error body content is free. — [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md)
- Topology: Gatling → nginx (round robin) → 2 API instances → Postgres, MySQL or MongoDB (mandatory). Caching was allowed, but all records had to reach disk eventually. Port 9999. — [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md)
- Caps: 1.5 CPU and 3 GB total. Ranking: "the API with the most records in the DB" ("simple and unrealistic"). Tests ran on an AWS EC2 instance. — [README](https://github.com/zanfranceschi/rinha-de-backend-2023-q3)
- Final top 3:
  - viniciusfonseca: 44,936 people, p99 17,418 ms.
  - h4nkb31f0ng: 44,270.
  - grupo-2a: 44,200.
  - [README results](https://github.com/zanfranceschi/rinha-de-backend-2023-q3)
- First phase (computed from the README table): 51 entries persisted at least one record; **39 entries scored 0**, one of them disqualified. — [README results](https://github.com/zanfranceschi/rinha-de-backend-2023-q3)
- Participant-reported load: Gatling ramped from 6 to 600 users/s over 3 minutes, a theoretical maximum of about 46,576 inserts. — [Glauco Marques, LinkedIn](https://pt.linkedin.com/pulse/rinha-back-end-2023-glauco-lauria-marques-filho-yv5rf)
- Winner stack: Rust + Actix Web + Tokio + Postgres (deadpool pool) + Redis + **Deadqueue (async queue for batch processing)** + nginx. — [participant README](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/participantes/viniciusfonseca/README.md); [source](https://github.com/viniciusfonseca/rinha-backend-rust)

#### 2024 (second edition): "crébitos" (credits/debits, concurrency control)
- Endpoints:
  - `POST /clientes/{id}/transacoes` with body `{valor (positive int, cents), tipo ("c"|"d"), descricao (1-10 chars)}` returns 200 `{limite, saldo}`.
  - A debit that would push the balance below `-limite` returns **422**, as do out-of-spec fields. A non-integer `valor` may return 422 or 400.
  - Unknown client returns **404**. The organiser joked that returning 200 or 204 for "not found" would make him cancel the Rinha forever.
  - `GET /clientes/{id}/extrato` returns `{saldo:{total, data_extrato, limite}, ultimas_transacoes:[up to 10, newest first]}`.
  - [README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- Seed data: five pre-registered clients with fixed limits, and **client 6 must not exist** (it is used for the 404 test). — [README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- Architecture minimum:
  - A round-robin load balancer on 9999 (any; HAProxy allowed).
  - 2 web instances.
  - A DB that is not primarily in-memory (no Redis-only storage).
  - Caps: **1.5 CPU and 550 MB total**.
  - Images must be public (Docker Hub) and built for linux/amd64.
  - [README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- Organiser lessons from 2023, stated in the 2024 rules:
  - "A common error in the previous edition was declaring images as if they were present locally."
  - The 2023 test started seconds after containers came up, and "not all services were ready". So in 2024 a pre-test script polled `GET /clientes/1/extrato` **for up to 40 s at 2 s intervals**.
  - 2023 "benefited from host mode" because "network virtualization became a bottleneck".
  - [README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- Scoring:
  - Every vendor starts with USD 100,000.
  - SLA fine of `(98 − % of responses under 250 ms with 200/422) × USD 1,000`.
  - USD 803.01 per response showing a balance inconsistency.
  - [RESULTADOS.md header](https://github.com/zanfranceschi/rinha-de-backend-2024-q1/blob/main/RESULTADOS.md)
- Outcomes (computed from RESULTADOS.md):
  - **687 entries**; **478 got the full USD 100,000**.
  - **136 paid SLA fines** and **138 paid inconsistency fines**.
  - 99 received under USD 50,000.
  - Language is not destiny: one author's Node entry paid a USD 5,440 fine, while the same author's Go and Bun entries paid USD 97,080 and USD 91,760.
  - [RESULTADOS.md](https://github.com/zanfranceschi/rinha-de-backend-2024-q1/blob/main/RESULTADOS.md)
- Example top technique (asfernandes, C++20, a perfect score in all three variants). Source for this item: [asfernandes blog](https://asfernandes.github.io/2024/03/10/rinha-backend-2024-q1)
  - HTTP and load balancing: the mongoose HTTP library behind **HAProxy in TCP mode** "for minimal overhead".
  - Postgres access: libpqxx over a **Unix domain socket**, found faster than TCP, using **unlogged** tables and an index on `(account_id, id desc)`.
  - Concurrency: 8 HTTP workers and 8 DB connections per instance.
  - Resource split: DB 0.5 CPU/390 MB; each API 0.2 CPU/50 MB; HAProxy 0.6 CPU/60 MB. The mimalloc allocator was used.
  - LMDB variant: an embedded memory-mapped key/value store shared by both API containers, using a named mutex and a shared PID namespace.
  - Measured lessons:
    - Tricks that helped on a 24-core machine sometimes hurt on a 4-core notebook, so he tuned on hardware like the grader's.
    - `network_mode: host` showed no benefit on his machines.
- Measured lessons from a 2026 replication lab (bigger host, "not comparable with the official ranking"). Source for this item: [GustavoRizzo/rinha-backend-2024](https://github.com/GustavoRizzo/rinha-backend-2024)
  - Load profile: 4 minutes, 61,503 requests, peak about 340 req/s.
  - Unix socket between nginx and the APIs: **2.9× throughput**, and run-to-run variance fell from 246% to 3.9%.
  - Persistent DB connections (Django `CONN_MAX_AGE`): **4.75×**.
  - Putting the **CPU quota on the APIs instead of the DB** cut p98 from 217 ms to 7 ms.
  - Under a cgroup quota, **1 worker per API beat 4** by 28-37%. Sync workers beat ASGI/async by 2.4-4.7× in Django.
  - Correctness came from one atomic `UPDATE ... SET saldo = saldo + v WHERE id = ? AND saldo + v >= -limite RETURNING saldo, limite`. Postgres's default READ COMMITTED "does **not** prevent lost update".
  - "The score saturates": once the SLA is met, extra speed earns nothing.
- Another participant avoided multiple DB calls by using a single stored procedure, and concluded the database is a "miracle worker". — [f-monteiro.com](https://f-monteiro.com/20240312.html)

#### 2025 (third edition): payment intermediary with unstable upstreams
- The task:
  - Forward `POST /payments` (`correlationId` UUID, `amount`) to a cheaper "default" processor or a pricier "fallback" processor. Either or **both** may degrade or fail at the same time.
  - Expose `GET /payments-summary?from&to`, which is audited periodically against the processors.
  - Each processor's `GET /payments/service-health` is limited to **1 call per 5 s** and returns HTTP 429 beyond that.
  - [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
- Scoring:
  - Score = profit.
  - Any inconsistency costs a **35% fine on total profit**.
  - p99 bonus = `(11 − p99_ms) × 2%`, so 1 ms earns 20%; no penalty above 11 ms.
  - p99 is computed over **all HTTP requests in the test**, including those to the processors.
  - All payments have the same amount.
  - [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
- Constraints:
  - At least 2 web instances behind a load balancer; public images.
  - **1.5 CPU and 350 MB total**; port 9999; linux-amd64.
  - **Bridge network only (host mode banned)**; no privileged mode; **no `replicas`**.
  - Deadline 2025-08-17.
  - [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
- Test environment: **k6 v1.1.0**, Docker 28.3.3, 4 vCPU AMD EPYC 7R32 (KVM). — [SPECTESTENV.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/SPECTESTENV.md)
- Final results:
  - **#1 ricassiocosta-node**: p99 2.55 ms, 17% bonus, profit 1,949,876.38.
  - #2 RuanPabloCR-Rruim: p99 2.09 ms, 18% bonus.
  - #3 lucas-laurentino-go: p99 2.18 ms.
  - [RESULTADOS_FINAIS.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/RESULTADOS_FINAIS.md)
- Outcomes (computed from RESULTADOS_FINAIS.md):
  - **402 ranked**; **250 paid the 35% inconsistency fine**.
  - 251 earned a p99 bonus; 217 had p99 of 5 ms or less; 151 had p99 over 11 ms.
  - A separate "Submissões com Erro" list records entries that failed to run.
  - [RESULTADOS_FINAIS.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/RESULTADOS_FINAIS.md)
- Conflict: a widely shared tweet lists the top 10 languages with **Elixir first**. — [@bmacabeus on X](https://x.com/bmacabeus/status/1958098661423943680). It is contradicted by the official final table, where Node/TypeScript is #1. The tweet likely reflects preview results; the repo also contains PREVIA_RESULTADOS.md.
- Top-3 stacks:
  - **#1**: TypeScript/Node.js + Fastify, Redis (queue + storage), "in-memory" messaging, nginx. Architecture: 2 backends that each run API + worker, plus a dedicated **HealthCheck worker** for the rate-limited health endpoint. — [participant README](https://github.com/zanfranceschi/rinha-de-backend-2025/tree/main/participantes/ricassiocosta-node); [source](https://github.com/ricassiocosta/backend-para-rinha-2025-node)
  - **#2**: C#/.NET 9 + Redis (storage + messaging) + nginx, with 3 API instances. Compose limits: nginx 0.2 CPU/20 MB; API 0.4 CPU/96 MB; Redis 0.1 CPU/40 MB. — [participant dir](https://github.com/zanfranceschi/rinha-de-backend-2025/tree/main/participantes/RuanPabloCR-Rruim)
  - **#3**: Go + FastHTTP + ZeroMQ + Postgres + nginx, with **4 API instances at 0.2 CPU/25 MB each**, Postgres 0.5 CPU/190 MB and nginx 0.2 CPU/60 MB. — [participant dir](https://github.com/zanfranceschi/rinha-de-backend-2025/tree/main/participantes/lucas-laurentino-go)
- A secondary account of the winner's blog post agrees: TypeScript, Node.js and Redis, first place with p99 2.55 ms. The blog URL returned 404 when I fetched it directly. — [ricassiocosta.me](https://ricassiocosta.me/2025/08/como-venci-a-rinha-de-backend-2025/)

#### Cross-edition practitioner lessons
- "All of us underestimated Postgres": for simple inserts it is "as fast as a cache server like Redis".
  - Raising nginx `worker_connections` above 10k was a common mistake; about 1000 is fine.
  - Dropping Redis freed resources for Postgres.
  - One entry hit the roughly 46k-insert maximum with 256 nginx workers and 30 total Postgres connections.
  - Host network mode removed almost all errors in 2023.
  - [Akita #145](https://akitaonrails.com/2023/09/20/akitando-145-16-linguagens-em-16-dias-minha-saga-da-rinha-de-backend/); [Akita #149](https://akitaonrails.com/2023/12/16/akitando-149-configurando-docker-compose-postgres-com-testes-de-carga-parte-final-da-rinha-de-backend/)
- Doing one insert per request "used too many DB connections"; in hindsight: least-connections load balancing, logs disabled, and batch inserts. — [fsilva.me](https://fsilva.me/rinha-de-backend.html)
- A queue plus a small "Agent" container that batch-inserts reached 42,964 users, about 92% of the maximum. — [Glauco Marques, LinkedIn](https://pt.linkedin.com/pulse/rinha-back-end-2023-glauco-lauria-marques-filho-yv5rf)

### Inferences
- Lessons that carry over to a hackathon API on tiny resources:
  1. Keep the hot path to one round-trip: an in-memory map, or a single atomic SQL statement or stored procedure.
  2. Use fixed small pools (DB connections roughly equal to cores × 2-4) and few workers under CPU quotas.
  3. Disable access logs and debug mode.
  4. Give CPU to the request-serving process, not to idle sidecars.
  5. Move slow or unreliable work (third-party or LLM calls) behind queues or caches, with health-aware fallback that respects rate limits.
  6. Make startup fast and verifiable: health checks, and readiness only after migrations and seeding.
- Correctness failures (races, inconsistent summaries) cost far more entries than raw speed. In 2024, about 20% of entries were fined for inconsistency; in 2025, about 62% of ranked entries took the 35% fine. Concurrency-safe writes should come before micro-optimisation.
- The language matters less than configuration. The 2024 Go entry with a 97% SLA fine and the 2025 Node winner both point that way.

### Gaps
- The 2025 winner's blog post (techniques in his own words) could not be fetched; the architecture details here come from the official participant README and info.json.
- I found no official "winner" for 2024, since many entries tied at USD 100,000. The organiser's live stream was not reviewed.

---

## Q4. Common grader behaviours (strictness, ordering, numbers, errors, status codes, timeouts, state)

### Takeaway
Graders in this genre check the **status code first**, then the body: exact keys, types and wrapper shapes, sometimes exact message strings, and explicit sort orders with tie-breaks. Numbers are compared exactly for integers and within tolerance for floats. They impose per-request timeouts and latency tiers, poll a health or readiness endpoint before testing, and run either ordered sequential scenarios (functional graders) or concurrent load (Rinha). None of the documented specs offered a reset or seed endpoint. State is set by container restart (empty DB) or by mandated seed data.

### Cited Findings
- **Exact error strings with interpolated request values:** for example `"wallet with id: 67 was not found"` and `"invalid amount: 3"` (echoing the sent value), and `"recharge amount: 113 to purchase the ticket"`. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
- **Unusual but specified status codes:** 402 for insufficient funds, 403 for an unreachable route, 400 for an out-of-range amount, 404 for an unknown path ID, and 201 for creates (including ticket purchase). — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
- **400 vs 422:**
  - Rinha 2023: semantically invalid returns 422; syntactically invalid (wrong types) returns 400; a missing required query param returns 400. — [Rinha 2023 INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md)
  - Rinha 2024: business-rule violations and out-of-spec fields return 422; a non-integer amount may return 400 or 422. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- **404 vs 2xx:** an unknown resource must return 404, even on POST. A 200 with a "not found" body, or a 204, is explicitly wrong. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
- **Error body strictness varies:**
  - Rinha does not test error bodies: "the response body ... will not be tested". — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
  - Code Samurai specifies `{"message": "..."}`. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
  - BUP requires a "controlled error or safe failure", and valid requests must never return 5xx, invalid JSON or no response. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Ordering rules with tie-breaks:**
  - Code Samurai: stations by ID ascending; trains by departure, then arrival (nulls first), then train_id. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
  - Rinha 2024: `ultimas_transacoes` newest first, at most 10. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
  - BUP: exactly one interpretation per note in `note_index` order; hours as unique ascending integers 0-23. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Wrappers and empty results:** `{"stations": []}` is a success, not a 404. Rinha 2023 search returns 200 with `[]`. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf); [Rinha 2023 INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md)
- **Types and number formats:**
  - Integer money (Code Samurai balance and fare; Rinha 2024 amounts in integer cents), float coordinates, and "hh:mm" 24-hour times with `null` at path ends.
  - BUP uses an absolute tolerance of 0.01 and requires all numbers to be finite.
  - [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf); [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1); [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Derived and recalculated fields:**
  - Code Samurai's train POST returns computed `service_start`, `service_ends` and `num_stations`.
  - The BUP judge recalculates totals from `hourly_plan` and replays the schedule against the *true* hidden directive, not the team's interpretation.
  - [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf); [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Headers:**
  - Rinha 2023 requires a `Location` header on 201. — [Rinha 2023 INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/INSTRUCOES.md)
  - TechEmpower requires `Server`, `Date`, and `Content-Length` or `Transfer-Encoding`, with `Content-Type: application/json`. — [TFB wiki](https://github.com/TechEmpower/FrameworkBenchmarks/wiki/Project-Information-Framework-Tests-Overview)
- **Timeouts and latency scoring:**
  - BUP: 30 s per request (slower counts as failure); p95 tiers at 5, 15 and 30 s. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
  - Rinha 2024: 98% of responses under 250 ms. — [Rinha 2024 RESULTADOS](https://github.com/zanfranceschi/rinha-de-backend-2024-q1/blob/main/RESULTADOS.md)
  - Rinha 2025: p99 bonus below 11 ms. — [Rinha 2025 INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
- **Readiness gates:**
  - BUP: `/health` must return `{"status":"ok"}` within 60 s of start. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
  - Rinha 2024 polled a real endpoint for up to 40 s at 2 s intervals. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
  - BUET 2026 and Code Samurai: the app must boot with an empty DB on port 8000. — [BUET 2026 team README](https://github.com/nowsadmunna/BuetCseFestHackathonPreli2026); [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
- **State between tests:**
  - Code Samurai builds state through POSTs on a fresh, empty DB (wallet ID = user ID). — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
  - Rinha 2024 mandates exact seed rows and carries balances across thousands of concurrent requests. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
  - Rinha 2025 audits `/payments-summary` several times during the run. — [Rinha 2025 INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
  - The Code Samurai team harness resets the DB (`prisma migrate reset -f`) and then replays ordered cases. — [hepnox package.json](https://github.com/hepnox/codesamurai-preli)
- **Sequential vs concurrent:**
  - Code Samurai declares concurrency out of scope. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
  - Rinha uses Gatling or k6 ramped concurrent load. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1); [Rinha 2025 SPECTESTENV](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/SPECTESTENV.md)
  - BUP stresses "repeated hidden cases" and measures failure rate. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Hidden vs public tests:**
  - BUP: public samples "teach the contract"; hidden tests vary wording and numbers; equivalent optimal answers are accepted. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
  - Code Samurai gives partial credit for sub-optimal routes. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)

### Inferences
- A typical team harness compares `{status, body}` with deep equality (Node's `assert.deepStrictEqual`). This is a property of Node's assert, not something sourced here: object key order is ignored, but array order, value types (`1` vs `"1"` differ; `100` and `100.0` parse to the same JS number) and **extra keys all cause failures**. Assume an official grader is at least that strict unless told otherwise.
- **Defensive defaults:**
  1. Echo request values verbatim inside error strings.
  2. Never leak ORM metadata (`_id`, `__v`, `createdAt`).
  3. Serialise `null` explicitly rather than omitting keys.
  4. Keep integers as integers.
  5. Wrap lists exactly as specified.
  6. Return 404 only for missing path resources, and 400/422 for bad bodies, as the spec dictates.
  7. Return the error JSON on every failure path, including framework-level 404s, 405s and JSON parse errors. These default to HTML in Express, Spring and others.
- Since none of the specs offered a reset endpoint, a hidden-test grader probably restarts the container, or runs one long ordered scenario on a fresh DB. Do not rely on state persisting across restarts unless the spec says so, and make the app idempotent at boot (create schema if missing).
- CORS is irrelevant to server-side graders (Node fetch, Gatling, k6). It only matters if a browser-based judge or dashboard is involved.

### Gaps
- I found no official grader source code for Code Samurai, BUP or BUET. Whether they compare key order, tolerate extra keys, or round floats is unconfirmed. Rinha's Gatling/k6 scripts are public, but its consistency-check logic was not reviewed line by line.

---

## Q5. Lessons learned: what lost points, and what winners did differently

### Takeaway
Most points were lost to things unrelated to algorithmic skill: services that never started or were not reachable, slow cold starts, data races, CPU starvation from misallocated quotas, wrong status codes or shapes, and leaked internals. Winners put the exact contract and correctness first, then made the hot path cheap (one round-trip, in-memory where allowed, small pools, Unix sockets, async or batched side-work), made startup fast and verifiable, and tested on grader-like hardware.

### Cited Findings
- **Not starting or not reachable is the single biggest loss:**
  - Rinha 2023: 39 of 90 first-phase entries scored 0. — [Rinha 2023 README](https://github.com/zanfranceschi/rinha-de-backend-2023-q3)
  - The organiser named the causes as images declared as local only, and services not ready when the test began. The fix was a 40 s readiness poll. — [Rinha 2024 README](https://github.com/zanfranceschi/rinha-de-backend-2024-q1)
  - Rinha 2025 lists a separate set of errored submissions. — [RESULTADOS_FINAIS.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/RESULTADOS_FINAIS.md)
- **Data races and inconsistency:**
  - Rinha 2024: 138 of 687 entries fined. — [RESULTADOS.md](https://github.com/zanfranceschi/rinha-de-backend-2024-q1/blob/main/RESULTADOS.md)
  - Rinha 2025: 250 of 402 ranked entries took the 35% fine (computed). — [RESULTADOS_FINAIS.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/RESULTADOS_FINAIS.md)
  - READ COMMITTED does not prevent lost updates; a single conditional `UPDATE ... RETURNING` does. — [GustavoRizzo lab](https://github.com/GustavoRizzo/rinha-backend-2024)
- **Latency under CPU caps:**
  - Rinha 2024: 136 entries paid SLA fines, some losing over 90% of the purse. — [RESULTADOS.md](https://github.com/zanfranceschi/rinha-de-backend-2024-q1/blob/main/RESULTADOS.md)
  - Moving the CPU quota from the DB to the APIs took p98 from 217 ms to 7 ms; one worker beat four under a quota; persistent connections gave 4.75×. — [GustavoRizzo lab](https://github.com/GustavoRizzo/rinha-backend-2024)
  - Over-provisioning nginx `worker_connections` (over 10k) was a common mistake; about 1000 is enough. — [Akita #145](https://akitaonrails.com/2023/09/20/akitando-145-16-linguagens-em-16-dias-minha-saga-da-rinha-de-backend/)
- **What top entries did:**
  - 2023 winner: Rust/Actix with an **async batch queue** in front of Postgres. — [participant README](https://github.com/zanfranceschi/rinha-de-backend-2023-q3/blob/main/participantes/viniciusfonseca/README.md)
  - 2024 example: HAProxy in TCP mode, Unix-socket DB access, unlogged tables, 8×8 pools, mimalloc, and tuning on a 4-core machine like the grader's. — [asfernandes](https://asfernandes.github.io/2024/03/10/rinha-backend-2024-q1)
  - 2025 winner: Node/Fastify with Redis plus an in-memory queue, and a **dedicated health-check worker** that respects the 1-call-per-5 s limit. — [participant README](https://github.com/zanfranceschi/rinha-de-backend-2025/tree/main/participantes/ricassiocosta-node)
  - 2025 #3: four tiny Go instances (25 MB each) behind nginx. — [participant dir](https://github.com/zanfranceschi/rinha-de-backend-2025/tree/main/participantes/lucas-laurentino-go)
- **Free hosting sleeps:**
  - Render's free web services **spin down after 15 minutes without inbound traffic** and take **about one minute** to spin up.
  - Local filesystem changes are lost on spin-down.
  - Render "may restart a Free service at any time".
  - 750 free instance-hours per month; exceeding them suspends all free services.
  - Free Postgres expires after 30 days.
  - [Render: Do Render apps sleep or have cold starts?](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts)
  - Against BUP's thresholds (30 s request timeout, health within 60 s, "remain reachable throughout the evaluation window"), a one-minute cold start fails requests outright. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **External dependencies are the team's risk:** LLM keys, quota, rate limits and availability are the team's responsibility, and "judges are not expected to repair an unavailable dependency". Secrets in the repo, logs or responses are penalised. — [BUP guide](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)
- **Packaging rules are tested:**
  - Code Samurai: Dockerfile and compose at the root; port 8000; empty DB; no custom network; the README is not used for judging. — [Code Samurai 2024 statement](https://github.com/fahadPathan7/CodeSamurai-Preli/blob/main/Questions/%5BUpdated%5D%20Preliminary%20Round%20Problem%20Statement.pdf)
  - Rinha: public linux/amd64 images, declared CPU/memory limits on every service, and host networking and replicas banned in 2025. — [Rinha 2025 INSTRUCOES](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
  - The Code Samurai mock contest was mandatory, which in effect made teams rehearse the submission pipeline. — [codesamuraibd.net guideline](https://codesamuraibd.net/public/hackathon-guideline)
- **Scores saturate:** once the SLA is met, more speed adds nothing (Rinha 2024), so correctness and robustness decide rankings. — [GustavoRizzo lab](https://github.com/GustavoRizzo/rinha-backend-2024)
- **BUP's official priority order:**
  1. Exact API & JSON contract
  2. LLM interpretation
  3. Guardrails
  4. Directive application & correctness
  5. Optimisation
  6. Reliability/deployment/Docker fallback
  7. Docs
  8. Video
  - [BUP guide §11](https://github.com/abdullahalyf/bup-hackathon-preli/blob/main/docs/spec/BUP_CSE_FEST_2026_Participant_Guide_%26_Evaluation_Rubric_GridWise_LLM.pdf)

### Inferences
- **A practical checklist distilled from these events:**
  1. Write a local judge first. Copy hepnox's pattern: zip from git, `docker compose up --build` on a clean machine, then replay ordered spec examples with deep-equality on `{status, body}`.
  2. Implement every endpoint's error paths and exact strings before optimising.
  3. Add a fast `/health` that only reports ready after DB and migrations are up.
  4. Use in-process state or one atomic SQL statement per write; guard shared state with a lock or atomic op even if "concurrency is out of scope".
  5. Cap pools and workers to the CPU quota and turn off logs.
  6. Load-test locally with k6/oha at grader-like limits (`docker --cpus`, memory caps).
  7. Deploy on an always-on host, or keep it warm, and verify from outside your network.
  8. Keep a pullable Docker image as a fallback.
  9. For LLM-backed endpoints, apply deterministic validation, set timeouts well under the grader's limit, cache, and fall back (rules or a second model) so a provider outage still returns a schema-valid response instead of a 5xx.
- On free or tiny hosts, choose the framework or runtime for **cold-start time and memory per request** as much as raw throughput. The 2025 results show Node, .NET and Go all reaching p99 under 3 ms within 350 MB when the architecture is right.

### Gaps
- I found no post-mortems from Bangladeshi teams (Code Samurai, BUP, BUET, KUET) describing specific failed hidden tests or lost points. The lessons here are drawn from the published rules, rubrics and team code, plus Rinha's public results.
- I found no source quantifying how many teams in BD preliminaries lost points to sleeping free hosts or CORS. The Render behaviour is documented, but its impact on these specific events is inferred.

# Edge-case testing for spec-defined JSON REST APIs in a 4-hour hackathon: toolkit, checklist, and dataset vs spec-derived verdict

Research date: 2026-12-10. I checked version numbers against release pages and PyPI on this date. GitHub release pages show day and month without a year; where only those were visible, the year is presumed to be 2026. "(search excerpt)" marks a fact taken from a search-engine summary of the cited page, not from fetching the page. Setup-time figures are my own estimates.

---

## 1. Spec-derived automated testing tools: which are fastest from a markdown spec, and do they run on Windows 11 without Docker?

### Takeaway
Schemathesis 4.35.3 plus Hurl 8.1.0 gives the most value for the least setup.
1. An LLM turns the markdown spec into `openapi.yaml`.
2. Lint that file with Redocly.
3. Run Schemathesis (pip or uv, supports Python 3.14, no Docker). It runs generic checks: status-code and schema conformance, invalid inputs, boundary values and multi-step (stateful) sequences.
4. Write Hurl files (`winget install hurl`) rule by rule from the spec, asserting exact status codes and JSON values.

The other tools rank lower:
- **Dredd:** archived.
- **RESTler:** needs a .NET 8 and Python 3.12.8 build.
- **Pact:** does not fit a single-provider API.
- **Bruno, httpyac, Step CI:** optional alternatives to Hurl.

### Cited Findings

**Schemathesis (rank 1)**
- **Version and Python support:** the latest version is 4.35.3, released Dec 9, 2026. It requires Python >=3.11, and its classifiers list CPython and PyPy 3.11, 3.12, 3.13, 3.14 and 3.15 — [PyPI](https://pypi.org/project/schemathesis/)
- **Install:** `pip install schemathesis` or `uv tool install schemathesis`. To run without installing: `uvx schemathesis run https://your-api.com/openapi.json`. PyPI warns that it "sends real requests that create, change and delete data" — [PyPI](https://pypi.org/project/schemathesis/)
- **Recent releases:** [GitHub releases](https://github.com/schemathesis/schemathesis/releases)
  - **4.35.0 (Dec 4):** adds coverage-phase probes for server errors caused by a malformed `Accept` or `Content-Type` header. It also adds `--report gitlab`, and runs "up to 30% more stateful scenarios within the same `--max-time`".
  - **4.34.0 (Nov 22):** adds `--app`, for testing ASGI/WSGI apps without running a server. It also adds a `generation.allow-whole-floats` setting "to stop sending integers in JSON bodies as floats".
  - **4.34.3:** "Up to 1.9x more requests per second in the fuzzing phase".
  - **4.34.1:** fixes false positives "with `2.0` reused as an integer parameter".
- **Invocation:** `st run [OPTIONS] LOCATION`, e.g. `st run openapi.yaml --url https://api.example.com`. `-u/--url` is required when the schema is a file. `--wait-for-schema SECONDS` waits for a live schema URL to come up — [CLI reference](https://schemathesis.readthedocs.io/en/stable/reference/cli/)
- **Key flags:** all from the [CLI reference](https://schemathesis.readthedocs.io/en/stable/reference/cli/)
  - **Data generation:**
    - `-m/--mode positive|negative|all` (default `all`); `-n/--max-examples`; `--seed`.
    - `--generation-allow-x00` (default `true`, so strings may contain NUL bytes); `--generation-codec` (default utf-8); `--generation-unique-inputs`.
  - **Phases, workers and time:** `--phases examples,coverage,fuzzing,stateful`; `-w/--workers 1-64|auto`; `--max-time SECONDS`.
  - **Checks and failures:** `-c/--checks` and `--exclude-checks`; `--max-response-time SECONDS`; `--max-failures`; `--continue-on-failure`.
  - **Filtering operations:** `--include-path`, `--include-method`, `--include-tag`, `--include-operation-id`, plus `-regex` variants.
  - **Network and auth:** `-H/--header "NAME: VALUE"`; `--request-timeout` (default 10.0 s); `--rate-limit 100/m|auto`.
  - **Reports:** `--report junit,har,ndjson,vcr,allure,gitlab,json,html,...` with `--report-dir` (default `schemathesis-report`).
  - **Baseline:** `--baseline PATH` records accepted failures, which are reported but do not fail the run.
- **Exit codes:** 0 means all checks passed; 1 means a check failed; 2 means invalid options, a schema that fails to load, or nothing tested; 130 means Ctrl+C — [CLI reference](https://schemathesis.readthedocs.io/en/stable/reference/cli/)
- **Phases:** four phases, all on by default. [Stateful explanation](https://schemathesis.readthedocs.io/en/stable/explanations/stateful/) (search excerpt)
  - **examples:** runs the examples written in the schema.
  - **coverage:** deterministic boundary values.
  - **fuzzing:** random valid and invalid data.
  - **stateful:** chains calls and feeds response data into later requests.
  - Stateful is skipped if Schemathesis knows no links between operations. Links come from OpenAPI `links` or are learned from responses in the earlier phases. This phase creates, updates and deletes real data, so run it against a disposable environment.
- **Built-in checks:** all are enabled by default except `max_response_time`. [Checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)
  - **Response:** `not_a_server_error`; `status_code_conformance` (the status must be documented or covered by `default`); `content_type_conformance`; `response_headers_conformance`; `response_schema_conformance`.
  - **Input handling:** `negative_data_rejection`; `positive_data_acceptance`; `missing_required_header`; `unsupported_method` (undocumented methods should be rejected, "typically with 405"); `allow_header_conformance` (the `Allow` header on OPTIONS).
  - **Stateful only:** `use_after_free` (a deleted resource returns 404) and `ensure_resource_availability` (a created resource is immediately fetchable).
  - **Security:** `ignored_auth`, and `object_level_authorization`, which runs only when `[auth.wfc]` lists two or more peers.
- **v3 to v4 flag changes:** `--stateful` became `--phases=stateful`; `--hypothesis-max-examples` became `--max-examples`; `--hypothesis-phases` was replaced by `--phases`. Third-party tutorials still show v3 flags — [MIGRATION.md](https://github.com/schemathesis/schemathesis/blob/master/MIGRATION.md) (search excerpt)
- **Independent tool comparisons:**
  - **TOSEM 2023:** compared 7 black-box tools. Only EvoMaster and Schemathesis averaged more than 50% code coverage, none passed 60%, and EvoMaster black-box finished slightly ahead of Schemathesis — [Zhang & Arcuri, ACM TOSEM](https://dl.acm.org/doi/10.1145/3597205) (search excerpt)
  - **MongoDB fuzzing study (2025):** calls Schemathesis "arguably the best black-box fuzzer for Rest APIs" — [arXiv 2507.20848](https://arxiv.org/pdf/2507.20848) (search excerpt)
  - **DevOps case study:** Schemathesis had "the lowest failure detection cost overhead" — [arXiv 2410.12547](https://arxiv.org/html/2410.12547) (search excerpt)
  - **Kim et al. (ISSTA 2022, 10 tools × 20 services):** Schemathesis reached about 43.0% line coverage, EvoMaster black-box about 45.4%, and EvoMaster white-box about 52.8% — [arXiv 2204.08348](https://arxiv.org/html/2204.08348v3)
- **Auth handling:** Schemathesis and AutoRestTest attach API keys to every request. RESTler and EvoMaster need 401 responses to be written into the spec — [Defects4REST, ICSE 2026](https://dl.acm.org/doi/10.1145/3744916.3787787) (search excerpt)

**Hurl (rank 2)**
- **Version:** the latest is 8.1.0 (Oct 28, 2026). 8.0.0 (Apr 27, 2026) moved to an RFC 9535 JSONPath module and renamed `--ignore-asserts` to `--no-assert` — [GitHub releases](https://github.com/Orange-OpenSource/hurl/releases)
- **Windows install:** [Hurl installation](https://hurl.dev/docs/installation.html)
  - `winget install hurl`, `scoop install hurl` or `choco install hurl`, or the zip or installer.
  - "Windows requires the Visual C++ Redistributable Package to be installed manually."
  - Other routes: `npm install --save-dev @orangeopensource/hurl`, `cargo install --locked hurl`, or conda-forge.
- **Assertions:** [Asserting response](https://hurl.dev/docs/asserting-response.html)
  - The `HTTP 201` status line and header lines are implicit asserts.
  - A literal JSON body after the status line is compared with the response body.
  - An `[Asserts]` section holds `jsonpath "..."` queries with predicates: `==`, `!=`, `<`, `contains`, `matches`, `exists`, `isEmpty`, `isInteger`, `isFloat`, `isNumber`, `isString`, `isBoolean`, `isList`, `isObject`, `isIsoDate`, `isUuid`, and `count`.
  - `duration < 1000` checks the total transaction time.
- **Test mode:** [Running tests](https://hurl.dev/docs/running-tests.html)
  - `hurl --test dir/` searches the folder recursively; `hurl --test --glob "test/**/*.hurl"` matches a pattern.
  - Files run in parallel in test mode; `--jobs 1` makes the run sequential. `--repeat N` reruns the files.
  - Reports: `--report-junit FILE`, `--report-html DIR`, `--report-json DIR`, `--report-tap FILE`.
  - Variables: `--variable`, `--variables-file`, or environment variables such as `HURL_VARIABLE_foo=bar`.
  - This page still mentions `--ignore-asserts`, which the 8.0 release renamed to `--no-assert`.

**OpenAPI linting**
- `redocly lint openapi.yaml` uses the recommended ruleset when no config file exists, and its `struct` rule checks the file against the OpenAPI structure. `--format` accepts `json`, `junit`, `github-actions`, `summary` and other values — [Redocly lint](https://redocly.com/docs/cli/commands/lint)

**Lower-ranked or avoid**
- **Dredd:** the repository was archived on Nov 8, 2024. The last release was 14.1.0 on Nov 16, 2021, and OpenAPI 3 support is only experimental. A community fork claims to be maintained — [apiaryio/dredd](https://github.com/apiaryio/dredd), [Testing Tools Guide](https://www.testingtoolsguide.net/tools/dredd/), [antimatter-studios fork](https://github.com/antimatter-studios/dredd) (search excerpt)
- **RESTler:** [microsoft/restler-fuzzer](https://github.com/microsoft/restler-fuzzer)
  - A local build needs Python 3.12.8 and .NET 8.0; Docker is optional. It runs on 64-bit Windows or Linux.
  - Modes run compile → test → fuzz-lean → fuzz.
  - It reports every HTTP 500 as a bug, and its checkers look for resource leaks and hierarchy violations.
  - Fuzz mode "may cause outages" on poorly implemented services.
- **Pact:** the docs say it is not good for "Testing APIs where the consumers cannot be individually identified (eg. public APIs)", for "Functional testing of the provider", or for "Performance and load testing" — [Pact docs](https://docs.pact.io/getting_started/what_is_pact_good_for)
- **Bruno CLI:** [Bruno install](https://docs.usebruno.com/bru-cli/installation), [Bruno CLI overview](https://docs.usebruno.com/bru-cli/overview)
  - Install with `npm install -g @usebruno/cli` (Node 18 or later).
  - Run `bru run --env <name>` from inside the collection folder.
  - `bru import` converts an OpenAPI, Postman or WSDL file into a collection.
  - v3.0.0 runs in Safe Mode by default; `--sandbox=developer` switches to Developer Mode.
- **Step CI:** install with `npm install -g stepci`; YAML or JSON workflows run with `stepci run workflow.yml`. The README mentions `stepci generate` only in its analytics section, so generating tests from OpenAPI is not documented there — [stepci/stepci](https://github.com/stepci/stepci)
- **httpyac:** install with `npm install -g httpyac`. It runs `.http` and `.rest` files; `httpyac send file.http --all` runs every request, with `--junit` or `--json` output — [AnWeber/httpyac](https://github.com/AnWeber/httpyac)

### Inferences

**Ranked toolkit (Windows 11, no Docker; setup times are my estimates)**

| Rank | Tool | What it covers | Windows install | First run | Est. setup |
|---|---|---|---|---|---|
| 1 | Schemathesis 4.35.x | Spec conformance, invalid inputs, boundary values, stateful sequences, hunting 5xx | `pip install schemathesis` (or `uv tool install schemathesis`) | `st run openapi.yaml --url http://localhost:8000` | 2–5 min, plus writing the OpenAPI file |
| 2 | Hurl 8.1.x | Exact business-rule tests (status, JSON values, per-request duration) | `winget install hurl` (plus the VC++ Redistributable) | `hurl --test tests/` | about 2 min |
| 3 | Redocly CLI | Validates the LLM-written OpenAPI before it is used as the source of expected answers | none (npx) | `npx @redocly/cli lint openapi.yaml` (npx form inferred from `redocly lint`) | about 1 min |
| 4 | oha | Latency percentiles and race tests (Q2) | `winget install hatoo.oha` | see Q2 | about 1 min |
| 5 | k6 | Scripted load with p95/p99 thresholds (Q2) | `winget install k6 --source winget` | see Q2 | 3–5 min |
| 6 | httpyac or Bruno CLI | Alternatives to Hurl if the team already uses `.http` files or Bruno | npm | `httpyac send f.http --all` | 3–5 min |
| skip | RESTler | Deep fuzzing for 500s | build with .NET 8 and Python 3.12.8 | — | 20–40 min; it also wants Python 3.12.8, not the 3.14 you have |
| avoid | Dredd | Tests against spec examples | archived | — | — |
| n/a | Pact | Consumer-driven contracts | — | — | wrong problem |

**Pipeline from a markdown spec (commands)**
```bash
# one-time installs (about 5 min)
pip install schemathesis                    # Python 3.14 is supported
winget install hurl                         # install the VC++ Redistributable too
winget install hatoo.oha
# 1) Have the LLM write openapi.yaml from the markdown spec, then lint it
npx @redocly/cli lint openapi.yaml
# 2) Quick deterministic pass (examples + boundary values), then a time-boxed deep pass
st run openapi.yaml --url http://localhost:8000 --phases examples,coverage --workers auto
st run openapi.yaml --url http://localhost:8000 --max-time 600 --workers auto --seed 1 \
   --report junit,har --report-dir st-report
#    with auth:     add  -H "Authorization: Bearer $TOKEN"
#    latency gate:  add  --max-response-time 1
# 3) Spec-rule tests written by a separate test-writer agent
HURL_VARIABLE_base=http://localhost:8000 hurl --test tests/
hurl --test --jobs 1 --report-junit hurl.xml tests/    # run sequentially when files share state
```

**Example Hurl file for edge cases**

Captures and multiline bodies come from Hurl's general syntax and were not re-checked in this session.
````hurl
# R-07: create returns 201 and an integer id
POST {{base}}/items
Content-Type: application/json
{"name": "Widget", "price": 100}
HTTP 201
[Captures]
id: jsonpath "$.id"
[Asserts]
jsonpath "$.id" isInteger
jsonpath "$.name" == "Widget"
duration < 1000

# R-08: a missing required field gets the status the spec names (here 422)
POST {{base}}/items
Content-Type: application/json
{"price": 100}
HTTP 422

# Malformed JSON gets 400, never 500
POST {{base}}/items
Content-Type: application/json
```
{"name": "x", "price":
```
HTTP 400

# Deleted resource returns 404
DELETE {{base}}/items/{{id}}
HTTP 204
GET {{base}}/items/{{id}}
HTTP 404
````

**Notes**
- **Schemathesis is only as good as the OpenAPI file.** It judges responses against that file. If the file is wrong, Schemathesis passes wrong behavior and flags correct behavior.
  - Review the LLM-written OpenAPI against the markdown spec rule by rule before trusting it.
  - Document every status the spec names (400, 404, 405, 409, 415, 422). Otherwise `status_code_conformance` flags responses that are correct.
- **Write the OpenAPI from the spec, not from the code.** Pointing Schemathesis at a framework's auto-generated `/openapi.json` checks the code against a description of itself. That still finds crashes and 5xx, but not departures from the spec.
- **Coverage-phase cases come from the schema's constraints.** Give it `minLength`, `maximum`, `pattern`, `format`, `enum` and `required` exactly as the spec states them.
  - Copy the spec's request and response examples into OpenAPI `examples`; the examples phase replays them.
  - Add `links` between operations (create → get/delete) so the stateful phase has something to chain.
- **Hypothesis comes bundled.** Schemathesis is built on Hypothesis: its v3 flags were `--hypothesis-*`, and its health checks (`filter_too_much`, `too_slow` and others) are Hypothesis's. For custom invariants in Python, such as "balance never goes negative", `schema.as_state_machine()` runs the stateful checks — [Checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)
- **Every rank 1–6 tool installs natively** through pip, winget or npm. wrk and wrk2 are the only tools in scope that need WSL (Q2).

### Gaps
- I did not research Newman (Postman's CLI) or its current maintenance status.
- I did not confirm which status codes `negative_data_rejection` accepts as a valid rejection by default; it may be configurable in `schemathesis.toml`. Check this before relying on it to separate 400 from 422.
- I did not check the exact syntax of `--app` (4.34.0).
- I found no reports of Windows-specific Schemathesis problems, but did not test it on Windows.
- I could not confirm Step CI's latest release or maintenance status, or the flag for Bruno's JUnit reporter.

---

## 2. Load and latency testing: quick commands for p50/p95/p99 and throughput, and how graders measure response time

### Takeaway
- **oha:** the quickest p50/p95/p99 check. It installs with one winget command and its JSON output includes p50, p90, p95, p99, p99.9 and p99.99.
- **k6:** the choice for scripted scenarios with pass/fail thresholds on p95/p99.
- **vegeta:** for a constant request rate.
- **hey:** works on Windows but looks inactive.
- **wrk and wrk2:** need WSL.
- **Gatling:** too heavy for a 4-hour event.

Graders measure response time in one of two ways:
- **A timeout or assertion on each request:** k6 defaults to 60 s per request; Schemathesis has `--request-timeout` (default 10 s) and `--max-response-time`; Hurl has `duration < N`.
- **One percentile over a whole load run:** Rinha de Backend computes p99 over all requests in the run.

Design for both. A slow request should never be the reason a test fails, and the p99 under load should be low.

### Cited Findings
- **oha:**
  - **Version:** the latest release is v1.17.0, dated 14 Nov — [oha releases](https://github.com/hatoo/oha/releases)
  - **Install and flags:** [hatoo/oha](https://github.com/hatoo/oha)
    - `winget install hatoo.oha`, or `cargo install oha`, which needs stable Rust plus `make` and `cmake`.
    - `-n` number of requests (default 200; accepts k/m suffixes), `-c` connections (default 50), `-z` duration (e.g. `10s`, `3m`), `-q` rate limit in queries per second.
    - `-m` method, `-H` header, `-d` body, `-T` content type.
    - `--no-tui` turns off the live display; `--output-format json` writes JSON.
  - **JSON output:** [oha schema.json](https://raw.githubusercontent.com/hatoo/oha/master/schema.json)
    - `latencyPercentiles` holds p10, p25, p50, p75, p90, p95, p99, p99.9 and p99.99, in seconds.
    - `metrics.latency_ms` holds min, mean, p50, p95, p99 and max.
    - `summary` holds successRate and requestsPerSec.
    - `statusCodeDistribution` maps status codes to counts, and `errorDistribution` maps error messages to counts.
- **k6:**
  - **Version:** the latest is v2.4.0 (12 Nov), and the v1.x line got a patch, v1.8.3, on 13 Nov. v2.0.0 removed the `legacy` summary mode and made `compact` the default — [k6 releases](https://github.com/grafana/k6/releases)
  - **Windows install:** `winget install k6 --source winget`, `choco install k6` (unofficial), the MSI at `https://dl.k6.io/msi/k6-latest-amd64.msi`, or the standalone binary — [k6 install docs](https://grafana.com/docs/k6/latest/set-up/install-k6/)
  - **Default summary:** the example output shows avg, min, med, max, p(90) and p(95) for `http_req_duration` — [k6 end-of-test summary](https://grafana.com/docs/k6/latest/results-output/end-of-test/)
  - **Adding p99:** `k6 run --summary-trend-stats "min,avg,med,max,p(95),p(99),p(99.99)" script.js`. Quote the value, because the shell treats the parentheses as special. The same setting is available as `K6_SUMMARY_TREND_STATS` or the `summaryTrendStats` script option. Percentiles are calculated for the end-of-test summary and for thresholds — [k6 GitHub issue #408](https://github.com/loadimpact/k6/issues/408), [k6 community forum](https://community.k6.io/t/add-99-99-5-percentile-stats-to-built-in-http-trend-metrics/60) (search excerpt)
  - **Request timeout:** each request times out after 60 seconds by default ("60s") — [k6 HTTP params](https://grafana.com/docs/k6/latest/javascript-api/k6-http/params/)
- **vegeta:** [tsenart/vegeta](https://github.com/tsenart/vegeta)
  - `echo "GET http://..." | vegeta attack -duration=30s -rate=100 | vegeta report` prints min, mean, 50, 95, 99 and max.
  - `vegeta report -type=json` adds the 90th percentile, with values in nanoseconds.
  - For a POST, a targets file holds the method and URL, a `Content-Type: application/json` line and `@/path/body.json`. `-header` applies a header to every target.
  - The source includes Windows-specific files (`attack_windows.go`); the README links to precompiled releases.
- **hey:** a prebuilt Windows amd64 binary is at `https://storage.googleapis.com/hey-releases/hey_windows_amd64`. The repository shows little recent activity — [rakyll/hey](https://github.com/rakyll/hey) (search excerpt)
- **wrk:** has no native Windows build, so it needs WSL. winrk is a Rust alternative for Windows — [LoadFocus wrk tutorial](https://loadfocus.com/blog/wrk-load-testing/), [winrk](https://medium.com/@afomalhaut/winrk-a-wrk-alternative-for-windows-users-8c6aa6c6e23b) (search excerpt)
- **Gatling:** the JavaScript SDK needs Node.js v24 or later (LTS versions only) and npm v11 or later. `npx gatling run --simulation basicSimulation` downloads the Gatling runtime, builds the project and runs it. The JS SDK covers only HTTP — [Gatling JS install guide](https://docs.gatling.io/tutorials/test-as-code/javascript/installation-guide/), [gatling-js-demo](https://github.com/gatling/gatling-js-demo) (search excerpt)
- **Grader example, Rinha de Backend 2025:** [INSTRUCOES.md](https://github.com/zanfranceschi/rinha-de-backend-2025/blob/main/INSTRUCOES.md)
  - "The percentile will be calculated over all HTTP requests made during the test, not just those made to your backend" (translated).
  - A p99 of 10 ms or less earns a bonus of `(11 - p99) * 0.02` on total profit; there is no penalty above 11 ms.
  - Inconsistencies found by the auditor cost a 35% fine on total profit.
  - Total resources are capped at 1.5 CPU and 350 MB.
- **Grader example, Rinha de Backend 2026:** [official README (pt-BR)](https://github.com/zanfranceschi/rinha-de-backend-2026/blob/main/docs/br/README.md) (search excerpt)
  - The score has two parts, each from −3000 to +3000.
  - **Latency:** every 10x improvement in p99 is worth +1000. The score caps at +3000 for a p99 of 1 ms or less and is fixed at −3000 if p99 exceeds 2000 ms.
  - **Detection quality:** HTTP errors weigh more than false negatives, which weigh more than false positives. A failure rate above 15% fixes this part at −3000.
- **Schemathesis timing:** `--request-timeout` defaults to 10.0 s per request. `--max-response-time SECONDS` reports slower responses as failures; that check is off by default — [CLI reference](https://schemathesis.readthedocs.io/en/stable/reference/cli/), [Checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)
- **Hurl timing:** `duration` asserts total transaction time on each request, e.g. `duration < 1000` — [Hurl asserting](https://hurl.dev/docs/asserting-response.html)

### Inferences

**Copy-paste commands**

Use Git Bash. In PowerShell, keep the single-quoted JSON.
```bash
# oha: percentiles in JSON (latencyPercentiles.p50/p95/p99, in seconds)
oha -z 30s -c 50 --no-tui --output-format json https://APP/items > oha.json
oha -n 2000 -c 50 --no-tui https://APP/items              # fixed request count
oha -z 60s -q 100 --no-tui https://APP/items              # steady 100 requests/second
oha -n 500 -c 20 -m POST -T application/json -d '{"name":"x","qty":1}' --no-tui https://APP/orders
# Race test with oha (double booking): 20 simultaneous POSTs for one seat.
# Expect statusCodeDistribution {"201": 1, "409": 19}
oha -n 20 -c 20 -m POST -T application/json -d '{"seatId":"A1"}' --no-tui --output-format json https://APP/bookings

# k6: thresholds fail the run with a non-zero exit
k6 run -e BASE=https://APP --summary-trend-stats "avg,med,p(95),p(99),max" load.js

# vegeta: constant rate
echo "GET https://APP/items" | vegeta attack -rate=100 -duration=30s | vegeta report
```

`load.js`, using standard k6 API that I did not re-check in this session:
```js
import http from 'k6/http';
import { check } from 'k6';
export const options = {
  vus: 50, duration: '30s',
  thresholds: { http_req_duration: ['p(95)<300', 'p(99)<1000'], http_req_failed: ['rate<0.01'] },
};
export default function () {
  const r = http.get(`${__ENV.BASE}/items`);
  check(r, { 'status 200': (x) => x.status === 200 });
}
```

**How graders measure response time, and what follows**
- **Two models are common:**
  - **Per-request:** a client timeout, or an assertion on each response such as `duration < N` or `--max-response-time`. One slow request fails that test case.
  - **Aggregate:** a percentile, usually p95 or p99, over a load run, often with error rate penalized too (Rinha).
  - Neither is published for most hackathons, so check both: no request, including the first one after a cold start, takes longer than about 1 s, and p99 at moderate concurrency (about 50 connections) stays low.
- **Use p99, not the average.** Rinha's scoring rewards a lower p99, and a few slow requests (GC pauses, cold DB connections, N+1 queries) dominate p99.
- **Errors under load cost more than slowness.** Rinha 2026 weights HTTP errors worse than wrong answers and floors the score above 15% failures, and Rinha 2025 fined inconsistent results 35%. Never return 5xx or drop correctness to gain speed.
- **Measure the deployed URL, not localhost.** Rinha counts every request in the test, so network time and proxy overhead are included. Send warm-up requests before grading starts. Free hosting tiers may sleep after idling; I did not verify this for specific platforms.
- **oha's `statusCodeDistribution` doubles as a concurrency checker.** Firing N identical requests at once is a quick way to test double booking or overdraft (Q3, section L) without writing a script.

### Gaps
- I found no public documentation of how typical hackathon graders, beyond Rinha de Backend, measure "response time" (mean, p95, p99 or per-request timeout). The two-model framing is an inference.
- The 2025 Rinha instructions do not name the load tool. A 2026 participant's repository reportedly describes k6 with 50 VUs; I did not verify this against official sources.
- I did not confirm that a Windows binary is attached to vegeta's releases, or its latest version number. I did not confirm hey's latest version or the asset file names for oha's Windows release.

---

## 3. Exhaustive taxonomy of hidden-test edge cases for JSON APIs

### Takeaway
Hidden-test failures fall into five groups:
1. **Wrong status-code choice:** 400 vs 422, 404 vs 400, a missing 409, or a 405 without an `Allow` header.
2. **Lenient type coercion:** for example `"5"` accepted as 5, which Pydantic's default lax mode does.
3. **Missing, null and extra fields.**
4. **Boundary values.**
5. **State and business rules:** duplicates, get-after-delete, concurrency.

Standards (RFC 8259, RFC 9110) and Schemathesis's checks cover the generic groups automatically. The business rules can only be enumerated from the spec, and real-world defect data shows that is where most bugs are: 42% of 607 verified REST defects involve data validation and query processing.

### Cited Findings
- **RFC 8259 (JSON):** [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.html)
  - "The names within an object SHOULD be unique." When they are not, "the behavior of software that receives such an object is unpredictable."
  - Integers in the range [-(2**53)+1, (2**53)-1] interoperate exactly. Numbers like 1E400 may cause interoperability problems.
  - JSON exchanged between systems "MUST be encoded using UTF-8". Senders "MUST NOT add a byte order mark"; parsers "MAY ignore" one.
  - Parsers may limit text size and nesting depth.
  - Any JSON value can be the top-level value, including a bare string, number, `true`, `false` or `null`, not only an object or array.
- **405:** "The server **must** generate an `Allow` header in a 405 response with a list of methods that the target resource currently supports" (RFC 9110 §15.5.6) — [MDN 405](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/405)
- **422:** means the server "understood the content type of the request content, and the syntax of the request content was correct, but it was unable to process the contained instructions". "Clients that receive a 422 response should expect that repeating the request without modification will fail with the same error" — [MDN 422](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/422)
- **Pydantic lax mode:** the default lax mode coerces `{'x': '123'}` to `x=123`. Strict mode rejects it with `Input should be a valid integer [type=int_type ...]`. [Pydantic strict mode](https://pydantic.dev/docs/validation/latest/concepts/strict_mode/)
  - **Per model:** `model_config = ConfigDict(strict=True)`.
  - **Per field:** `Field(strict=True)` or `StrictInt`.
  - **Per call:** `model_validate(..., strict=True)`.
- **FastAPI validation errors:** [FastAPI handling errors](https://fastapi.tiangolo.com/tutorial/handling-errors/)
  - The default body is `{"detail": [{"loc": [...], "msg": ..., "type": ...}]}`.
  - The docs show a custom handler that returns 422, which implies 422 is the default, and another that returns 400 via `@app.exception_handler(RequestValidationError)`.
  - They warn that `RequestValidationError` contains file and line information, so dumping it to a string could leak internal details.
- **Schemathesis checks that automate generic edge cases:** `not_a_server_error`, `status_code_conformance`, `content_type_conformance`, `response_schema_conformance`, `negative_data_rejection`, `positive_data_acceptance`, `missing_required_header`, `unsupported_method` (405), `allow_header_conformance` (OPTIONS), `use_after_free` (404 after delete), `ensure_resource_availability` (GET right after POST), `ignored_auth`, `object_level_authorization` — [Checks reference](https://schemathesis.readthedocs.io/en/stable/reference/checks/)
- **What the coverage phase sends:** boundary values for every schema constraint.
  - For `minLength: 2, maxLength: 10` it sends strings of length 1, 2, 3, 9, 10 and 11.
  - Request-body strings without `maxLength` get one 65,537-character value.
  - Invalid examples for `{"type":"string","minLength":3}` are `42`, `[]`, `""` and `"ab"`.
  - Sources: [Schemathesis data generation](https://schemathesis.readthedocs.io/en/stable/explanations/data-generation/), [Schemathesis 4 paper (ACM)](https://dl.acm.org/doi/10.1145/3786155.3795697) (search excerpt). A TraceCov case study says the phase covers boundary values, enum members, missing required fields and wrong types — [TraceCov](https://docs.tracecov.sh/case-studies/schemathesis/) (search excerpt)
- **Default generation behavior:**
  - Schemathesis puts NUL bytes in strings by default (`--generation-allow-x00` default true) — [CLI reference](https://schemathesis.readthedocs.io/en/stable/reference/cli/)
  - It may send integers as whole floats such as `2.0` unless `generation.allow-whole-floats` is turned off — [releases 4.34.0](https://github.com/schemathesis/schemathesis/releases)
  - Since 4.35.0 it probes for 5xx caused by a malformed `Accept` or `Content-Type` header — [releases](https://github.com/schemathesis/schemathesis/releases)
- **OWASP API Security Top 10 (2023):** [OWASP](https://api-security.owasp.org/editions/2023/en/0x11-t10)
  - API1 Broken Object Level Authorization (BOLA)
  - API2 Broken Authentication
  - API3 Broken Object Property Level Authorization (BOPLA; mass assignment and over-exposed fields)
  - API4 Unrestricted Resource Consumption
  - API5 Broken Function Level Authorization
  - API6 Unrestricted Access to Sensitive Business Flows
  - API7 SSRF
  - API8 Security Misconfiguration
  - API9 Improper Inventory Management
  - API10 Unsafe Consumption of APIs
- **Real-world defect data:** across 607 verified defects from 50 projects, 42% involve data validation and query processing and 27% involve configuration and environment. The taxonomy has 6 types and 13 subtypes — [Defects4REST, ICSE 2026](https://dl.acm.org/doi/10.1145/3744916.3787787) (search excerpt)
- **Why tools miss logic:** "The tools generate many invalid requests that are rejected by the services", and tool effectiveness "is also hindered by mismatches between API implementations and specifications" — [Kim et al., ISSTA 2022](https://arxiv.org/html/2204.08348v3)

### Inferences

**Hidden-test edge-case checklist**

Tags:
- **[std]** a standard requires the behavior.
- **[auto]** Schemathesis checks it automatically.
- **[spec]** the expected answer must come from the spec.

The "Expected" column gives a sensible default for when the spec says nothing. Always follow the spec when it says something. The rule I'd use: unparseable input gets 400, input that parses but breaks the rules gets 422, an unknown resource gets 404, a conflict with existing state gets 409, an unsupported media type gets 415, and nothing ever gets 5xx.

**A. Body syntax and framing**

| Case | Expected |
|---|---|
| Malformed JSON: trailing comma, single quotes, unquoted keys, comments, `NaN`/`Infinity`, leading zeros `01`, unterminated string or object | 400 with a JSON error body; never 500 |
| Empty body, or whitespace only, with `Content-Type: application/json` | 400 (or 422 if the spec treats it as missing fields) |
| Valid JSON but the wrong top-level type: `[]`, `"str"`, `123`, `true`, `null` where an object is expected [std: any value can be top-level] | 400 or 422; a common crash is calling `.get()` on a list or None |
| Duplicate keys `{"a":1,"a":2}` [std: behavior unpredictable] | Usually last value wins; just don't return 500 |
| UTF-8 BOM prefix [std: parsers may ignore it] | Accept, or 400; not 500 |
| Deep nesting (thousands of levels) [std: parsers may limit depth] | 400 or 413; no stack-overflow 500 |
| Invalid UTF-8 or lone surrogates (`"\ud800"`) | 400 |
| `\u0000` inside strings [auto: sent by default] | Handle it, or reject with 400 or 422. Some databases refuse NUL in text columns (a general observation I did not verify here) |
| Very large body (MBs); 65,537-character strings [auto] | 413, 400 or 422, returned quickly; not a timeout |

**B. Headers and media types**

| Case | Expected |
|---|---|
| POST/PUT/PATCH with no `Content-Type` | [spec] 415, or accept as JSON. Decide and test it |
| Wrong `Content-Type` (`text/plain`, form-urlencoded) with a JSON body | 415 |
| `application/json; charset=utf-8` | Must be accepted |
| `Accept: application/xml`, or a malformed `Accept` [auto ≥4.35] | 406, or ignore it and return JSON; never 500 |
| Response `Content-Type` is `application/json` on every response, including 404, 405 and 422 [auto: content_type_conformance] | JSON error body, not a framework HTML page |
| Missing required header or API key [auto: missing_required_header, ignored_auth] | 401 (or 400 for a non-auth header, per spec) |

**C. Field presence**

| Case | Expected |
|---|---|
| Each required field missing, one at a time | The spec's validation status (400 or 422), naming the field |
| Required field explicitly `null` | [spec] Usually the same as missing |
| Optional field `null` | Accept; on PATCH it may mean "clear the field" [spec] |
| Unknown extra fields | Ignore by default; reject only if the spec says strict (`additionalProperties: false`) |
| Client-supplied server fields: `id`, `createdAt`, `balance`, `role`, `isAdmin` (OWASP API3 mass assignment) | Ignore, or reject with 400 or 422. Never let them persist |
| `{}` (empty object) | The validation error that lists every required field |
| Wrong key case (`Name` instead of `name`) | Treated as unknown, so "name" is reported missing |

**D. Types**

| Case | Expected |
|---|---|
| `"5"` for an integer; `"true"` for a boolean; `0`/`1` for a boolean; a number for a string | Reject (400 or 422) unless the spec allows coercion. Pydantic's lax default accepts `"123"` as 123, so turn on strict mode if hidden tests expect a rejection |
| `5.0` for an integer [auto: may send whole floats]; `5.5` for an integer; `1e2` | Reject `5.5`. Decide deliberately on `5.0` and `1e2`, and match what the spec implies |
| Numbers above 2^53 or 2^63, `-0`, `1E400` [std: interop limits] | 400 or 422, or exact handling; no overflow 500 |
| An array or object where a scalar is expected, and the reverse | 400 or 422 |
| Invalid format strings: email, uuid, date, date-time, uri | 400 or 422 |
| Enum value with wrong case (`"ACTIVE"` vs `"active"`), unknown value, or `""` | Reject, unless the spec says matching ignores case |

**E. Boundaries**

| Case | Expected |
|---|---|
| Numbers: min−1, min, min+1, max−1, max, max+1, 0, −1, negative where only positive is allowed, exclusive bounds [auto: coverage phase] | Accept inside the range, reject outside it, with the spec's status |
| String length: `""`, 1, maxLength, maxLength+1, very long (10k or 65,537 characters) [auto] | Same |
| Whitespace only (`"   "`), and leading or trailing spaces in names, emails and IDs | [spec] Trim? Treat whitespace-only as empty? Hidden tests often check that `"   "` is rejected as an empty name |
| Unicode: emoji, CJK, right-to-left text, combining characters, zero-width characters, NFC vs NFD forms of the same text | Store and return the text unchanged. Count lengths consistently (code points or UTF-16 units). Decide whether visually identical strings count as duplicates |
| Arrays: `[]`, minItems−1, maxItems+1, duplicate elements (uniqueItems), `null` elements, mixed types | 400 or 422 as the spec defines; `[]` may be valid |

**F. Resources and identity**

| Case | Expected |
|---|---|
| GET, PUT or DELETE with an unknown id | 404 with a JSON body |
| Malformed id (`abc` where an integer is expected, a non-UUID), id 0, a negative id, an id that overflows | [spec] 400, 422 or 404, consistently; never 500 |
| Creating a duplicate unique field (for example the same email, possibly differing in case) | 409 [spec: is uniqueness case-insensitive?] |
| Successful create | 201 plus the created body, and a `Location` header if the spec requires one. GET immediately afterwards works [auto: ensure_resource_availability] |
| Delete, then GET | 204 or 200, then 404 [auto: use_after_free] |
| DELETE twice | [spec] 404 the second time (most common) or 204 again |
| PUT to a resource that doesn't exist | [spec] 404 or create it (201) |
| PUT with a partial body, or PATCH semantics | PUT replaces the whole resource and PATCH merges. Check what happens to omitted fields |
| Changing immutable fields (`id`, `createdAt`) | Ignore, or 400 or 422 |

**G. Methods and routing**

| Case | Expected |
|---|---|
| Unsupported method on an existing path | 405 with an `Allow` header [std; auto: unsupported_method] |
| Unknown path | 404 with a JSON body |
| HEAD on GET routes | The same status and headers as GET, with no body. Some frameworks return 405 unless HEAD is enabled explicitly |
| OPTIONS | 200 or 204 with `Allow` [auto: allow_header_conformance] |
| CORS preflight (`Origin` plus `Access-Control-Request-Method`) | `Access-Control-Allow-*` headers, if the spec mentions browser clients |
| Trailing slash (`/items/` vs `/items`) | Both work, or behavior is consistent. Beware automatic 307/308 redirects that some graders don't follow on POST |
| Path case (`/Items`), double slashes, percent-encoded path parameters (`%20`, `%2F`, unicode) | 404 for unknown paths; decode parameters correctly |

**H. Query parameters**

| Case | Expected |
|---|---|
| Omitted optional parameters | The documented defaults |
| `limit=abc`, `limit=0`, `limit=-1`, `limit=1000000` | 400 or 422 for non-numeric or negative; for very large values, cap at the maximum or return 400, per spec. Document `limit=0` |
| Offset or page beyond the end | 200 with `[]`, not 404 |
| Repeated parameter (`?tag=a&tag=b`), empty value (`?q=`), unknown parameter | Defined behavior; unknown parameters are usually ignored |
| Booleans `true/false/1/0/yes` and their casing | Per spec; reject invalid values |
| `+` vs `%20` encoding; reserved characters in search terms | Decode correctly |
| Invalid sort field or direction | 400 or 422 |

**I. Collections: sorting, filtering, pagination**

| Case | Expected |
|---|---|
| Default order | The documented order, usually insertion or id order |
| Ties | Broken deterministically (for example by id) so repeated calls return the same order |
| Ascending and descending sort; position of nulls; case-sensitive string sort | Per spec |
| Concatenating all pages | Equals the full list: no duplicates, no gaps |
| `total` and `count` fields | Match the actual number of items |
| Empty collection, or a filter with no matches | 200 with `[]`, not 404 and not `null` |
| Search case sensitivity and partial matches | Per spec |

**J. Times and dates**

| Case | Expected |
|---|---|
| ISO-8601/RFC 3339 input with `Z`, with offsets (`+05:30`), and without a zone | Accept or reject per spec. Output one consistent format, usually UTC with `Z` |
| Date-only vs date-time fields | Use the right format for each field |
| Invalid dates: 2023-02-29, 2024-02-30, month 13, hour 24 | 400 or 422. 2024-02-29 is valid |
| End before start; whether range ends are inclusive or exclusive | 400 or 422; the documented inclusivity |
| Epoch seconds vs milliseconds | Per spec |
| Server-set `createdAt`/`updatedAt` | `updatedAt` changes on update; `createdAt` never changes |
| Rules relative to "now" (past or future), DST and timezone conversion | Per spec. Make the clock injectable for tests |

**K. Numbers and money**

| Case | Expected |
|---|---|
| Money arithmetic (0.1 + 0.2) | Use integer minor units or Decimal, never binary floats |
| Rounding mode (half-up vs half-even) and decimal places | Exactly as the spec says. Python's built-in `round()` rounds half to even (general knowledge, not checked here) |
| Zero or negative amounts, overflow on totals | Per spec; never 500 |
| Aggregates over an empty set (sum, average); division by zero | 0 or null per spec; never 500 |
| Totals summed from parts | Equal the sum of the parts after the specified rounding |

**L. Business state and concurrency**

| Case | Expected |
|---|---|
| Double booking: N parallel requests for the last unit | Exactly one success; the rest get 409 or 400 per spec |
| Overdraft: parallel withdrawals | The balance never goes negative; the losers get 409, 400 or 422 |
| Lost updates on counters and inventory | The final value equals the expected total |
| Reused idempotency key (if the spec has one) | The same response, applied once |
| Invalid state transition (cancel a completed order, pay twice) | 409, 400 or 422 per spec |
| Operating on deleted or archived resources | 404 or 409 |

**M. Auth and authorization (if the spec has auth)**

| Case | Expected |
|---|---|
| No token, a malformed token, an expired token | 401 [auto: ignored_auth] |
| User A reads or edits user B's object (BOLA, OWASP API1) | 403, or 404 to hide existence [auto: object_level_authorization when two peers are configured] |
| Non-admin calls an admin function (OWASP API5) | 403 |
| Rate limits (OWASP API4) | 429 with `Retry-After`, if the spec defines limits |
| Error bodies | No stack traces or internal paths (FastAPI warns about leaking `RequestValidationError` details) |

**N. Performance and robustness**

| Case | Expected |
|---|---|
| Each request is under the time limit, including the first one after a cold start | See Q2 |
| No 5xx under modest concurrency | `not_a_server_error` [auto]; oha's `statusCodeDistribution` |
| Every error uses the same body shape | Hidden tests often assert keys such as `error` or `detail` [spec] |

### Gaps
- I found no authoritative public source on what hackathon hidden test suites check. This taxonomy is put together from standards, tool checks, OWASP and defect studies.
- I did not fetch RFC 9110 directly. The 400, 409, 413 and 415 semantics above come from general knowledge; only 405 and 422 are cited (via MDN).
- I checked framework defaults only for FastAPI's validation errors. Trailing-slash redirects, automatic HEAD support and Express/Spring/Go defaults were not verified.
- I could not determine how Schemathesis counts string length for emoji (code points or another unit).

---

## 4. Techniques for an AI agent to derive edge cases systematically from a spec

### Takeaway
1. Treat the spec as the source of expected answers.
2. Turn it into a traceable rule ledger: each rule ID maps to test cases and an expected status and body.
3. Expand each rule with four techniques: equivalence partitioning, boundary value analysis, decision tables and state-transition tables.
4. Let Schemathesis cover the generic layer. Its coverage phase is automated boundary value analysis, its stateful phase is automated state-transition testing, and its examples phase replays the spec's examples.
5. Spend LLM effort on a separate adversarial test-writer agent that sees only the spec and writes Hurl files.

The evidence:
- Tools catch few real business-logic defects: 3 of 30 in Defects4REST.
- Keeping the test designer separate from the code writer helped in AgentCoder (96.3% vs 90.2% pass@1 on HumanEval, with fewer tokens).

### Cited Findings
- **Coverage phase = boundary value analysis:** it deterministically tests boundary values for every schema constraint, e.g. string lengths 1, 2, 3, 9, 10 and 11 for minLength 2 / maxLength 10 — [Schemathesis 4 paper](https://dl.acm.org/doi/10.1145/3786155.3795697), [data generation docs](https://schemathesis.readthedocs.io/en/stable/explanations/data-generation/) (search excerpt)
- **Examples and stateful phases:** the examples phase runs the examples in the schema. The stateful phase chains calls using OpenAPI links or links learned from responses — [Stateful explanation](https://schemathesis.readthedocs.io/en/stable/explanations/stateful/), [Examples](https://schemathesis.readthedocs.io/en/stable/explanations/examples/) (search excerpt)
- **What limits automated tools:** generating valid domain values, finding which operations produce data that others consume ("Identifying producer-consumer dependencies between operations is key to generating stateful tests"), and mismatches between spec and implementation — [Kim et al., ISSTA 2022](https://arxiv.org/html/2204.08348v3)
- **Real defects:** Schemathesis, RESTler, EvoMaster and AutoRestTest together found only 10% (3/30) of real-world defects in 11 APIs — [Defects4REST, ICSE 2026](https://dl.acm.org/doi/10.1145/3744916.3787787), [replication package](https://github.com/ANSWER-OSU/Defects4REST-ReplicationPackage) (search excerpt)
- **AgentCoder:** separate programmer, test-designer and test-executor agents. With GPT-4 it reached 96.3% pass@1 on HumanEval (vs 90.2% for the previous best) and 91.8% on MBPP (vs 78.9%). It used 56.9K and 66.3K tokens, against 138.2K and 206.5K for the previous best — [AgentCoder, arXiv 2312.13010](https://arxiv.org/abs/2312.13010)
- **LLM-based REST testing tools:**
  - **AutoRestTest:** combines a semantic dependency graph, multi-agent reinforcement learning and LLMs, with five agents (operation, parameter, value, dependency, header). It accepts only OAS 3.0 input, and outperformed four leading black-box tools on 12 services — [AutoRestTest, arXiv 2501.08600](https://arxiv.org/abs/2501.08600)
  - **LlamaRestTest:** fine-tuned small models for inter-parameter dependencies and realistic inputs, driven by server feedback — [LlamaRestTest, arXiv 2501.08598](https://arxiv.org/html/2501.08598)
  - **APITestGenie:** generates tests from business requirements plus specs. Its authors point out that LlamaRestTest and AutoRestTest don't use natural-language business requirements — [APITestGenie, arXiv 2604.02039](https://arxiv.org/html/2604.02039)
- **Token costs differ widely:** AutoRestTest uses about 3 LLM tokens per test case because it relies on mutation and evolutionary search. RESTifAI uses 19,603 tokens per test case — [arXiv 2608.17546](https://arxiv.org/html/2608.17546) (search excerpt)
- **RESTestBench:** a benchmark exists for evaluating LLM-generated REST API test cases written from natural-language requirements — [RESTestBench, arXiv 2604.25862](https://arxiv.org/pdf/2604.25862) (title only; contents not reviewed)

### Inferences

**Procedure for the agent (about 45–60 min of a 4 h budget)**
1. **Rule ledger (10 min).** Pull every MUST, SHOULD, "returns" and "error if" statement from the markdown into rows: `R-id | endpoint | condition | expected status | expected body keys | quoted spec line`. Add the implicit HTTP rules too: 405 with `Allow`, JSON 404s, 415, never 5xx. Any rule without a quoted spec line is an assumption and gets flagged.
2. **Equivalence partitioning per field.** For each input field list the classes: valid, wrong type, wrong format, missing, `null`, extra or unknown, and empty. Write one test per class.
3. **Boundary value analysis per constraint.** Use min−1, min, min+1, max−1, max, max+1, 0, −1, empty, huge and unicode. Encoding the constraints in OpenAPI lets the Schemathesis coverage phase run these for free.
4. **Decision tables** for rules with several conditions, e.g. "discount if member AND total > 100", or auth × ownership × resource state. Write one test per row, including the "should not apply" rows.
5. **State-transition table per resource.** List states × events, with the expected result for illegal transitions (update after delete, cancel after complete, double pay). Add OpenAPI `links` so the stateful phase explores these sequences.
6. **Pairwise combinations** for optional query parameters (filter × sort × page), rather than every combination.
7. **Metamorphic relations** for list, search and aggregate endpoints, which need no exact expected values:
   - Filtered results are a subset of unfiltered results.
   - All pages concatenated equal the full list.
   - Reversing an ascending sort gives the descending sort when keys are unique.
   - PUT twice gives the same state.
   - A total equals the sum of its line items.
8. **Mutate the public examples.**
   - For each request example in the spec, make single-point mutations: drop a field, set it to null, change its type, set a boundary value, add an extra field, change its case, add whitespace.
   - Each response example becomes an exact-match Hurl assertion.
9. **Separate adversarial test writer.**
   - A second agent gets only the spec and the OpenAPI file, never the implementation. Its goal is to break the API, and each test must cite its rule ID.
   - The implementer may fix code but may not edit these tests.
   - Disagreements go back to the spec text. Truly ambiguous rules are logged, and the implementation picks the most conventional reading (see the default rule in Q3).
10. **Loop.** Rerun `st run ... --max-time 300` and `hurl --test` after every change. Sort each failure into one of three buckets: the OpenAPI file is wrong, the implementation is wrong, or the spec is ambiguous.

**Where LLM tokens pay off**
- Spend them on expected answers (steps 1, 4, 5 and 8), which tools cannot infer: tools reached 3/30 real defects, and Kim et al. report that tools fail on domain values and dependencies.
- Don't spend them on input volume, which property-based generators produce for free (AutoRestTest at about 3 tokens per test vs 19,603 tokens for prompting-heavy RESTifAI).

### Gaps
- I found no controlled study that measures "independent adversarial LLM test writer vs tests written by the implementer" for REST APIs. AgentCoder covers function-level code (HumanEval and MBPP), and its abstract does not state why it keeps the test designer independent.
- I did not review what RESTestBench found about how good LLM-written tests are.

---

## 5. Datasets: do public REST test datasets or benchmarks help, and is testing against an external dataset worth the cost?

### Takeaway
Skip large public REST datasets in a 4-hour hackathon. WFD (formerly EMB), APIs.guru and Defects4REST exist to evaluate testing tools, not to test your API. They contain other people's APIs, specs and bugs, often need Docker or several JDKs, and say nothing about your spec's expected behavior.

Spec-derived generation is much cheaper and targets the right thing:
- Schemathesis costs no LLM tokens beyond writing the OpenAPI file.
- LLM-written rule tests cost a modest number of tokens and check exactly what hidden tests check.

Two exceptions are worth it:
1. **Small robustness corpora:** the Big List of Naughty Strings (BLNS) and JSONTestSuite take minutes and are MIT-licensed.
2. **A small labeled domain dataset:** only when the grader scores output quality, such as classification, extraction, fraud or anomaly detection, or ranking. Rinha 2026 gives half its score (±3000 of ±6000) to detection quality.

### Cited Findings
- **WFD (Web Fuzzing Dataset, formerly EMB):** [WebFuzzing/EMB](https://github.com/WebFuzzing/EMB)
  - Renamed in v4.0.0.
  - Contains 56 REST Java/Kotlin APIs, 5 GraphQL APIs and some RPC (Thrift/gRPC) systems, assembled for research on fuzzing.
  - Black-box use relies on Docker Compose; white-box builds need several JDKs (8 through 25).
  - It ships the systems under test, compose files, OpenAPI schemas, auth configs and EvoMaster drivers. No shipped test cases are mentioned.
- **APIs.guru:** a community collection of OpenAPI 2.0/3.x definitions ("Wikipedia for Web APIs"), updated at least weekly. Projects such as ReDoc, swagger-parser and OpenAPI-schema-validator use it as a test suite. It contains definitions only, not test cases — [APIs-guru/openapi-directory](https://github.com/APIs-guru/openapi-directory)
- **Defects4REST (ICSE 2026):** [ACM DL](https://dl.acm.org/doi/10.1145/3744916.3787787), [replication package](https://github.com/ANSWER-OSU/Defects4REST-ReplicationPackage), [thesis](https://ir.library.oregonstate.edu/downloads/5712mg639) (search excerpt)
  - 607 manually verified defects, plus 908 defects classified by an LLM from 11,313 closed issues.
  - The executable v1.0 holds 110 defects from 12 projects.
  - Four leading tools detected 3 of 30 sampled defects.
- **Small robustness corpora:**
  - **JSONTestSuite:** a "comprehensive test suite for RFC 8259 compliant JSON parsers" (MIT). File prefixes mark the expected result: `y_` must be accepted, `n_` must be rejected, `i_` may go either way. `test_transform` holds huge numbers, near-duplicate keys and NUL characters — [nst/JSONTestSuite](https://github.com/nst/JSONTestSuite)
  - **BLNS:** "a list of strings which have a high probability of causing issues when used as user-input data" (MIT), as `blns.txt` (with comment sections) and `blns.json` (plain array) — [minimaxir/big-list-of-naughty-strings](https://github.com/minimaxir/big-list-of-naughty-strings)
- **Benchmark-based tool studies hit limits that more data would not fix:**
  - No black-box tool passed 60% coverage — [ACM TOSEM 2023](https://dl.acm.org/doi/10.1145/3597205) (search excerpt)
  - Tools are held back by invalid values, missed dependencies and spec mismatches — [Kim et al.](https://arxiv.org/html/2204.08348v3)
  - Researchers compare coverage only, because "there is no standarized way among tools on how to report detected faults" — [arXiv 2507.20848](https://arxiv.org/pdf/2507.20848) (search excerpt)
- **LLM token cost of dataset-style generation:** 19,603 tokens per test case for RESTifAI, vs about 3 for AutoRestTest — [arXiv 2608.17546](https://arxiv.org/html/2608.17546) (search excerpt)
- **A case where a domain dataset matters:** in Rinha de Backend 2026, detection quality is an independent ±3000 component of the score, weighted against false positives, false negatives and HTTP errors. Participants' solutions search over 3M reference vectors — [Rinha 2026 README](https://github.com/zanfranceschi/rinha-de-backend-2026/blob/main/docs/br/README.md), [participant repo](https://github.com/muanlartins/rinha-de-backend-2026) (search excerpt)

### Inferences

**Cost/benefit verdict (time and token figures are estimates)**

| Approach | Setup time | LLM tokens | What it catches | Verdict |
|---|---|---|---|---|
| Schemathesis on a spec-derived OpenAPI file | 5–25 min, mostly writing the OpenAPI | about 0 at run time | 5xx, schema and status mismatches, invalid input wrongly accepted, valid input wrongly rejected, boundary values, use-after-free, auth gaps | **Must** |
| LLM-written rule tests in Hurl (separate test writer) | 20–40 min | tens of thousands (estimate) | Business rules, exact values, status choices: the things hidden tests assert | **Must** |
| Small corpora (BLNS strings in every string field; selected JSONTestSuite `n_` files as request bodies) | 5–10 min with a short loop script | 0 | Unicode and parser crashes (500s), encoding bugs | **Nice to have**, one pass |
| Large API datasets (WFD/EMB, APIs.guru, Defects4REST) | Hours; Docker or several JDKs (WFD) | High if adapted with an LLM | Nothing specific to your API; no expected answers for your spec | **Skip** |
| LLM-generated bulk input sets ("1000 sample requests") | 10–30 min | High (prompt-heavy approaches cost ~20K tokens per test) | Mostly what property-based generation already covers | **Skip**; use the LLM for expected answers, not volume |
| Small labeled domain dataset (50–200 cases) | 20–40 min | Moderate | Accuracy, F1 and confusion matrix for classification or extraction outputs | **Do it only if output quality is graded** |

**Why spec-derived testing wins**
- What makes a test valuable is its expected answer: what the correct response is. External datasets bring inputs without expected answers for your spec.
- Inputs without expected answers can only check "no 5xx and schema-valid", which Schemathesis already does at no token cost.

**When a domain dataset is useful**
- **When:** the API's correctness is statistical rather than rule-based. Examples: NLP intent or sentiment classification, entity or field extraction, fraud or anomaly flags, recommendation or search relevance, and fuzzy matching or deduplication.
- **How:**
  - Build 50–200 labeled cases: the spec's examples, plus LLM-generated variants that a human checks, plus a few public samples if the domain matches.
  - Keep a held-out split so prompts or thresholds aren't tuned to the test data.
  - Measure the same metric the grader likely uses (accuracy or F1; or a weighted FP/FN cost, as in Rinha 2026).
- **Weight errors the way the grader does.** Rinha 2026 penalizes HTTP errors more than wrong answers, so a degraded fallback answer beats a 500 or a timeout.

### Gaps
- I found no study that directly compares the cost-effectiveness of "testing against an external dataset" with "spec-derived property tests" for a single API. The verdict is reasoned from what each dataset is for, plus measured tool coverage and defect detection.
- The Defects4REST full text (ACM returned 403) was not available, so I have no per-category detection breakdown. That would show which defect types tools miss most.
- I could not verify the size and contents of the Rinha 2026 reference dataset beyond participants' descriptions (3M vectors).

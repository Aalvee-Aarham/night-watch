# Hosting a small always-on HTTP/JSON API on Azure for Students (plus free backups) for a ~4-day grading window

Research date: 2026-12-10. Prices come from the public Azure Retail Prices API, queried 2026-12-10 (USD list prices, pay-as-you-go). "ACA" = Azure Container Apps.

## 1. What does Azure for Students include (late 2026), and which region and quota limits do student subscriptions commonly hit?

### Takeaway
Azure for Students gives $100 of credit for 12 months with no credit card. It also gives a large set of free amounts, including 750 h/month each of B1s, B2pts v2 and B2ats v2 VMs, App Service F1, and an "Always" free ACA grant of 180k vCPU-s, 360k GiB-s and 2M requests. The two blockers most likely to hit a deployment are these:
- Since about Aug 2025, a Microsoft-managed "Allowed resource deployment regions" policy (`sys:regionrestriction`) locks each student subscription to about 5 regions, and the list differs per subscription.
- ACR Tasks (`az acr build`) are paused for subscriptions funded by free credit, including Azure for Students. This was still the case in Oct 2026.

There is also a small hard vCPU quota, typically 6 regional vCPUs, and no quota increases are allowed.

### Cited Findings
**The offer itself**
- $100 credit "to use on Azure services within 12 months"; no credit card; one account per person; renew annually while a student; not usable on Marketplace offers — [Azure for Students offer page](https://azure.microsoft.com/en-us/free/students/); confirmed: "$100 in Azure credits, with no credit card required. This credit is valid for one year. You can renew each year that you're an active student" — [Microsoft Learn: What is Azure for Students? (updated 2026-08-03)](https://learn.microsoft.com/en-us/azure/education-hub/about-azure-for-students)

**Free amounts listed for students (12 months)**
- VMs: 750 hours each of B1s, B2pts v2 (Arm) and B2ats v2 (AMD).
- PostgreSQL Flexible Server Burstable B1MS: 750 h, 32 GB storage and 32 GB backup. MySQL gets the same.
- Azure Container Registry: 1 Standard registry with 100 GB.
- Cloud Shell: 5 GB.
- Source: [Azure for Students offer page](https://azure.microsoft.com/en-us/free/students/)

**Free amounts listed as "Always"**
- App Service: "Up to 10 web or API apps, 1 GB storage, 1 hour per day" (the F1 tier).
- ACA: 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests.
- Functions: 1M requests.
- Cosmos DB: 1,000 RU/s and 25 GB.
- Azure SQL Database: 100,000 vCore-seconds serverless.
- Static Web Apps: 100 GB bandwidth.
- Source: [Azure for Students offer page](https://azure.microsoft.com/en-us/free/students/)

**The ACA free grant in detail**
- It is per subscription per calendar month. Health-probe requests aren't billable, and only requests from outside the environment count — [Microsoft Learn: Billing in Azure Container Apps (updated 2026-03-25)](https://learn.microsoft.com/en-us/azure/container-apps/billing)

**When the credit runs out**
- After the $100 is used, Microsoft emails you to choose pay-as-you-go. If you don't move, "your subscription and products will be disabled" — [Azure for Students offer page](https://azure.microsoft.com/en-us/free/students/)

**Region restriction**
- Microsoft enforces an "Allowed resource deployment regions" policy on Azure for Students:
  - Policy definition `b86dabb9-b578-4d7b-b842-3b45e95769a1`, assignment ID `sys:regionrestriction`.
  - Error code: `RequestDisallowedByAzure`, "Azure restricts deployments to a set of allowed regions for this subscription".
  - Users can't edit the assignment, because its ID starts with `sys:`.
  - Source: [Microsoft Q&A: Unable to deploy because of "Allowed resource deployment regions"](https://learn.microsoft.com/en-au/answers/questions/5952979/azure-for-students-unable-to-deploy-resources-beca); [Microsoft Q&A: student subscription region error](https://learn.microsoft.com/en-us/answers/questions/5535918/azure-student-subscription-region-error)
- The restriction started around Aug 2025 and is attributed to limited capacity. A volunteer moderator said in July 2026 that the list can't be expanded and suggested a separate Pay-As-You-Go subscription for blocked resources — [Tech Community: Azure for Students – Locations now restricted by policy](https://techcommunity.microsoft.com/discussions/microsoft-learn-for-educators/azure-for-students---locations-now-restricted-by-policy/4442469/replies/4461199); [Microsoft Q&A: region restriction / policy violation](https://learn.microsoft.com/en-us/answers/questions/5857451/region-restriction-policy-violation-issue-while-do)
- The list typically has about 5 regions and varies per subscription. Even East US or East US 2 can be blocked. One user's list was norwayeast, polandcentral, spaincentral, switzerlandnorth. Another user found that VMs and Web Apps weren't offered in their allowed regions — [ittrip guide: Finding Allowed Locations Policy Regions](https://en.ittrip.xyz/windows/troubleshooting/azure-students-regions); [Microsoft Q&A: Azure ML workspace on Azure for Students](https://learn.microsoft.com/en-us/answers/questions/5607096/issue-creating-azure-ml-workspace-azure-for-studen)
  - Conflict: one Q&A answer claims an Owner or Policy Contributor can edit the assignment. That contradicts the `sys:` reports, so treat it as wrong.

**How to find your allowed regions**
- CLI: `az policy assignment list --subscription <SUB_ID> --query "[?parameters.listOfAllowedLocations.value!=null].parameters.listOfAllowedLocations.value[]" -o tsv`
- Portal: Policy > Assignments > "Allowed resource deployment regions" > parameters.
- If the CLI returns nothing, contact support.
- Source: [ittrip guide](https://en.ittrip.xyz/windows/troubleshooting/azure-students-regions)

**Quota limits**
- vCPU quota: students report "Total Regional vCPUs: 6 · BS family: 4", and "a regional quota of 6 vCPUs" — [Microsoft Q&A: single-node AKS within a 6-vCPU quota](https://learn.microsoft.com/en-us/answers/questions/6006796/azure-for-students-can-i-deploy-a-single-node-aks); 4–6 regional vCPUs and increases usually not allowed — [Microsoft Q&A: Databricks quota exceeded](https://learn.microsoft.com/en-us/answers/questions/5511688/how-to-resolve-azure-quota-exceeded-exception-on-d)
- Official: "Azure for Students subscriptions aren't eligible for limit or quota increases" — [Microsoft Learn: Azure subscription and service limits](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/azure-subscription-service-limits)
- SKU eligibility is separate from quota. A size can return `NotAvailableForSubscription` even when vCPUs are left. Check with `az vm list-usage --location <region>` — [Microsoft Q&A: enable VM sizes in an allowed region](https://learn.microsoft.com/en-us/answers/questions/6017723/request-to-enable-vm-sizes-in-an-allowed-region-az)
- ACA quotas: Managed Environment Count is per subscription per region, and Consumption Cores are per environment. "Your default quotas depend on factors that include the age and type of your subscription". View them with `az containerapp env list-usages -g <rg> -n <env>`. An environment-creation failure caused by regional capacity is not a quota issue, and raising quota won't fix it — [Microsoft Learn: Quotas for Azure Container Apps (updated 2026-10-16)](https://learn.microsoft.com/en-us/azure/container-apps/quotas)

**ACR Tasks pause**
- `az acr build` fails with "(TasksOperationsNotAllowed) ACR Tasks requests for the registry … are not permitted". ACR is "pausing ACR Task runs that are funded by Azure free credits (Free Trial, Azure for Students, or promotional credits)" — [Microsoft Q&A: az acr build TasksOperationsNotAllowed](https://learn.microsoft.com/en-us/answers/questions/5911549/az-acr-build-giving-tasksoperationsnotallowed-erro); Microsoft employee confirmation for student accounts (Feb 2024) — [Microsoft Q&A: Push with ACR Task are not permitted](https://learn.microsoft.com/en-us/answers/questions/1528748/push-with-acr-task-are-not-permitted)
- Still observed on 2026-10-25 on a free-credit subscription. `az acr import` of a prebuilt image still works — [GitHub issue mbiszczanik/skycraft #431](https://github.com/mbiszczanik/skycraft/issues/431)
- ACR Tasks is also disabled on "many trial, free and new pay-as-you-go subscriptions". Cloud Shell is not a Docker host — [GitHub PR acsgunx/Akshaya #24](https://github.com/acsgunx/Akshaya/pull/24)

### Inferences
- Do the region check before anything else. If no South Asia region (centralindia, southindia, westindia, southeastasia) is in the list, use the nearest allowed region. Pick it by where the graders are, not where the developer is.
- Also check that the service exists in that region. This command lists the regions where ACA environments are offered: `az provider show -n Microsoft.App --query "resourceTypes[?resourceType=='managedEnvironments'].locations | [0]"`.
- Treat any workflow that builds images inside Azure as likely to fail on this subscription. That includes `az acr build`, and `az containerapp up --source .` when a Dockerfile is present, because that path uses an ACR quick-task build (see Q3). Build images outside Azure, for example in GitHub Actions, and push them with a plain `docker push`. That push is not an ACR Task.
- A 6-vCPU regional cap is plenty for this API. It rules out big VMs for local LLMs.

### Gaps
- No official Microsoft page lists the allowed regions or a fixed vCPU number for student subscriptions. All the evidence is from user reports on Q&A.
- I did not verify whether the student offer includes the classic free-account extras: 2× 64 GB P6 managed disks, 1,500 public IP hours and 100 GB bandwidth. The student page I fetched doesn't list them.
- The exact default ACA "Managed Environment Count" and "Consumption Cores" for student subscriptions aren't published.

## 2. Which option gives the lowest latency and highest reliability for thousands of graded requests, and what does ~4–5 days cost on each?

### Takeaway
**Primary recommendation: ACA consumption plan with `min-replicas` ≥ 1 (better: 2).**
- Run a 0.25–0.5 vCPU / 0.5–1 GiB Rust container, in single-revision mode, with the image pinned by digest.
- No cold start, auto-restart on crash, HTTPS by default.
- Cost is $0 to about $8 for 5 days. A single 0.5 vCPU / 1 GiB replica for 4 days fits entirely inside the monthly free grant.

**Equal-reliability fallback: App Service B1 Linux (1 core, 1.75 GB) with Always On**, at $2.16 per 5 days in Central India.

**Avoid:**
- App Service F1: no Always On, sleeps, no SLA, "production not supported", tiny bandwidth quota.
- ACI: no free grant and no built-in TLS.
- Free-hour VMs, unless you accept running your own operations: 1 GiB RAM, burstable CPU, you manage TLS and restarts.

### Cited Findings
**ACA rates (Retail API)**
- Central India and East US: active vCPU $0.000024/s, idle vCPU $0.000003/s, memory $0.000003/GiB-s (the same active and idle), requests $0.40 per 1M.
- Southeast Asia: active vCPU $0.000034/s, idle vCPU $0.000004/s, memory $0.000004/GiB-s.
- Source: [Azure Retail Prices API – Container Apps, centralindia](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Azure%20Container%20Apps%27%20and%20armRegionName%20eq%20%27centralindia%27)

**ACA billing rules**
- With min replicas > 0, a replica sitting at the minimum count is billed at the idle rate when all of these hold: it is not processing HTTP requests, it uses < 0.01 vCPU, and it receives < 1,000 bytes/s.
- Above the minimum count, all replicas are billed at the active rate.
- At zero replicas, there is no charge.
- Source: [Microsoft Learn: ACA billing](https://learn.microsoft.com/en-us/azure/container-apps/billing)
- You can "keep a minimum capacity always running in idle mode", charged at a reduced rate — [Azure Container Apps pricing page FAQ](https://azure.microsoft.com/en-us/pricing/details/container-apps/)

**ACA sizes, restarts and timeouts**
- Consumption sizes run from 0.25 vCPU / 0.5 Gi up to 4.0 vCPU / 8.0 Gi per app, in 0.25 / 0.5 Gi steps. A *Consumption-only* environment caps at 2 cores / 4 Gi. "If a container crashes, it automatically restarts." Liveness, readiness and startup probes are supported. Images must be linux/amd64 and up to 8 GB — [Microsoft Learn: Containers in ACA](https://learn.microsoft.com/en-us/azure/container-apps/containers)
- ACA ingress has a 240-second request timeout. Envoy cancels the request and returns 502/504. On Consumption it can't be raised. It is unclear whether this is an idle or a total timeout — [Azure OSS Developer Support blog](https://azureossd.github.io/2023/03/22/Troubleshooting-ingress-issues-on-Azure-Container-Apps/); [Microsoft Q&A: Premium ingress timeout](https://learn.microsoft.com/en-us/answers/questions/2280978/unable-to-use-premium-ingress-mode-to-extend-http)
- Min replicas defaults to 0. KEDA removes the last replica after a 300 s cooldown, so the first request after that is a cold start. The fix is `--min-replicas 1` — [maazzindani.com: ACA first request timeout after idle](https://www.maazzindani.com/fix/azure-container-apps-first-request-timeout-after-idle/)
- If ingress is on and no probes are defined, ACA adds a default TCP startup probe — [ACA Practical Guide: Ingress](https://yeongseon.github.io/azure-container-apps-practical-guide/platform/networking/ingress/)

**App Service limits (Free tier, compared with Basic)**
- CPU: 3 CPU-minutes per 5 minutes and 60 CPU-minutes per day. Basic is unlimited.
- Memory: 1,024 MB per plan.
- Always On: "Not available" on Free; available on Basic and Standard.
- Bandwidth: 165 MB. Basic is unlimited.
- Custom domains: 0, only an azurewebsites.net subdomain with a wildcard cert.
- Basic scales out to 3 dedicated instances.
- Source: [Microsoft Learn: App Service limits](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/azure-subscription-service-limits)

**App Service specs and prices**
- Linux specs: F1 is shared with 60 CPU-min/day and 1 GB RAM; B1 has 1 core and 1.75 GB; B2 has 2 cores and 3.5 GB; B3 has 4 cores and 7 GB; P0v3 has 1 vCPU and 4 GB.
- On the free plan, "Use of free plan for production workloads is not supported", and it has no SLA — [Azure App Service Linux pricing page](https://azure.microsoft.com/en-us/pricing/details/app-service/linux/)
- Linux prices: B1 $0.018/h in Central India and Southeast Asia, $0.017/h in East US; B2 $0.036/h; B3 $0.072/h; P0v3 $0.082/h in Central India; F1 $0 — [Azure Retail Prices API – App Service, centralindia](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Azure%20App%20Service%27%20and%20armRegionName%20eq%20%27centralindia%27)

**VM, ACI and networking prices**
- Linux VMs per hour: B1s $0.0112 in Central India, $0.0132 in Southeast Asia, $0.0104 in East US. B2ats v2 $0.00615 in Central India, $0.0094 in East US. B2pts v2 $0.0056 in Central India. B2als v2 $0.0246 and B2as v2 $0.0492 in Central India — [Azure Retail Prices API – VMs](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Virtual%20Machines%27%20and%20armRegionName%20eq%20%27centralindia%27%20and%20armSkuName%20eq%20%27Standard_B2ats_v2%27)
- Standard static public IPv4: $0.005/h in Central India. Managed disks per month: P6 64 GB $10.21, E4 32 GB $2.64, S4 32 GB $1.69 — [Azure Retail Prices API – IP addresses](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Virtual%20Network%27%20and%20armRegionName%20eq%20%27centralindia%27)
- ACI in Central India: vCPU $0.0426/h, memory $0.00466/GB-h, no free grant — [Azure Retail Prices API – Container Instances](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Container%20Instances%27%20and%20armRegionName%20eq%20%27centralindia%27)

### Inferences
**Cost for the window (my arithmetic on the list prices above).** 5 days = 432,000 s = 120 h. The monthly free grant is assumed unused. Central India rates unless noted.

| Option | Spec | 4–5 day cost | Cold start / always-on | Notes |
|---|---|---|---|---|
| ACA, 1 replica, 0.25 vCPU / 0.5 GiB, min=max=1 | ~0.5 GiB | **$0** for 5 days (108k vCPU-s and 216k GiB-s, inside the grant) | none (min=1) | Enough for a lean Rust API. Scale-out replicas cost extra. |
| ACA, 1 replica, 0.5 vCPU / 1 GiB, min=1 | 1 GiB | **$0 for 4 days**. The grant covers about 100 h at this size. 5 days: $0.32 if mostly idle, $1.08 if always active. | none | Sweet spot |
| ACA, 2 replicas × 0.5 vCPU / 1 GiB (redundant) | 2 × 1 GiB | $2.27 mostly idle to $7.56 always active (5 days). Southeast Asia: $3.02 to $10.58. | none | Best for "never down" |
| ACA, 4 vCPU / 8 GiB (local-LLM case) | 8 GiB | $13.93 idle to $46.44 active | none | Needs a workload-profiles environment |
| App Service F1 | shared, 1 GB | $0 | **sleeps when idle, no Always On** | 165 MB bandwidth quota, no SLA, "not for production" |
| App Service B1 Linux + Always On | 1 core / 1.75 GB | $2.16 (one instance), $4.32 (two) | none | Simple, mature |
| App Service B2 / B3 | 2c/3.5 GB, 4c/7 GB | $4.32 / $8.64 | none | B3 is the cheapest 4-core box for llama.cpp |
| VM B1s / B2ats v2 / B2pts v2 (750 free h) | believed 1 GiB RAM | compute $0 (list price $0.67–1.34). Plus public IP $0.60, plus disk about $0.28–1.68 prorated if not free. | none | You run TLS (Caddy), systemd, patching. Burstable CPU. |
| ACI 1 vCPU / 1.5 GB | 1.5 GB | $5.95 | none | No managed TLS or free grant. Worse value than ACA. |

**Latency**
- Any always-warm option (ACA min ≥ 1, App Service Always On, VM) serving a Rust binary adds only single-digit milliseconds of compute. The network round-trip to the graders dominates. Region choice, inside the allowed list, matters more than the service.

**Reliability**
- ACA with min-replicas = 2 survives a single replica restart and auto-restarts crashed containers. App Service B1 with one instance is a single point of failure during platform restarts. You can run 2 instances on Basic for $4.32.
- A VM adds failure modes you have to own: OS, TLS renewal, burst-credit exhaustion, host maintenance.
- Thousands of requests sit far below ACA's 2M free requests.

**Why F1 fails this use case**
- CPU is not the problem. At about 1–5 ms of CPU per request, 3 CPU-min per 5 min allows roughly 36k–180k requests per 5 minutes.
- The problems are idle unload with no Always On, the 165 MB bandwidth quota (the period wasn't confirmed; commonly per day), and the "no production / no SLA" status.

**Functions custom handlers**
- Not researched. They bring no advantage over ACA for a plain HTTP API, and add cold-start and plan complexity.

### Gaps
- The VM specs (B1s, B2ats v2 and B2pts v2 at 1 GiB RAM; B2als v2 at 4 GiB; B2as v2 at 8 GiB) and the burst baselines come from memory and weren't verified this session. Check with `az vm list-skus -l <region> --size Standard_B2 -o table`.
- I didn't verify the App Service request timeout (commonly cited as 230 s), the F1 idle-unload delay, or what F1 does when its quotas are exceeded.
- I found no SLA numbers for ACA or App Service Basic in this pass.
- I don't know how the ACA free grant is split between active and idle seconds. The cost ranges above bracket both cases.

## 3. Fastest deploy paths from Windows without local Docker or Rust: exact commands, default HTTPS domains, Rust specifics

### Takeaway
For Rust on a student subscription, the fastest *reliable* path is:
1. **GitHub Actions builds the Docker image and pushes it to GHCR.** Make the package public so no registry credentials are needed.
2. **`az containerapp create --image ghcr.io/...@sha256:<digest>`** from Windows.

`az containerapp up --source .` is the documented "fastest" command. But its no-Dockerfile build supports only .NET, Node.js, PHP and Python. Rust therefore needs a Dockerfile, which goes through ACR builds, which are paused on free-credit subscriptions.

The zero-container alternative is a statically linked Linux binary built in GitHub Actions, zip-deployed to App Service B1 Linux with a startup command.

### Cited Findings
**What `az containerapp up` does**
- `az containerapp up --name <app> --source <dir> --ingress external` creates a resource group, an environment with a Log Analytics workspace, and an ACR registry. It builds the image "by using the Dockerfile if it exists", pushes it, and deploys. If the Dockerfile has `EXPOSE`, ingress and target port come from it — [Microsoft Learn: az containerapp up (updated 2026-07-13)](https://learn.microsoft.com/en-us/azure/container-apps/containerapp-up)
- Without a Dockerfile, the supported languages are only ".NET, Node.js, PHP, Python". If it hangs "waiting for the Cloud Build agent", rerun it; you can use `--debug` — [same page](https://learn.microsoft.com/en-us/azure/container-apps/containerapp-up)
- Setup steps: `az login`, `az extension add --name containerapp --upgrade`, `az provider register --namespace Microsoft.App`, `az provider register --namespace Microsoft.OperationalInsights` — [same page](https://learn.microsoft.com/en-us/azure/container-apps/containerapp-up)
- `az containerapp up --repo <github-url>` creates a GitHub Actions workflow that "automatically builds and deploys your app when future changes are pushed". Rerunning it creates duplicate workflows. Use `az containerapp update` for scale and resource settings — [same page](https://learn.microsoft.com/en-us/azure/container-apps/containerapp-up)

**Why the ACR route fails**
- `az acr build` is an ACR Tasks "quick task" and is rejected on Azure for Students with `TasksOperationsNotAllowed` — [Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/5911549/az-acr-build-giving-tasksoperationsnotallowed-erro); [GitHub PR #24](https://github.com/acsgunx/Akshaya/pull/24)

**Image hygiene**
- Avoid static tags such as `latest`. Docker Hub pull rate limits can stop containers from starting, so use a registry with sufficient limits — [Microsoft Learn: Containers in ACA](https://learn.microsoft.com/en-us/azure/container-apps/containers)

**App Service zip deploy and startup**
- Zip deploy: `az webapp deploy --resource-group <rg> --name <app> --src-path <file>.zip` unzips to `/home/site/wwwroot`. A startup script can be deployed with `--type=startup` — [Microsoft Learn: Deploy files to App Service](https://learn.microsoft.com/en-us/azure/app-service/deploy-zip)
- On container start, App Service sends a request to `/robots933456.txt`. The app must answer with any status code, or the container restarts in a loop — [Microsoft Learn: App Service on Linux FAQ](https://learn.microsoft.com/en-us/troubleshoot/azure/app-service/faqs-app-service-linux-new) (via search summary)
- Default App Service domain: "azurewebsites.net subdomain only" on Free, with a wildcard cert for `*.azurewebsites.net` by default — [Microsoft Learn: App Service limits](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/azure-subscription-service-limits)
- Rust cross-compile guidance uses the `x86_64-unknown-linux-musl` target for a static Linux binary — [Rust FAQ: deploy Rust to Azure Functions](https://www.rustfaq.org/en/how-to-deploy-rust-applications-to-azure-functions/)

### Inferences
The step-by-step commands below are my synthesis. Flags marked "verify" weren't checked against the CLI reference this session; run `az <cmd> -h` to confirm. Put each command on one line in PowerShell, or use a backtick for line continuation.

**Step 0 — pre-flight (do today; this is what blocks most often)**
```
az login
az account show --query "{name:name, id:id, quotaId:subscriptionPolicies.quotaId, state:state}"
az policy assignment list --query "[?parameters.listOfAllowedLocations.value!=null].parameters.listOfAllowedLocations.value[]" -o tsv
az extension add --name containerapp --upgrade
az provider register --namespace Microsoft.App
az provider register --namespace Microsoft.OperationalInsights
az provider show -n Microsoft.App --query "resourceTypes[?resourceType=='managedEnvironments'].locations | [0]"
```
The expected student quotaId is `AzureForStudents_2018-01-01`; see Q5's sources.

**Step 1 — build the Rust image without local tools (GitHub Actions to GHCR)**

Dockerfile (multi-stage, about 20–40 MB final image):
```
FROM rust:1-bookworm AS build
WORKDIR /src
COPY . .
RUN cargo build --release --locked
FROM gcr.io/distroless/cc-debian12
COPY --from=build /src/target/release/<bin> /app
EXPOSE 8080
ENTRYPOINT ["/app"]
```
The workflow `.github/workflows/image.yml` uses `workflow_dispatch` only, so there is no auto-deploy on push:
- `permissions: packages: write`
- `docker/login-action@v3` to ghcr.io with `GITHUB_TOKEN`
- `docker/build-push-action@v6` with `push: true` and a lowercase tag, `ghcr.io/<owner>/<repo>:v1`
- echo `steps.<id>.outputs.digest`

After the first push, set the GHCR package visibility to Public, so ACA or App Service pulls it with no credentials.

**Step 2 — deploy to ACA (the recommended primary)**
```
az group create -n rg-grade -l <allowed-region>
az containerapp env create -n env-grade -g rg-grade -l <allowed-region>
az containerapp create -n api -g rg-grade --environment env-grade --image ghcr.io/<owner>/<repo>@sha256:<digest> --ingress external --target-port 8080 --cpu 0.5 --memory 1.0Gi --min-replicas 2 --max-replicas 5 --revisions-mode single --query properties.configuration.ingress.fqdn -o tsv
```
- The output is an HTTPS FQDN under `*.azurecontainerapps.io` (from memory; not re-verified this session).
- `--revisions-mode`: verify the flag name.
- Probes: export with `az containerapp show -n api -g rg-grade -o yaml > app.yaml`, add liveness and readiness `httpGet` on `/health`, then run `az containerapp update -n api -g rg-grade --yaml app.yaml`. This creates a new revision, so do it before the freeze.

**Alternative A — `az containerapp up --source .`** Only worth one try, since it is expected to fail with TasksOperationsNotAllowed when a Dockerfile is present. It works without a Dockerfile only for .NET, Node.js, PHP and Python.

**Alternative B — App Service B1 with a zip-deployed static binary (no containers, no ACR)**
1. GitHub Actions runs `cargo build --release --target x86_64-unknown-linux-musl` and uploads `app.zip`. Azure Cloud Shell with rustup is a possible substitute, but it's unverified.
2. Then run:
```
az appservice plan create -g rg-grade -n plan-grade --is-linux --sku B1 -l <allowed-region>
az webapp create -g rg-grade -p plan-grade -n <globally-unique-name> --runtime "NODE:22-lts"
az webapp config appsettings set -g rg-grade -n <name> --settings WEBSITES_PORT=8080 SCM_DO_BUILD_DURING_DEPLOYMENT=false
az webapp config set -g rg-grade -n <name> --always-on true --startup-file "chmod +x /home/site/wwwroot/app && /home/site/wwwroot/app"
az webapp deploy -g rg-grade -n <name> --src-path app.zip --type zip
```
- Any blessed Linux runtime works as the base, because the startup command replaces it.
- The binary must bind `0.0.0.0:$PORT` (8080) and return something for `/robots933456.txt`.
- Custom-container variant: `az webapp create ... --container-image-name ghcr.io/<owner>/<repo>@sha256:<digest>` plus `WEBSITES_PORT=8080`. Verify the flag name; older CLI versions use `--deployment-container-image-name`.
- `az webapp up` targets supported runtimes (Python, Node, .NET and others) with an Oryx build, so it isn't suited to Rust (inference).

**Alternative C — VM on free hours plus Caddy**
```
az vm create -g rg-grade -n vm-grade -l <allowed-region> --image Ubuntu2404 --size Standard_B2ats_v2 --admin-username azureuser --generate-ssh-keys --public-ip-sku Standard --public-ip-address-dns-name <label>
az vm open-port -g rg-grade -n vm-grade --port 80,443 --priority 900
```
- Then `scp` the musl binary and add a systemd unit with `Restart=always`.
- Install Caddy with the Caddyfile `<label>.<region>.cloudapp.azure.com { reverse_proxy 127.0.0.1:8080 }`. That gives automatic Let's Encrypt HTTPS.
- B2pts v2 is Arm, so it needs an aarch64 binary and an arm64 image.
- Verify the image alias and the multi-port syntax.

### Gaps
- I didn't confirm whether the no-Dockerfile "Cloud Build" path of `up --source` also relies on ACR Tasks and so is also blocked. That only matters if the API isn't Rust.
- I didn't verify whether App Service accepts a `@sha256:` digest reference, or whether zip deploy preserves the executable bit. The `chmod` in the startup command is a precaution.
- I didn't verify GitHub Actions minute limits for private repos.
- I didn't confirm whether new App Service apps get a randomized "unique default hostname" (`<name>-<hash>.<region>-01.azurewebsites.net`) rather than plain `<name>.azurewebsites.net`.

## 4. Keeping it online and unchanged for 4–5 days: auto-deploy, pinning, revisions, probes, monitoring, budgets, and what happens when credit or the subscription runs out

### Takeaway
"Unchanged" means: pin the image by digest, use single-revision mode, wire up no CI/CD (or disable the workflow), and add a `CanNotDelete` lock. Never use `az containerapp up --repo`, which installs an auto-deploy workflow.

"Never down" means:
- min-replicas ≥ 1 (better 2), plus HTTP liveness and readiness probes. ACA restarts crashed containers.
- An external uptime check.
- Enough credit headroom and subscription validity.

When the credit runs out, the subscription is disabled. VMs are deallocated, storage goes read-only and services stop. So the real risks are other forgotten resources draining the $100, and the 12-month anniversary falling inside the grading window.

### Cited Findings
**Change control**
- Changes to an ACA app's `template` section create a new revision. Use unique tags or digests rather than `latest` — [Microsoft Learn: Containers in ACA](https://learn.microsoft.com/en-us/azure/container-apps/containers)
- `az containerapp up --repo` creates a GitHub Actions workflow that redeploys on every push — [Microsoft Learn: az containerapp up](https://learn.microsoft.com/en-us/azure/container-apps/containerapp-up)

**Probes and restarts**
- ACA supports liveness, readiness and startup probes (`httpGet` or `tcpSocket`), and auto-restarts crashed containers — [Microsoft Learn: Containers in ACA](https://learn.microsoft.com/en-us/azure/container-apps/containers)
- Health-probe requests aren't billed — [Microsoft Learn: ACA billing](https://learn.microsoft.com/en-us/azure/container-apps/billing)

**Always On**
- Always On is not available on App Service Free or Shared; it is available on Basic and above — [Microsoft Learn: App Service limits](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/azure-subscription-service-limits)

**When the credit runs out**
- "If you exhaust your available credits, your Azure subscription will be disabled". You may then upgrade to Pay-As-You-Go — [Azure for Students offer details (MS-AZR-0170P)](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p) (via search summary)
- "Disabled" means VMs are deallocated, temporary IPs are freed, storage is read-only and other services are disabled. Resources aren't deleted immediately — [Microsoft Q&A: Student Subscription](https://learn.microsoft.com/en-us/answers/questions/5872554/student-subscription) (via search summary)
- If the subscription isn't upgraded within 90 days after the free subscription ends, products are decommissioned and the subscription can't be reactivated. A disabled subscription stays disabled for 1–90 days depending on type, then is deleted — [Azure for Students offer details](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p); [Microsoft Learn: subscription states](https://learn.microsoft.com/en-us/azure/cost-management-billing/manage/subscription-states) (both via search summary)
- A "Renew" prompt can appear up to 30 days before the anniversary — [Microsoft Q&A: Azure for Students subscription expired](https://learn.microsoft.com/en-us/answers/questions/5877580/azure-for-students-subscription-expired-need-react) (via search summary)

**Checking credit and budgets**
- Remaining credit shows in the Microsoft Azure Sponsorships portal, whose "View cost details" opens Cost Management. A Q&A answer recommends Cost Management budgets with 50/75/90% alerts on the student subscription — [Microsoft Q&A: How can I see my credits in student account](https://learn.microsoft.com/en-us/answers/questions/6057534/how-can-i-see-my-credits-in-student-account)
- Budgets only alert; they don't stop resources. Usage data can lag by a day or more. One blog says the budget option may not be available on every subscription — [KloudVin: Azure free account, credits and spending caps](https://kloudvin.com/article/azure-free-account-credits-budgets-spending-caps/); [certtulen.in: Azure for Students credits in India](https://certtulen.in/blogs/azure-for-students-free-credits-india/)

### Inferences
**Freeze checklist** (run at least 24–48 h before the deadline):
1. Deploy by digest (`image@sha256:…`).
2. `--revisions-mode single`.
3. min-replicas 2, max-replicas 3–5.
4. Probes on a cheap `/health`.
5. Record the FQDN and digest.
6. `az lock create --name freeze --resource-group rg-grade --lock-type CanNotDelete`.
7. Disable or delete any GitHub workflow that targets Azure (`gh workflow disable <file>` or the GitHub UI), and never connect `--repo`.
8. If you pull from GHCR, keep the package public so no registry token can expire mid-window.

A ReadOnly lock is stronger but may break control-plane actions such as log streaming and secret listing. I didn't verify this, so prefer CanNotDelete.

**Monitoring**
- Use an external pinger, such as UptimeRobot's free tier, every 1–5 minutes on `/health`. It also proves reachability from outside Azure.
- Add an Azure Monitor metric alert (for example, ACA Replicas < 1 or 5xx count > 0) to email.
- Probe traffic and pings are tiny, so idle billing is barely affected.

**Credit**
- Before the window, delete everything else in the subscription: old VMs, AKS, Foundry deployments, Log Analytics with big ingestion.
- Confirm in the Sponsorships portal or Education Hub that the remaining credit is at least about $20 above the planned spend, and that the 12-month expiry date is after the window plus a few days.
- Set a Cost Management budget, for example $20 with alerts at 50/80/100%.

**Log Analytics**
- To avoid log-ingestion surprises, create the ACA environment with logs disabled or minimal. `--logs-destination none` is a candidate flag (verify).

### Gaps
- I didn't fetch the pricing for Azure Monitor availability tests or UptimeRobot's current free-plan terms (interval, commercial-use clause).
- I didn't verify whether `az consumption budget create` works on Azure for Students; the portal Budgets blade is the safer route.
- I didn't verify ACA planned-maintenance behaviour, that is, whether a single replica gets restarted during platform maintenance. That uncertainty is why min-replicas = 2 is recommended.

## 5. Running a small LLM: is a local quantized GGUF realistic on student resources, and can Azure OpenAI or Foundry be used on the credit?

### Takeaway
**Running locally on the free VMs is unrealistic**: they have 1 GiB RAM and burstable CPU.

**Feasible paid-from-credit options for a 0.5–1.5B Q4 GGUF with llama.cpp:**
- ACA consumption at 4 vCPU / 8 GiB: about $14–46 per 5 days.
- Cheaper: App Service B3 Linux (4 cores, 7 GB) at about $8.64 per 5 days.
- Expect roughly 10–30 tokens/s for 1.5B Q4 on 4 cores, lower on shared vCPUs. A 3B model gives roughly 8–10 tok/s.

**Azure OpenAI on a student subscription is unreliable.** Many students report "Quota insufficient", or zero quota plus region blocks. If it works, it is very cheap: gpt-4.1-nano costs $0.10 / $0.40 per 1M input/output tokens, and GPT-5 nano costs $0.05 / $0.40. All of it is billed to the $100 credit.

### Cited Findings
**Azure OpenAI and Foundry on student subscriptions**
- In July 2026, an Azure for Students user in France Central had every Azure OpenAI deployment fail with "Quota insufficient": GPT-4.1, GPT-5.5, GPT-4.1-mini and GPT-4o. Other regions returned "Resource was disallowed by Azure" — [Microsoft Q&A: Unable to deploy any Azure OpenAI model (student)](https://learn.microsoft.com/en-us/answers/questions/5949792/azure-for-students-unable-to-deploy-any-azure-open)
- Oct 2026 (an AI-generated answer): student subscriptions can request Azure OpenAI quota, but offer limits are "substantially lower and some models receive zero quota". The student quotaId is `AzureForStudents_2018-01-01`. Upgrading to pay-as-you-go doesn't guarantee capacity — [Microsoft Q&A: Can Azure for Students apply for AI model quota](https://learn.microsoft.com/en-us/answers/questions/6049719/can-azure-for-students-subscription-apply-for-ai-m)
- Most Foundry models are unavailable in students' allowed regions, and agent-capable models in East US and Sweden Central can't be forced — [Microsoft Q&A: Foundry models unavailable in my regions](https://learn.microsoft.com/en-ie/answers/questions/5915421/azure-ai-foundry-most-models-unavailable-in-my-reg); [Microsoft Q&A: Cannot deploy GPT models (student)](https://learn.microsoft.com/en-us/answers/questions/5915417/cannot-deploy-gpt-models-in-azure-ai-foundry-using)
- Models sold directly by Azure are billed through the subscription and consume the credit — [Microsoft Q&A: Foundry serverless deployment on Azure for Students](https://learn.microsoft.com/en-sg/answers/questions/5994365/foundry-serverless-deployment-using-azure-students) (via search summary)

**Azure OpenAI list prices** (East US, Global Standard, USD per 1M tokens input / output)

| Model | Input | Output |
|---|---|---|
| GPT-5 nano | $0.05 | $0.40 |
| gpt-4.1-nano | $0.10 | $0.40 |
| gpt-4o-mini | $0.15 | $0.60 |
| GPT-5.4 nano | $0.20 | $1.25 |
| GPT-5 mini | $0.25 | $2.00 |
| gpt-4.1-mini | $0.40 | $1.60 |
| GPT-5.4 mini | $0.75 | $4.50 |
| o4-mini | $1.10 | $4.40 |

Source: [Azure Retail Prices API – Foundry Models, eastus](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Foundry%20Models%27%20and%20armRegionName%20eq%20%27eastus%27)

**CPU inference benchmarks**
- Qwen2.5-1.5B-Instruct Q4_K_M (about 940 MB) on CPU with llama-bench: 28.57 tok/s for tg64. The CPU model isn't stated — [stephane-robert.info: llama.cpp on CPU](https://www.stephane-robert.info/en/docs/developper/programmation/python/llama-cpp/)
- DeepSeek-R1-Distill 1.5B (Qwen2.5-based) Q4_K_M on an AVX2 build: 17.07 tok/s. 7B models plateau at about 3.6 tok/s because of memory bandwidth — [GitHub nandan2003/edge-cpu-inference](https://github.com/nandan2003/edge-cpu-inference)
- 1–8B models give 8–30 tok/s on 4–8 dedicated cores, and 3B reaches 8–10 tok/s on 4 dedicated vCPUs — [Teclops AI: Can you run LLMs on CPU only?](https://tejasraundal.github.io/Teclops-AI/blog/can-you-run-llm-on-cpu-only-benchmarks-limits/)
- 1.5B models run at 2–10 tok/s on single-board computers — [arXiv 2604.24785](https://arxiv.org/html/2604.24785v2)

**Hosting limits for a local model**
- ACA consumption maxes out at 4 vCPU / 8 GiB per app, and only 2 / 4 Gi in a Consumption-only environment. The image limit is 8 GB — [Microsoft Learn: Containers in ACA](https://learn.microsoft.com/en-us/azure/container-apps/containers)
- App Service B3 Linux has 4 cores and 7 GB at $0.072/h — [App Service Linux pricing](https://azure.microsoft.com/en-us/pricing/details/app-service/linux/); [Retail Prices API](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Azure%20App%20Service%27%20and%20armRegionName%20eq%20%27centralindia%27)

### Inferences
**Token cost.** Example workload: 10,000 graded calls × (1,000 input + 300 output tokens) = 10M input + 3M output.
- GPT-5 nano: about $1.70. GPT-5-family reasoning tokens are billed as output, so expect this to be higher.
- gpt-4.1-nano: about $2.20.
- gpt-4o-mini: about $3.30.
- gpt-4.1-mini: about $8.80.

These costs are negligible against $100. The risk is getting non-zero quota in an allowed region at all.

**Test quota today.** Create a Foundry or OpenAI resource in each allowed region and try a gpt-4.1-nano or GPT-5-nano deployment. `az cognitiveservices usage list -l <region>` shows quota (verify).

**Local LLM**
- A 200-token answer at 10–20 tok/s takes 10–20 s. That's acceptable only if the grader's timeout allows it, and it sits well under ACA's 240 s ingress cap.
- Model weights baked into the image add start-up time. min-replicas = 1 keeps the model loaded.
- A 0.5B Q4 model (about 0.4 GB) is the only size that could squeeze onto a 1 GiB free VM, and it would be fragile.
- Overall ranking for an LLM-backed grader:
  1. Hosted API (Azure OpenAI if quota exists, otherwise another provider) called from the Rust API.
  2. Local 0.5–1.5B on App Service B3 or ACA 4 vCPU.
  3. Free 1 GiB VM, which isn't viable.

### Gaps
- I couldn't find a llama.cpp benchmark on Azure B-series, App Service, or ACA vCPUs specifically. The throughput figures come from desktop and SBC benchmarks.
- I found no official per-model default quota (tokens per minute) for the `AzureForStudents_2018-01-01` offer.
- I didn't check whether GPT-5-nano is actually deployable in South Asia regions.

## 6. Backup and alternative free hosts if Azure blocks something

### Takeaway
**Good always-on backups:**
- **Oracle Cloud Always Free**. Its Ampere A1 allowance is now **2 OCPU / 12 GB** per Oracle's docs; the 4 OCPU / 24 GB figure is **outdated**. It never sleeps, but has an idle-reclaim rule and capacity/account risks.
- **Google Cloud Run with min-instances = 1**: about $1–2 per 5 days, and it needs a billing account.
- **Cloudflare Workers** (Rust via workers-rs/Wasm): 100k requests/day free, 10 ms CPU per request, effectively no cold start. It only fits if the API is CPU-light and Wasm-compatible.

**Bad for graded latency** (they sleep):
- Render free: spins down after 15 min, about 1 min to wake.
- Koyeb free: scales to zero after 1 h, 1–5 s to wake, Frankfurt or Washington only.
- Railway free: $1/month credit, too small for 24/7.

**Fly.io**: reports conflict. A $5/month Free plan was reportedly reintroduced on 2026-11-23. Machines must be configured not to auto-stop.

### Cited Findings
**Oracle Cloud Always Free**
- Ampere A1: the first 1,500 OCPU-hours and 9,000 GB-hours per month, "equivalent to 2 OCPUs and 12 GB of memory". Also two VM.Standard.E2.1.Micro instances (1/8 OCPU, 1 GB each) — [Oracle docs: Always Free Resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- Idle reclaim: an instance counts as idle if, over 7 days, p95 CPU < 20%, network < 20%, and (A1 only) memory < 20% — [Oracle docs](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- Third-party sources say the A1 allowance was halved from 4/24 to 2/12, enforced from 2026-08-18. Sources disagree on whether existing tenancies are affected — [unixgaming.org](https://unixgaming.org/oracle-cloud-free-tier-vs-aws-gcp-game-servers-2026/); [leanopstech.com](https://leanopstech.com/blog/oracle-cloud-always-free-limits/)
- A Nov 2026 post reports reclamation and sudden account bans — [DEV Community: Oracle reclamation and account bans (Nov 2026)](https://dev.to/yuanqiang_leng_79a0c309a2/oracle-cloud-free-tier-reclamation-sudden-account-bans-nov-2026-the-15-minute-zero-data-loss-oh)

**Google Cloud Run**
- Free tier per billing account per month: 180,000 vCPU-s, 360,000 GiB-s, 2M requests on request-based billing — [Exodus: Cloud Run free tier explained](https://exodus.elim.io/blog/the-cloud-run-free-tier-explained)
- An idle min-instance is billed at about $0.0000025 per vCPU-s and per GiB-s, roughly $9.86/month for 1 vCPU / 512 MiB before the free tier. Sources disagree on whether the free tier offsets idle time — [c3x.dev: Cloud Run min instances cost](https://c3x.dev/blog/gcp-cloud-run-min-instances-cost/); [usage.ai: Cloud Run pricing 2026](https://www.usage.ai/blogs/gcp/cloud-run-pricing/)

**Render**
- Free web services spin down after 15 min idle and take about a minute to wake. 750 free hours per workspace per month. Paid plans start at $7/month (512 MB) and never sleep — [Render: Do Render apps sleep?](https://render.com/articles/do-render-apps-sleep-or-have-cold-starts); [GitHub community discussion #197645](https://github.com/orgs/community/discussions/197645)

**Koyeb**
- The free instance has 512 MB, 0.1 vCPU and 2 GB SSD, one per organization, in Frankfurt or Washington D.C.
- It scales to zero after 1 h without traffic, and this can't be disabled. Waking takes 1–5 s.
- A card is required. Koyeb has been owned by Mistral AI since Feb 2026.
- Sources: [srvrlss.io: Koyeb](https://www.srvrlss.io/provider/koyeb/); [Koyeb community forum](https://community.koyeb.com/t/issue-with-me-deployment/3343); [snapdeploy.dev](https://snapdeploy.dev/blog/koyeb-vs-free-container-tier)

**Fly.io**
- A Free plan with "$5 of usage every month" was reportedly announced on 2026-11-23 — [srvrlss.io: Fly.io pricing 2026](https://www.srvrlss.io/blog/fly-io-pay-as-you-go/); [agentdeals.dev: Fly.io](https://agentdeals.dev/vendor/fly-io)
- Contradicted by "no free tier" articles that describe a trial of 2 machine-hours or 7 days — [while.sh: Fly.io pricing 2026](https://www.while.sh/en/comparisons/fly-io-pricing/)
- Egress from India is $0.12/GB, and a 512 MB shared-cpu-1x costs about $3.69/month — [srvrlss.io](https://www.srvrlss.io/blog/fly-io-pay-as-you-go/)

**Railway**
- A one-time $5 trial for 30 days, then a Free plan with $1/month credit. Memory costs about $10/GB-month, so $1 covers about 100 MB for a month.
- Free services are capped at 1 vCPU and 0.5 GB. Hobby costs $5/month including $5 of usage.
- Sources disagree on forced sleep (an opt-in "Serverless" setting versus "no sleep") — [DEV: Railway pricing 2026](https://dev.to/abhijais1/railway-pricing-explained-plans-usage-rates-and-real-bills-in-2026-5h4l); [temps.sh](https://temps.sh/blog/railway-pricing-2026); [convika.com](https://convika.com/compare/railway-free-commercial-use/)

**Cloudflare Workers**
- Free plan: 100,000 requests/day per account (resets at 00:00 UTC; error 1027 when exceeded) and 10 ms CPU per invocation. I/O wait doesn't count toward CPU. 128 MB memory. The paid plan is $5/month — [gregale.dev: Workers free tier limits](https://gregale.dev/articles/cloudflare-workers-free-tier-limits); [workerfuse.com: limits cheat sheet](https://workerfuse.com/blog/cloudflare-workers-limits)
- Rust runs as Wasm through workers-rs. Every dependency must compile to `wasm32-unknown-unknown`, and the multi-threaded Tokio runtime doesn't work — [Cratefield: Rust backend on Workers](https://cratefield.com/blog/rust-backend-cloudflare-workers/)
- A measured test counted 225,027 requests in a day with no 1027 errors. Requests over 10 ms often still succeeded — [DEV: Workers free plan limits, measured](https://dev.to/devopsdaily/cloudflare-workers-free-plan-limits-measured-1phj)

### Inferences
**Backup ranking for "never down, low latency, no changes":**
1. Oracle A1 (2 OCPU / 12 GB, always on, could also host a small LLM). Keep it above the idle thresholds; serving the grading traffic plus a cron job does that. Sign up now, since account approval and A1 capacity can take time.
2. Cloud Run with `--min-instances 1` (`asia-south1` Mumbai is plausible; unverified). Its free grant matches ACA's.
3. Cloudflare Workers, if the API is pure-CPU-light Rust.

Avoid Render, Koyeb and Railway free tiers for grading, because of cold starts and sleeps.

**Failover.** A second host only helps if the submission allows a URL swap, or if you front both hosts with your own domain. Since the deployment "must not be changed", invest in one robust primary (ACA with 2 replicas) and keep a backup ready only for pre-deadline emergencies.

### Gaps
- I didn't fetch official pages for Cloud Run, Fly.io, Koyeb, Railway or Cloudflare. All figures are from 2026 third-party write-ups that quote them.
- I didn't verify the Cloudflare compressed-size limit, believed to be 3 MB on Free, which matters for Rust Wasm.
- I didn't verify whether Oracle sign-up currently requires a card, or how common A1 "out of capacity" errors are in Mumbai and Hyderabad.

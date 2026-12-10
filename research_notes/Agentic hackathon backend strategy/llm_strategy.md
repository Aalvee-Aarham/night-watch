# LLM Architecture Playbook for a Graded, High-Volume Rust API on a ~1 GB Host (as of 10 Dec 2026)

*Method note: provider pages were fetched on 10 Dec 2026. Azure prices come from a live query of the public Azure Retail Prices API (eastus2, "Foundry Models", Global standard) on 10 Dec 2026. Where a number comes only from a third-party tracker, or is older than Q4 2026, it is marked UNOFFICIAL or DATED.*

---

## Q1. Current free-tier limits, latency, and Azure pricing: which providers are fastest, and which have the highest daily caps?

### Takeaway
The free LLM landscape shrank a lot in 2026:
- GitHub Models was retired on 30 Jul 2026.
- Cerebras replaced its recurring free tier with a $5, 30-day trial.
- Hugging Face gives free users no monthly credits.
- Groq's free plan now publishes limits only for gpt-oss-20b, gpt-oss-120b and qwen3.8-27b: 30 RPM, 1K RPD, 8K TPM and 200K TPD each.

The recurring free capacity that is left is small. Groq allows about 500 requests/day per model, because the token-per-day cap binds first. Gemini 3.5 and 3.1 Flash-Lite allow about 500 RPD each (third-party readings). Cloudflare gives 10K neurons/day, which is about 1K–3.5K short requests. NVIDIA NIM allows about 40 RPM and is for prototyping only. OpenRouter `:free` allows 50/day, or 1,000/day after $10 of lifetime credit purchases. Mistral publishes no numbers.

The Azure for Students $100 credit is the only large, reliable pool. GPT-5 nano costs $0.05/$0.40 per 1M tokens and GPT-4.1 nano $0.10/$0.40, which is about 1.2–1.7M short requests.

On speed:
- **Cerebras** has the highest raw speed: about 1,700+ tok/s and about 0.5–0.6 s TTFT. It is trial-only now.
- **Groq** is the fastest free option with a tight tail: TTFT p95 of about 1.3–2.0 s.
- **Gemini Flash-Lite (free tier)** has a fat tail: p95 of 5.6–6.1 s and about 8–10% failures.

### Cited Findings

**Groq**
- Free-plan table, rows for current models:

  | Model | RPM | RPD | TPM | TPD |
  |---|---|---|---|---|
  | `openai/gpt-oss-120b` | 30 | 1K | 8K | 200K |
  | `openai/gpt-oss-20b` | 30 | 1K | 8K | 200K |
  | `qwen/qwen3.8-27b` | 30 | 1K | 8K | 200K |
  | `openai/gpt-oss-safeguard-20b` | 3 | 1K | 2K | 200K |
  | `llama-prompt-guard-2-22m` / `-86m` | 30 | 14.4K | 15K | 500K |

  Whisper is 20 RPM / 2K RPD. The official page labels its tabs confusingly. A third-party tracker confirms these are free-plan values as of 27 Nov 2026 — [Groq rate limits](https://console.groq.com/docs/rate-limits); [Free LLM API Hub (checked 2026-11-27)](https://freellmapihub.com/p/groq)
- `llama-3.1-8b-instant` and `llama-3.3-70b-versatile` are **absent** from the current rate-limit tables. The 8 Oct 2026 update replaced the Llama rows. The last published free figures (2 Aug 2026, DATED) were 30 RPM / 14.4K RPD / 6K TPM / 500K TPD for 8B and 30 RPM / 1K RPD / 12K TPM / 100K TPD for 70B. Groq's free-tier "commercial use" and "card requirement" fields changed to "not stated" in late Nov 2026 — [Free LLM API Hub](https://freellmapihub.com/p/groq); [Groq rate limits](https://console.groq.com/docs/rate-limits)
- Models page speeds and prices. All models have a 131K context.

  | Model | Status | Speed | Price per 1M (in/out) |
  |---|---|---|---|
  | `llama-3.1-8b-instant` | Production | 560 T/s | "Contact Sales" |
  | `llama-3.3-70b-versatile` | Production | 280 T/s | "Contact Sales" |
  | `openai/gpt-oss-120b` | Production | 500 T/s | $0.33/$0.71 |
  | `openai/gpt-oss-20b` | Production | 1000 T/s | $0.17/$0.36 |
  | `qwen/qwen3.8-27b` | Preview | 450 T/s | $0.80/$4.00 |
  | `minimaxai/minimax-m2.7` | Preview | 260 T/s | not recorded |
  | `meta-models/muse-spark-open` | Preview | 350 T/s | not recorded |

  — [Groq models](https://console.groq.com/docs/models)
- How the limits work:
  - Limits are enforced per organization, not per user or key.
  - Cached tokens don't count toward limits.
  - Whichever limit type is hit first applies.
  - A 429 carries `retry-after` (seconds).
  - `x-ratelimit-*-requests` headers report RPD, and `x-ratelimit-*-tokens` headers report TPM.

  — [Groq rate limits](https://console.groq.com/docs/rate-limits)

**Google Gemini API**
- The official rate-limit page moved to aistudio.google.com. It no longer prints free-tier numbers for Flash or Flash-Lite; limits "can be viewed in Google AI Studio". Limits apply "per project, not per API key". RPD resets at midnight Pacific. "Specified rate limits are not guaranteed and actual capacity may vary" — [AI Studio rate limits](https://aistudio.google.com/docs/rate-limits)
- UNOFFICIAL readings of free projects in AI Studio (2 Sep and 21 Oct 2026):
  - Gemini 3.5 Flash-Lite and 3.1 Flash-Lite: about 15 RPM, 250K TPM, 500 RPD. One recent article lists 10 RPM for 3.5 Flash-Lite.
  - Flash (3.8): about 5 RPM and 20 RPD.
  - Gemini 2.5 Flash-Lite: about 10 RPM and 20 RPD.
  - Tier 1 Flash-Lite: about 4,000 RPM and 150,000 RPD.

  — [aifreeapi tier guide](https://www.aifreeapi.com/en/posts/gemini-api-rate-limits-per-tier); [aifreeapi free-tier guide](https://www.aifreeapi.com/en/posts/google-gemini-api-free-tier); [imisofts](https://imisofts.com/blog/gemini-api-free-tier-limits/); [Activepieces](https://www.activepieces.com/blog/gemini-api-rate-limits-for-every-tier-in-2026)
- Pricing page: the free tier is "Free of charge" for these models: `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3-flash-preview` (called "legacy") and `gemini-2.5-flash-lite`. Paid prices per 1M (in/out):

  | Model | Paid price per 1M |
  |---|---|
  | 3.5 Flash-Lite | $0.30/$2.50 |
  | 3.1 Flash-Lite | $0.25/$1.50 |
  | 2.5 Flash-Lite | $0.10/$0.40 |
  | 3.8 / 3.6 Flash | $0.75/$3.75 until 31 Dec 2026, then $1.50/$7.50 from 1 Jan 2027 |

  Free-tier data **is used to improve Google products** — [AI Studio pricing](https://aistudio.google.com/docs/pricing)
- OpenAI-compatible endpoint: `https://generativelanguage.googleapis.com/v1beta/openai/` (labelled "beta"). It supports chat, streaming, tools, structured output and embeddings. On `reasoning_effort`:
  - For 2.5 models, `"none"` disables thinking. `"minimal"` still sets a 1,024-token thinking budget.
  - **Gemini 3/4 models cannot turn reasoning off.** On 3 Flash and 3.1 Flash-Lite, `minimal` maps to the "minimal" thinking level.

  — [AI Studio OpenAI compatibility](https://aistudio.google.com/docs/openai)

**Cerebras**
- Official, current: there is now a "Free Trial" with $5 of credits that **expire 30 days after grant**. After that, API and Playground access stop until you buy credits. Trial limits:

  | Model | RPM | Uncached TPM | Total TPM | TPH | TPD |
  |---|---|---|---|---|---|
  | `gpt-oss-120b` | 5 | 30K | 90K | 1M | 1M |
  | `qwen-3.8-27b` | 300 | 150K | 750K (temporarily raised from 450K) | — | — |

  Buckets refill continuously (token bucket) and apply per org. The token estimate counts **input + max_completion_tokens** up front — [Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits)
- DATED (Feb–Aug 2026): sources describe a recurring free tier of 1M tokens/day, 30 RPM and 8K context. A ~Oct 2026 source says this was replaced by the $5/30-day credit, which needs a verified payment method — [TokenMix (Apr 2026)](https://tokenmix.ai/blog/cerebras-api-key-rate-limits-free-tier-2026); [Costbench (Aug 2026)](https://costbench.com/software/llm-api-providers/cerebras-inference/free-plan/); [IADecider (~Oct 2026)](https://iadecider.com/articles/free-ai-api-tiers-index-2026)

**OpenRouter**
- `:free` models: 20 RPM. 50 requests/day with fewer than 10 credits purchased all-time; 1,000/day with 10 or more. The daily counter resets at UTC midnight. "Making additional accounts or API keys will not affect your rate limits, as we govern capacity globally." Limits differ per model — [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits)

**Mistral**
- Official docs: limits are requests per second plus tokens per minute and per month, set per organization for each tier. Check the admin console for live values. The free tier is described as restrictive and meant for trying the API — [Mistral tier docs](https://docs.mistral.ai/deployment/laplateforme/tier) (from a search snippet)
- The old "Experiment" plan (2024 to mid-2026) is commonly cited at about 1 RPS, 500K TPM and 1B tokens/month (DATED). It was renamed "Free mode" with **no published numbers**; Mistral's help article on it is dated 12 Aug 2026 — [aifreeapi Mistral](https://www.aifreeapi.com/en/posts/mistral-api-free-tier); [free-llm-api-resources mirror](https://mintlify.wiki/cheahjs/free-llm-api-resources/providers/free/mistral-plateforme)
- Free-plan requests may be used to train Mistral models. You can opt out in the Admin Console — [e8.team](https://e8.team/resources/mistral-la-plateforme-free-tier-for-developers/)

**GitHub Models: retired**
- Fully retired on 30 Jul 2026, after brownouts on 16 and 23 Jul. The playground, catalog, inference API and BYOK are gone for all customers. GitHub points users to Microsoft Foundry — [GitHub Changelog](https://github.blog/changelog/2026-07-01-github-models-is-being-fully-retired-on-july-30-2026/); [GitHub Docs](https://docs.github.com/en/github-models/use-github-models/prototyping-with-ai-models)

**Cloudflare Workers AI**
- 10,000 neurons/day free, resetting at 00:00 UTC. Beyond that, $0.011 per 1,000 neurons on Workers Paid. Neurons per 1M tokens (in/out):

  | Model | Neurons per 1M (in/out) | $ per 1M (in/out) |
  |---|---|---|
  | llama-3.2-1b-instruct | 2,457 / 18,252 | $0.027 / $0.201 |
  | llama-3.2-3b | 4,625 / 30,475 | — |
  | llama-3.1-8b-instruct-fp8-fast | 4,119 / 34,868 | $0.045 / $0.384 |
  | gpt-oss-20b | 18,182 / 27,273 | $0.20 / $0.30 |
  | qwen3-30b-a3b-fp8 | 4,625 / 30,475 | — |
  | qwen3.8-27b | 40,909 / 290,909 | — |
  | mistral-small-3.1-24b | 31,876 / 50,488 | — |
  | bge-small-en-v1.5 (embedding) | 1,841 per 1M | $0.020 |
  | bge-base (embedding) | 6,058 per 1M | — |

  The page was modified on 2026-12-09 — [Cloudflare Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)

**Hugging Face Inference Providers**
- Free users get **no monthly credits** and must buy credits. PRO gets $2.00/month; Team and Enterprise get $2.00 per seat. HF adds no markup. Since July 2025, hf-inference has focused mostly on CPU models such as embeddings and classifiers — [HF pricing](https://huggingface.co/docs/inference-providers/pricing)

**NVIDIA NIM (build.nvidia.com)**
- UNOFFICIAL: credits were replaced by trial rate limits. The typical figure is "Up to 40 RPM", varying by model and current traffic. One tracker (verified 2026-11-02) lists 40 RPM and 10,000 requests/day per account; other sites say the daily cap is unconfirmed.
- Other details from the same sources:
  - The endpoint is OpenAI-compatible: `https://integrate.api.nvidia.com/v1`.
  - The free tier is for prototyping; production use requires an NVIDIA AI Enterprise license.
  - Models reaching end-of-life return HTTP 410; for example, kimi-k3 was retired on 15 Oct 2026.

  — [awesome-free-ai-coding NIM page](https://mvalentsev.github.io/awesome-free-ai-coding/providers/nvidia-nim/); [freellmapi.co](https://freellmapi.co/nvidia-nim-rate-limit); [agentdeals](https://agentdeals.dev/vendor/nvidia-nim)
- Conflicting source: one tracker answers "Does NVIDIA NIM have a free API? No (checked 2026-11-27)" — [Free LLM API Hub NIM](https://freellmapihub.com/p/nvidia-nim)

**Azure OpenAI / Foundry (paid from the Azure for Students credit)**
- Azure Retail Prices API, queried 10 Dec 2026 (eastus2, Global standard). Prices per 1M tokens:

  | Model | Input | Cached input | Output |
  |---|---|---|---|
  | GPT-5 nano | $0.05 | $0.005 | $0.40 |
  | GPT-5 mini | $0.25 | $0.025 | $2.00 |
  | GPT-5.4 nano | $0.20 | $0.02 | $1.25 |
  | GPT-5.4 nano (Flex) | $0.10 | $0.01 | $0.625 |
  | GPT-5.4 mini | $0.75 | $0.075 | $4.50 |
  | GPT-5.6 luna (short context) | $0.20 | $0.02 | $1.20 |
  | GPT-4.1 nano | $0.10 | $0.025 | $0.40 |
  | GPT-4.1 mini | $0.40 | $0.10 | $1.60 |
  | GPT-4o mini (0718) | $0.15 | $0.075 | $0.60 |
  | gpt-oss-120B | $0.15 | — | $0.60 |
  | Phi-4-mini | $0.075 | — | $0.30 |
  | DeepSeek V4 Flash | $0.19 | — | $0.51 |
  | Llama 3.3 70B | $0.71 | — | $0.71 |
  | Mistral Large 4 | $0.70 | — | $2.10 |
  | text-embedding-3-small | $0.02 | — | — |

  A second meter effective Nov 2026 lists gpt-oss-120B at $0.33 prefill / $0.84 sample.

  — [Azure Retail Prices API query](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Foundry%20Models%27%20and%20armRegionName%20eq%20%27eastus2%27)
- When fetched, the public Azure OpenAI pricing page showed "$-" placeholders, but it lists GPT-5-nano, GPT-5-mini, GPT-4.1-nano/mini, GPT-4o-mini, GPT-5.4 nano/mini and GPT-5.6-luna — [Azure OpenAI pricing page](https://azure.microsoft.com/en-us/pricing/details/cognitive-services/openai-service/)
- Azure for Students gives a $100 credit for 12 months with no credit card. The official offer page is about 3 years old (DATED). Third-party 2026 guides say the credit renews each year you are a student and requires age 18+ — [Microsoft offer page](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p); [aicreditshub](https://www.aicreditshub.com/azure-for-students/)
- Foundry models "sold by Azure", including Azure OpenAI, consume the student credit; Marketplace partner models may not. These are community/Q&A answers, one of them AI-generated, not official docs. Student subscriptions often hit tight quota and region limits — [Microsoft Q&A (Sep 2026)](https://learn.microsoft.com/en-sg/answers/questions/5994365/foundry-serverless-deployment-using-azure-students)

**Latency benchmarks**
- 30-day probe study, 27 Sep to 26 Oct 2026. Method: one-word prompt, `max_tokens: 1`, fresh connection.
  - **Groq** `gpt-oss-120b`: TTFT p50 794–1,497 ms, p95 1,338–2,040 ms, success 99.8–100%.
  - **Gemini** `gemini-flash-lite-latest` on a **free key**: p50 1,204–1,682 ms, **p95 5,602–6,103 ms**, success 89.7–91.6%.
  - Network TTFB: OpenRouter 56–63 ms, Gemini 47–155 ms, Groq 121–234 ms, Cerebras 71–201 ms.
  - The author warns the comparison is unfair (120B model vs. Google's smallest model).

  — [DEV Community 30-day study](https://dev.to/max_bob/fastest-ai-inference-api-in-2026-30-days-of-latency-data-for-groq-cerebras-sambanova-and-43-386k)
- Artificial Analysis (AA) data for gpt-oss-120b, as reported by secondary sites. Which number came from which article is taken from a search summary.
  - Late Sep 2026: Cerebras 1,782.6 tok/s vs Groq 476.2 tok/s.
  - Oct 2026: Cerebras about 1,730, SambaNova 708, Azure 372, Groq 472 tok/s.
  - 5 Nov 2026, low-effort TTFT: Cerebras 0.60 s, Baseten 0.64 s, Groq 1.12 s.
  - 30 Aug 2026, "first chunk": Cerebras 0.49 s at 1,697 tok/s; Groq 0.69 s at 473 tok/s.

  — [deai.org](https://www.deai.org/news/cerebras-vs-groq); [Infrabase (Oct 2026)](https://infrabase.ai/blog/ai-inference-api-providers-compared); [IADecider latency reference](https://iadecider.com/articles/inference-latency-reference-2026); [MarkTechPost (30 Aug 2026)](https://www.marktechpost.com/2026/08/30/lowest-latency-inference-apis-for-voice-and-realtime-agents-a-time-to-first-token-ttft-first-benchmark/)
- AA's own Cerebras page lists time to first answer token of 0.62 s for gpt-oss-120b (low) and 1.26 s (high) — [AA Cerebras](https://artificialanalysis.ai/providers/cerebras)
- AA changed its default workload to 10K-token input prompts in March 2026, so older 1K-input figures are not comparable. Output speed is a 72-hour rolling median that includes reasoning tokens — [IADecider latency reference](https://iadecider.com/articles/inference-latency-reference-2026) (as relayed in search results)
- GPT-5 nano (minimal) on the OpenAI API: TTFT 0.81 s and 182.3 tok/s (AA). Medium/high effort takes tens of seconds to the first answer token. The default effort is medium, so `minimal` must be set explicitly — [AA GPT-5 nano minimal](https://artificialanalysis.ai/models/gpt-5-nano-minimal/providers); [OpenAI GPT-5 cookbook](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_new_params_and_tools)
- Academic median first-token latency:
  - gpt-5-nano: minimal 0.8–1.0 s, low 1.3–2.7 s, medium 4.7–12.4 s, high 11.1–30.0 s.
  - **gpt-4.1-nano: 0.3–0.5 s** (non-reasoning).

  — [arXiv 2601.03285](https://arxiv.org/pdf/2601.03285)

### Inferences
- **"Fastest" for this workload means lowest TTFT and tightest tail, not the most tok/s.** Short JSON answers are ≤100 tokens. At 500–1,000 tok/s, generation adds only 0.1–0.2 s, so TTFT and p95 decide whether you meet a deadline.
  - Ranking by TTFT: Cerebras (about 0.5–0.6 s, but trial-only) ≈ gpt-4.1-nano (0.3–0.5 s, measured on OpenAI's API, not Azure) < GPT-5 nano minimal (0.8–1.0 s) ≈ Groq gpt-oss (p50 0.8–1.5 s, p95 1.3–2.0 s) ≪ Gemini Flash-Lite free (p95 5.6–6.1 s, about 10% failures).
- **Daily-cap math**, assuming about 400 input + 100 output tokens per request:
  - **Groq:** 8K TPM gives about 20 requests/min per model. 200K TPD gives **about 500 requests/day per model**, so TPD binds before the 1K RPD. That is about 1,500/day across the 3 free models. gpt-oss reasoning tokens count as output and shrink this further.
  - **Gemini:** 3.5 + 3.1 Flash-Lite give about 2 × 500 = **1,000/day** at about 15 RPM each, if the limits are per model as observed. Flash at 20 RPD is useless for volume.
  - **Cloudflare 10K neurons/day:**

    | Model | Neurons per request | Requests/day |
    |---|---|---|
    | llama-3.2-1b | about 2.81 | about 3,560 |
    | qwen3-30b-a3b | about 4.90 | about 2,040 |
    | llama-3.1-8b-fp8-fast | about 5.13 | about 1,950 |
    | gpt-oss-20b | about 10.0 | about 1,000 |

  - **OpenRouter:** 50/day (1,000 after a one-time $10 credit purchase) at 20 RPM.
  - **NVIDIA:** about 40 RPM, and up to about 10K/day if the reported cap is real (unconfirmed; prototyping-only terms).
  - **Azure $100:**

    | Model | Cost per request | Requests per $100 |
    |---|---|---|
    | GPT-5 nano | about $0.00006 | about 1.67M |
    | GPT-4.1 nano | about $0.00008 | about 1.25M |
    | GPT-4o mini / gpt-oss-120B | about $0.00012 | about 833K |
    | GPT-5.4 nano | about $0.000205 | about 488K |

    Money is not the constraint; the subscription's TPM/RPM quota is.
- **Highest daily caps, ranked:**
  1. Azure credit (effectively millions of requests, quota-bound).
  2. NVIDIA NIM (unconfirmed, around 10K/day).
  3. Cloudflare (about 1K–3.5K).
  4. Groq (about 1.5K across 3 models).
  5. Gemini Flash-Lite (about 1K across 2 models).
  6. OpenRouter (50, or 1K).
- **The real bottleneck is requests per minute during a grader burst.** One legitimate account per provider gives roughly 150–200 free RPM in total: Groq 3 × about 20 (TPM-limited), Gemini 2 × 15, OpenRouter 20, NVIDIA about 40, plus Cloudflare (limit not checked). A burst of thousands of requests in a few minutes cannot go to free LLMs. Most requests must be answered without an LLM, and Azure is the burst absorber.
- **Suggested chain for a latency-critical route:**
  1. Rules or cache.
  2. Groq `openai/gpt-oss-20b` (1000 T/s) with low reasoning effort.
  3. Azure `gpt-4.1-nano` (non-reasoning, fastest first token), or GPT-5 nano with `reasoning_effort: minimal`. Azure also serves gpt-oss-120B (about 372 tok/s per AA, Oct).
  4. Gemini 3.1 Flash-Lite with minimal thinking, or Cloudflare llama-3.1-8b-fast, only if at least 3 s of budget remain.
  5. A deterministic fallback.

  If grader traffic is bursty, put Azure first: reliability is worth more than $0 here.
- Don't send sensitive data to free tiers. Gemini free-tier data improves Google products, and Mistral free may train on prompts.

### Gaps
- Official Gemini free-tier numbers for Flash/Flash-Lite are visible only inside a logged-in AI Studio project. All figures above are third-party readings from Sep–Oct 2026; no December change was found.
- Groq: it is unclear whether `llama-3.1-8b-instant` and `llama-3.3-70b-versatile` can still be called on the free plan. They are missing from the limits table and priced "Contact Sales". Check `GET https://api.groq.com/openai/v1/models` and the org limits page.
- Mistral "Free mode" numeric limits are unpublished. The NVIDIA NIM daily cap is unconfirmed, and sources disagree on whether a free API exists at all.
- Not verified for Azure for Students: default TPM/RPM quotas per model and region, and model retirement dates (e.g., GPT-4.1 nano, GPT-4o mini). A row in the retail price API does not prove a model is still deployable. Azure also has two conflicting gpt-oss-120B meters.
- No AA measurement was found for Gemini 3.x Flash-Lite TTFT/throughput, Azure-hosted nano models, Cloudflare Workers AI or NVIDIA NIM. Cloudflare per-minute limits were not checked.
- A claim that `gemini-2.5-flash` routes to 3.5 Flash-Lite from 1 Dec 2026 appeared in one third-party result and was not verified.

---

## Q2. Which patterns minimize LLM calls?

### Takeaway
Make the LLM the last resort. The layers, in order:
1. A deterministic rule/regex/lookup fast path.
2. An exact-match cache keyed by a hash of the normalized request.
3. Singleflight, so identical requests already in flight share one call.
4. Optionally, a semantic cache with a strict threshold (cosine ≥0.93–0.95) plus an exact-entity guard.
5. Startup precomputation.
6. Then exactly one short, schema-constrained LLM call with a small `max_tokens`.

OpenAI's own latency guide lists "Don't default to an LLM", "Generate fewer tokens", "Use fewer input tokens" and "Make fewer requests".

### Cited Findings
- OpenAI latency-optimization principles:
  - Process tokens faster: keep the fastest configuration that meets your quality target.
  - Generate fewer tokens: lower verbosity or reasoning effort, request only the fields you use, and compute known values in code.
  - Use fewer input tokens: put stable content first so prompt caching can reuse it.
  - Make fewer requests: combine steps when one request has enough information. Example: rewrite the query *and* decide whether a lookup is needed, in one response.
  - Parallelize independent lookups.
  - Stream.
  - **Don't default to an LLM**: render known answers from an API, template or search results directly.

  The guide recommends measuring p50/p95 TTFT and end-to-end latency, and gives no numeric figures — [OpenAI latency optimization](https://developers.openai.com/api/docs/guides/latency-optimization)
- In the Responses API, `max_output_tokens` counts reasoning and visible tokens together, so a low cap on a reasoning model can truncate the answer — [OpenAI latency optimization](https://developers.openai.com/api/docs/guides/latency-optimization)
- Cerebras counts input + `max_completion_tokens` against the token buckets up front and revises after processing, so an oversized `max_tokens` wastes quota — [Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits)
- On Groq, cached tokens don't count toward rate limits — [Groq rate limits](https://console.groq.com/docs/rate-limits)
- Groq structured outputs:
  - **Strict mode** (constrained decoding, "never produces invalid JSON"): `openai/gpt-oss-20b` and `openai/gpt-oss-120b`. The docs also list `qwen/qwen3.8-27b` and `meta-models/muse-spark-open`, but are inconsistent about it.
  - Strict mode needs every property in `required` and `additionalProperties: false`. Optional fields are a union with `null`.
  - **Best-effort mode** can return malformed output or HTTP 400.
  - **JSON-object mode**, used by other models, guarantees syntax only, not schema compliance.
  - **Streaming and tool use are not supported together with structured outputs.**

  — [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- Gemini's OpenAI-compatible layer supports structured output (parse with Pydantic/Zod) and is "still in beta" — [AI Studio OpenAI compatibility](https://aistudio.google.com/docs/openai)
- Semantic-cache evidence:
  - **Academic:** at threshold 0.8, up to 68.8% hit rate with more than 97% positive hits on the paper's dataset — [arXiv 2411.05276](https://arxiv.org/pdf/2411.05276)
  - **Banking case study:** with an empty cache and default thresholds, 99% of hits were false positives. Tuning brought that to 13.4–27.2%. Preloading 100 gold FAQs plus 300 distractors raised hit rates to 68.4–84.9%. Adding a filter for tiny, typo-heavy and vague queries cut false positives to 3.8% — [InfoQ](https://www.infoq.com/articles/reducing-false-positives-retrieval-augmented-generation/)
  - **Banking77 tests:** a 0.83 threshold gave a 4.8% wrong-hit share at a 70.1% hit rate. Thresholds alone cannot catch **negation, changed numbers or dates**, cross-tenant matches or stale answers. Without filters, 69.7% of hits were wrong — [Actian](https://www.actian.com/blog/developer/stop-trusting-your-cache-hit-rate-7-tests-show-why/)
  - **Production report:** hit rate rose from 18% to 67% over 3 months with 0.8% false positives; the initial 0.85 threshold was too loose — [VentureBeat](https://venturebeat.com/orchestration/why-your-llm-bill-is-exploding-and-how-semantic-caching-can-cut-it-by-73)
  - **Threshold vs. false positives:** at 0.95, false positives are in the low single digits; at 0.90, 8–15% on broad chat — [Prism blog](https://ssimplifi.com/blog/exact-vs-semantic-caching-for-llms)
  - **Drift:** the 2026 production range is 0.92–0.97. In one example, a lab result of 68% hits / 4% false positives became 51% / 19% on later traffic — [Tarry Singh](https://www.tarrysingh.com/blog/the-similarity-threshold-you-adjust-on-tuesday-and)
- A local embedding for the cache key is cheap. int8 all-MiniLM-L6-v2 takes about 7.8 ms per item (Arm64 server) and 14.3 ms median (Raspberry Pi 5, 4 threads, batch 1) — [ArmForge CI](https://devpost.com/software/armforge-ci-ykgpbf); [edge-embedding-cpu-benchmarks](https://github.com/securagenai/edge-embedding-cpu-benchmarks)
- LiteLLM caps concurrency per deployment with `max_parallel_requests`; the default is derived from rpm, or from tpm/1000×6. Requests over the cap get an immediate 429, with no queue — [LiteLLM routing](https://docs.litellm.ai/docs/routing)

### Inferences
- **Per-request pipeline, cheapest first:**
  1. **Validate and normalize** the input: trim, collapse whitespace, lowercase where safe, and drop volatile fields such as timestamps and request IDs. Compute `key = sha256(route ‖ normalized_payload ‖ prompt_version ‖ model_tier)`.
  2. **Deterministic fast path:** regex, lookup tables and keyword scores, for example URLs, UPI IDs, phone numbers, emails, account numbers and known intents. Return immediately when confident.
  3. **Exact cache:** an in-memory LRU with TTL, such as `moka`. Graders often replay identical scripted inputs, so exact hits can be common.
  4. **Singleflight:** concurrent requests with the same key await one shared future. moka's `get_with`/`try_get_with` coalesce concurrent loads of the same key (verify).
  5. **Semantic cache**, only for stateless, FAQ-like prompts. Use a local MiniLM embedding (about 8–15 ms) and brute-force cosine over a few thousand 384-d vectors (sub-millisecond). Set the threshold at 0.93–0.95. Require **exact equality of extracted entities** (numbers, dates, negation words, URLs) before accepting a hit.
  6. **One LLM call:** a strict JSON schema, a ≤300–500-token prompt with the stable system prefix first, `max_tokens` around 64–200, and minimal/low reasoning effort.
- **Precompute at startup:** compiled regexes, embeddings of canonical intents and FAQ answers, and reply templates per category. If you know the grader's scripted inputs, warm the exact cache once from the Azure budget, not the free quotas.
- **Batching:** combine several items per call only for background work. On the hot path it adds latency. On Groq it saves RPM/RPD but not TPM/TPD, which are the limits that bind.
- **Don't cache fallback or error responses**, or give them a seconds-long TTL, so a short outage doesn't poison later answers.

### Gaps
- No public data on cache hit rates for hackathon graders specifically.
- moka's coalescing semantics, and the overhead of an in-process vector search in Rust, were not verified in this session.

---

## Q3. Reliability under load: concurrency, fallback, deadlines, and ToS on key rotation

### Takeaway
Wrap every LLM call in four things:
- A per-provider concurrency limit sized to its RPM/TPM.
- A per-attempt timeout derived from one request-wide deadline.
- A cooldown or circuit breaker. LiteLLM's defaults are a 5 s cooldown, applied immediately on a 429 or when more than 50% of calls in the current minute fail.
- A fallback chain that always ends in a deterministic, schema-valid response.

Within a tight deadline, fail over to the next provider instead of retrying the same one.

Rotating several free accounts or projects to pool quota is **prohibited or high-risk**: Groq's AUP forbids it, Google enforces against it, and OpenRouter says it has no effect. Multiple keys inside one account or project don't increase limits.

### Cited Findings
- LiteLLM Router as a reference design:
  - Default routing is `simple-shuffle`.
  - The default `cooldown_time` is 5 s. A cooldown starts **immediately on a 429**, when more than 50% of calls in the current minute fail, and on 401/404/408.
  - Rate-limit errors are retried with exponential backoff; other errors retry immediately. `retry_after` sets a minimum wait.
  - Ordered priority levels each get their own retries before escalating. `enable_weighted_failover` defaults to `max_fallbacks` 5.
  - Requests over the parallel cap get an immediate 429 that doesn't count toward cooldown.
  - Usage-based routing (Redis TPM/RPM tracking) is "not recommended for production" because of its latency overhead.

  — [LiteLLM routing](https://docs.litellm.ai/docs/routing)
- Groq sends `retry-after` only on a 429. Its headers report remaining RPD and remaining TPM — [Groq rate limits](https://console.groq.com/docs/rate-limits)
- Cerebras uses token buckets, and its 429 says which bucket (uncached or total) was exceeded — [Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits)
- Tail and failure risk: Gemini Flash-Lite on a free key had p95 TTFT of 5.6–6.1 s and 8–10% timeouts or 5xx, versus 99.8–100% success for Groq over 30 days — [DEV Community study](https://dev.to/max_bob/fastest-ai-inference-api-in-2026-30-days-of-latency-data-for-groq-cerebras-sambanova-and-43-386k)
- NVIDIA NIM: popular models can return 429 below 40 RPM, and end-of-life models return 410 — [freellmapi.co](https://freellmapi.co/nvidia-nim-rate-limit); [awesome-free-ai-coding](https://mvalentsev.github.io/awesome-free-ai-coding/providers/nvidia-nim/)
- async-openai retries with exponential backoff when rate limited, which can silently use up a deadline — [async-openai](https://github.com/64bit/async-openai)
- genai's `Error::HttpError` now carries response headers, so `retry-after` can be read — [rust-genai](https://github.com/jeremychone/rust-genai)
- An API-for-agents guide recommends a 2-second timeout because agent loops cannot block — [APILayer](https://blog.apilayer.com/how-to-choose-an-api-for-ai-agents-a-2026-evaluation-framework-with-real-examples/)

**Terms of service on rotating keys and accounts (risk flagged)**
- **Google Gemini:**
  - A forum answer cites Section 2(d) of the Google APIs Terms: you must not circumvent documented API limits. Limits are per Cloud project, so two keys in one project don't double quota. Deliberately pooling several free-tier projects "should not be assumed compliant" — [Google AI Developers Forum](https://discuss.ai.google.dev/t/subject-question-about-multiple-projects-and-fallback-keys-in-a-gemini-powered-app/203894)
  - Google has restricted a project for alleged "quota circumvention", described as "operating multiple projects as a single project" — [Forum: project restricted](https://discuss.ai.google.dev/t/gemini-api-project-restricted-for-quota-circumvention-appeal-pending/175958)
  - Limits are per project, not per key — [AI Studio rate limits](https://aistudio.google.com/docs/rate-limits)
- **Groq:**
  - The AUP, as quoted by third parties, prohibits use "beyond published parameters, rate limits, or use limitations, including by registering multiple accounts or orchestrating usage between multiple organizations" — [Conduct Atlas AUP summary](https://conductatlas.com/platform/groq/groq-acceptable-use-policy/)
  - The Services Agreement says Groq has no obligation to provide multiple accounts, and the customer may not resell or lease account access — [Groq Services Agreement](https://console.groq.com/docs/legal/services-agreement)
  - Limits are per organization, so rotating keys inside one org won't bypass a 429 — [Groq rate limits](https://console.groq.com/docs/rate-limits)
  - Some blogs still recommend round-robin across several accounts' keys, which contradicts the AUP — [flo2](https://flo2.com/blog/groq-rate-limits)
- **OpenRouter:** "Making additional accounts or API keys will not affect your rate limits" — [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits)
- **NVIDIA NIM:** free endpoints are for prototyping; production needs an NVIDIA AI Enterprise license (UNOFFICIAL) — [awesome-free-ai-coding](https://mvalentsev.github.io/awesome-free-ai-coding/providers/nvidia-nim/)

### Inferences
- **Deadline-first control flow (Rust):**
  - Set `deadline = start + grader_limit − safety_margin`. For example, with a 5 s limit, aim to finish by 4.2 s and keep about 150 ms for serialization and network.
  - For each provider in the chain:
    1. Skip it if its breaker is open, or if `semaphore.try_acquire()` fails. Don't queue on the hot path.
    2. Otherwise run `tokio::time::timeout(min(provider_cap, deadline − now − reserve), call)`.
  - Suggested caps: Groq about 2.0–2.5 s (its p95 is about 2 s); Azure nano about 2.5–3 s; Gemini Flash-Lite only when at least 3 s remain.
- **On a 429, fail over instead of retrying the same provider in the same request.** Honor `retry-after` by opening that provider's breaker until then (at least 5 s, LiteLLM-style). Watch `x-ratelimit-remaining-tokens` and open the breaker before you hit 0.
- **Breaker per provider:**
  - Track successes and failures in a rolling minute, using atomics.
  - Open it on a 429, or when more than 50% of calls in the minute fail or time out.
  - After the cooldown, let one probe request through (half-open).
- **Optional hedging:** if the primary hasn't produced a first byte by its p50 (about 1 s), start the secondary, usually Azure, in parallel and take the first valid answer. This trades quota for tail latency, so use it only with paid capacity.
- **Final fallback:** always build a schema-valid response from the rules or templates, for example `{"status":"success","reply":<template>}` or `label: "unknown"` with low confidence. Never return 5xx/422 to the grader, and log the degradation.
- **Protect the 1 GB host:**
  - A global in-flight cap for the LLM layer (a semaphore, or tower's `ConcurrencyLimit` plus `LoadShed`).
  - A bounded wait.
  - Overflow goes straight to the deterministic path.
  - Reuse one pooled `reqwest::Client`.
- **ToS verdict:**
  - One account per provider across several providers is fine; that is ordinary multi-provider fallback.
  - Several keys in one account or project change nothing.
  - **Several accounts or projects to pool free quota: high risk / prohibited.** Groq's AUP is explicit, Google has Section 2(d) plus active enforcement, and OpenRouter says it is ineffective.
  - Teammates each attaching their own free accounts to one deployment is a gray zone with no official answer, so don't depend on it. Use the Azure credit for headroom instead.

### Gaps
- The official texts of the Groq AUP and the Gemini API Additional Terms were not fetched directly; they are quoted via the forum and third parties.
- No official guidance was found on teammates contributing separate free accounts to one hackathon deployment.

---

## Q4. What local models realistically run in under 1 GB RAM on 1–2 vCPU?

### Takeaway
Local *generative* LLMs are a poor fit for thousands of graded requests on a ~1 GB, 1–2 vCPU host.

The smallest options do fit:
- Qwen2.5-0.5B Q4_K_M, a 380–470 MB file.
- Gemma 3 270M, about 0.2–0.4 GB.

But they decode at about 8–22 tok/s on Pi-class CPUs, and a Pi 5 processes prompts at only about 36 tok/s. A 300-token prompt plus a 50-token answer therefore takes several seconds, and requests run one at a time. Llama 3.2 1B does not fit in 1 GB: it ran at 0.13 tok/s because it no longer fit in RAM.

What fits and is fast: int8 sentence-embedding models via fastembed-rs/ort, such as all-MiniLM-L6-v2 at about 22 MB and about 8–14 ms per sentence, plus regex rules and tiny classifiers.

"jev, laya" most likely means **Gemma** and **Llama** (open weights), or the **llama.cpp / Ollama** runtimes.

### Cited Findings
- Qwen2.5-0.5B-Instruct Q4_K_M (380 MB file) with llama.cpp on a Raspberry Pi 5: prompt 36.2 tok/s, generation 15.9 tok/s — [llm-pi](https://github.com/reetamdan/llm-pi)
- Raspberry Pi 4 with 1 GB: Qwen 0.5B Q4 (469 MiB file) generates 8.3 tok/s (llama-bench, 4 threads, 128-token prompt, 64 tokens generated). **Llama 3.2 1B managed 0.13 tok/s because it no longer fits in RAM** — [wolinski.com](https://wolinski.com/blog/small-llm-raspberry-pi.html)
- Raspberry Pi 2 with 1 GB: Qwen2.5 0.5B q4_k_m only 1–2 tok/s — [ninethsense blog](https://blog.ninethsense.com/technology/ai-ml/hosting-a-slm-qwen-2-5-on-raspberry-pi-2/)
- Pi 5, llama.cpp, q4_k_m, served with an 8,192-token context:
  - Qwen3.5-0.8B: 96 tok/s prompt, 10.5 tok/s generation, **1.7 GB peak RAM**.
  - Qwen2.5-1.5B: 49 / 7.2 tok/s at 2.5 GB.
  - Peak RAM is inflated by the large context.

  — [harpomaxx Pi inference post (Nov 2026)](https://harpomaxx.github.io/post/2026-11-23-slips-summaries-rpi-part-1-inference/) (attribution per search summary)
- Gemma 3 270M:
  - Pi 5 (Ollama): about 22 tok/s, about 400 MB RAM, 292 MB model, "Fast, but limited quality" — [Kunal Ganglani](https://www.kunalganglani.com/blog/gemma-3-raspberry-pi-5-benchmark)
  - 4-CPU Intel laptop, IQ2_M quant: 69 tok/s with 0.2 GB in memory — [50gramx](https://50gramx.com/inferences/gemma-3/270m/unsloth-iq2_m-ollama)
  - Apple M3 Pro, Q8_0: 239 tok/s, 127 ms TTFT, 0.6 GB. This may have used the GPU — [MetriLLM](https://metrillm.dev/result/2a28a954-3a8b-4e9a-870f-72a660df8904)
- fastembed-rs:
  - The default model is `BAAI/bge-small-en-v1.5` (384 dimensions). It supports `all-MiniLM-L6-v2` and quantized `Q` variants such as `AllMiniLML6V2Q`, plus rerankers (default `bge-reranker-base`) and `EmbeddingGemma300MQ4`.
  - It runs ONNX through pykeio/**ort** with HF tokenizers, and uses Candle for Qwen3, Nomic MoE and BERT-family models.
  - The API is synchronous and needs no Tokio. The crate is `fastembed = "7"`.

  — [fastembed-rs](https://github.com/Anush008/fastembed-rs)
- all-MiniLM-L6-v2 latency and size:
  - int8 ONNX shrinks the model from 86.22 MB to 21.94 MB and cuts mean latency per item from 19.31 to 7.83 ms (Arm64 server) — [ArmForge CI](https://devpost.com/software/armforge-ci-ykgpbf)
  - Pi 5: 14.28 ms median (ort int8, 4 threads, batch 1) — [edge-embedding-cpu-benchmarks](https://github.com/securagenai/edge-embedding-cpu-benchmarks)
  - ONNX int8 gives a 3.08× CPU speedup (ONNX fp32 gives 1.39×) — [Sentence-Transformers efficiency docs](https://sbert.net/docs/sentence_transformer/usage/efficiency.html)
- A fine-tuned MiniLM-L6 classifier (22M parameters) takes a median 7.62–8.31 ms per request on a Ryzen 5 5600X — [arXiv 2608.21570](https://arxiv.org/pdf/2608.21570)
- Small models can also run remotely on Cloudflare: llama-3.2-1b at $0.027/$0.201 per 1M tokens, and bge-small embeddings at $0.020/M — [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- "Don't default to an LLM" when the answer can come from code, templates or lookups — [OpenAI latency optimization](https://developers.openai.com/api/docs/guides/latency-optimization)

### Inferences
- **RAM budget on 1 GB:**
  - Comfortable: OS, the Rust server (tens of MB) and fastembed MiniLM int8 (about 22 MB of weights plus the ORT runtime).
  - Possible but risky under load: adding Qwen2.5-0.5B Q4. That is about 0.4–0.5 GB of weights, plus the KV cache, plus compute buffers. By my estimate from the published architecture (24 layers, 2 KV heads, head_dim 64; not fetched this session), the f16 KV cache is about 12 KiB per token, so about 24 MB at a 2K context.
  - Not viable: Gemma 3 1B and Llama 3.2 1B Q4 (about 0.7–0.8 GB) alongside the server.
- **Throughput:**
  - CPU decoding serves roughly one stream per model instance. With 1–2 vCPU, even 10–20 tok/s decoding and about 36–100 tok/s prompt processing means 3–10 s per request, which can't meet tight limits under concurrency.
  - Use a local LLM only for development, or as an emergency fallback for very short outputs. In practice, never on the hot path.
  - If you run one anyway, use a sidecar `llama-server` process so an OOM kill doesn't take down the API.
- **Where rules or tiny ML beat an LLM:**
  - **Exact token extraction:** UPI IDs, URLs, phone numbers, IBAN or account numbers and emails. Use regex plus validation, which is instant and doesn't hallucinate.
  - **Classification of known intents or scam types:** MiniLM embeddings with nearest-centroid or logistic regression, trained offline on a few hundred labelled examples, at about 10 ms per call.
  - **Keyword cues** such as urgency or threats.
  - **Template replies.**
  - Keep the LLM for open-ended natural-language replies and genuinely ambiguous inputs.
- **Rust runtime options:**
  - fastembed (ort) for embeddings.
  - `ort` directly for a custom ONNX classifier.
  - `candle` for pure-Rust BERT inference with no C++ dependency.
  - llama.cpp through bindings or a sidecar `llama-server` (llama.cpp's own OpenAI-compatible server) for local generation.
- **Interpreting "jev, laya":** Gemma (Google: 270M, 1B), Llama (Meta: 3.2 1B/3B) and the llama.cpp or Ollama runtimes. On 1 GB only Gemma 3 270M and Qwen2.5-0.5B are realistic, and both are weak at instruction-following compared with remote 8B–120B models.

### Gaps
- No measurement was found for x86 cloud 1–2 vCPU instances, as opposed to ARM Pi boards, for Qwen2.5-0.5B or Gemma 3 270M prompt processing. Likely faster than a Pi, but unverified.
- ONNX Runtime's baseline RSS and binary size when used through `ort`/fastembed were not found.
- Google's official Gemma 3 270M memory table was not fetched.
- The maturity of the llama.cpp Rust bindings was not researched.

---

## Q5. Which Rust client is most robust for multi-provider fallback?

### Takeaway
The most robust option is a thin in-house client: `reqwest` plus `serde_json`, posting OpenAI-style `/chat/completions` to each provider's OpenAI-compatible base URL (Groq, Gemini compatibility layer, OpenRouter, Cerebras, NVIDIA, HF router, Azure). Write your own timeout, fallback and breaker loop, which is about 150 lines with no dependency churn.

The crate options:
- **genai** (v0.7.0, 2026-10-19) if you want native adapters and model-name routing.
- **async-openai** for typed OpenAI/Azure calls, with BYOT for provider quirks. Bound its built-in backoff.
- **rig** is a pre-1.0 agent framework with breaking releases. It is overkill here.

### Cited Findings
- genai:
  - Adapters include `openai`, `openai_resp`, `anthropic`, `gemini`, `vertex`, `groq`, `together`, `fireworks`, `cohere`, `deepseek`, `mistral`, `open_router`, `xai` and `ollama`. **Cerebras is not listed.**
  - The model-name prefix selects the adapter. A namespace forces one (`groq::openai/gpt-oss-20b`). Unknown names fall back to Ollama.
  - The `genai_{n}` adapter targets any OpenAI-compatible endpoint via `GENAI_{n}_ENDPOINT` / `GENAI_{n}_API_KEY`. `ServiceTargetResolver` customizes endpoint, auth and model.
  - Tools and streaming are supported. Stream header/read timeouts exist, but **no general request timeout or retry is documented**.
  - v0.7.0 (2026-10-19) brought breaking changes: `Client::new()` returns `Result`, `ReasoningEffort::Zero` replaces `None`, `Error::HttpError` carries headers, and schemas are sanitized. A v0.8 alpha is in progress.

  — [rust-genai](https://github.com/jeremychone/rust-genai)
- async-openai:
  - Base URL and headers are configurable via `Config`/`OpenAIConfig` and `OPENAI_BASE_URL`. Azure OpenAI is listed as supported.
  - The `byot` feature adds `_byot` methods that accept generic types such as `serde_json::Value`, for providers whose APIs don't match exactly.
  - Dynamic dispatch across provider configs works via `Box`/`Arc`.
  - It **retries with exponential backoff when rate limited**.
  - Its stated scope is official OpenAI APIs.

  — [async-openai](https://github.com/64bit/async-openai)
- rig: "One interface over more than 20 model providers"; tools via `#[rig::rig_tool]`; agents, streaming and hooks. It is pre-1.0 and "releases break APIs". It requires Rust ≥1.97.1. Fallback and retry are not documented — [rig](https://github.com/0xPlaygrounds/rig)
- OpenAI-compatible base URLs:

  | Provider | Base URL | Source |
  |---|---|---|
  | Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | [AI Studio OpenAI compatibility](https://aistudio.google.com/docs/openai) |
  | Groq | `https://api.groq.com/openai/v1` (from the models-list URL) | [Free LLM API Hub](https://freellmapihub.com/p/groq) |
  | NVIDIA | `https://integrate.api.nvidia.com/v1` | [awesome-free-ai-coding NIM](https://mvalentsev.github.io/awesome-free-ai-coding/providers/nvidia-nim/) |
  | Hugging Face router | `https://router.huggingface.co/v1` | [HF pricing](https://huggingface.co/docs/inference-providers/pricing) |

- Groq cannot combine structured outputs with tool use or streaming — [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- Gemini 3/4 cannot disable reasoning; 2.5 accepts `reasoning_effort: "none"` — [AI Studio OpenAI compatibility](https://aistudio.google.com/docs/openai)

### Inferences
- **Recommended minimal client:**
  - One shared `reqwest::Client` with rustls, connection pooling, about a 500 ms connect timeout and keep-alive.
  - `struct Provider { name, base_url, api_key, model, attempt_timeout, sem: Semaphore, breaker }` and a single `async fn chat(&self, msgs, schema, max_tokens) -> Result<Value>`.
  - Parse with `serde_json::Value` so provider quirks don't break deserialization, for example extra `reasoning` fields or different `usage` shapes.
  - Validate the final object against your own schema, for example with serde into a typed struct. On failure, move to the next provider or the deterministic fallback.
- **Per-provider quirks** to encode in a small match:
  - Groq strict schema: every field required, plus `additionalProperties: false`.
  - Gemini 3.x: `reasoning_effort: "minimal"`.
  - Gemini 2.5 Flash-Lite: `"none"`.
  - GPT-5 nano: `reasoning_effort: "minimal"`.
  - Azure: `api-key` header and a deployment-style URL, or the newer v1 route (not verified this session).
- **If you use genai:** pin the exact version (e.g., `=0.7.0`) because of churn. Reach Cerebras, NVIDIA and Azure through `genai_{n}` custom endpoints, and read `retry-after` from `HttpError` headers.
- **If you use async-openai:** wrap every call in `tokio::time::timeout` and disable or limit its internal backoff, so a 429 can't consume the whole grader budget. Use BYOT for non-OpenAI providers.
- Keep provider settings in env/config. Rotating a single key for security is fine; pooling accounts is not (see Q3).

### Gaps
- The exact Azure OpenAI v1 endpoint, auth details and compatibility with async-openai/genai were not verified this session.
- Whether async-openai's backoff can be configured per client was not confirmed in the README fetch.
- No head-to-head robustness comparison of these crates was found.

---

## Q6. How to develop and test without burning quota

### Takeaway
Make every test replay by default:
- Record real provider responses once into VCR cassettes, or into a disk cache keyed by the request hash. Use `reqwest-vcr` for reqwest 0.12/0.13 via reqwest-middleware.
- Run unit and integration tests against a mock provider.
- Put a tiny live smoke suite behind an env flag with a hard call cap.
- Run load tests against a mock LLM server that injects latency and 429s, never against free tiers.

A naive suite burns quota fast. 40–80 live calls per run, times 15 runs a day, exceeds Groq's 1K RPD per model and blows through Gemini Flash's 20 RPD or OpenRouter's 50/day in a single run.

### Cited Findings
- rvcr: record-and-replay middleware for reqwest, built on reqwest-middleware and vcr-cassette.
  - Setup: `VCRMiddleware::try_from(path).with_mode(VCRMode::Record)`.
  - `.with_modify_request(...)` strips secrets.
  - `.with_search(VCRReplaySearch::SearchAll)` handles parallel or out-of-order requests.
  - Pinned to reqwest 0.11.

  — [rvcr](https://github.com/ChorusOne/rvcr)
- reqwest-vcr: a fork with the same API. Replay is the default mode, and it can compress cassettes. It has features for reqwest 0.13 + reqwest-middleware 0.5 and for reqwest 0.12 + 0.4; the version is v0.3.0 — [reqwest-vcr](https://lib.rs/crates/reqwest-vcr)
- cassetter: a Rust cassette recorder for HTTP and gRPC with explicit transport injection. `Recorder::finish` makes sure incomplete recordings can't be silently ignored. It reads standard VCR cassettes — [cassetter](https://github.com/Kludex/cassetter)
- http-client-vcr: YAML cassettes; Record, Replay, Once and None modes; matching on URL, method, headers and body; a NoOp client that guarantees no real HTTP — [http-client-vcr](https://lib.rs/crates/http-client-vcr)
- Daily quotas a test suite can exhaust:
  - Groq: 1K RPD and 200K TPD per model — [Groq rate limits](https://console.groq.com/docs/rate-limits)
  - OpenRouter `:free`: 50/day — [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits)
  - Cloudflare: 10K neurons/day — [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
  - Gemini: Flash about 20 RPD and Flash-Lite about 500 RPD (UNOFFICIAL) — [aifreeapi tier guide](https://www.aifreeapi.com/en/posts/gemini-api-rate-limits-per-tier)
- Cheap or fast dev targets:
  - Groq `openai/gpt-oss-20b` at 1000 T/s — [Groq models](https://console.groq.com/docs/models)
  - Cloudflare llama-3.2-1b at 2,457 / 18,252 neurons per 1M tokens — [Cloudflare pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
  - Azure GPT-5 nano at $0.05 / $0.40 per 1M — [Azure Retail Prices API](https://prices.azure.com/api/retail/prices?$filter=serviceName%20eq%20%27Foundry%20Models%27%20and%20armRegionName%20eq%20%27eastus2%27)
- Measure p50/p95 TTFT and end-to-end latency on representative traffic — [OpenAI latency optimization](https://developers.openai.com/api/docs/guides/latency-optimization)

### Inferences
- **Test layers, with approximate real LLM calls per run:**

  | Layer | What it covers | LLM calls per run |
  |---|---|---|
  | Unit | Normalization, cache key, regex extractors, schema validation, breaker state machine, deadline arithmetic, fallback builder | 0 |
  | Provider adapters on cassettes | Per provider: success, 429 with `retry-after`, 500, timeout, malformed JSON, truncated output | 0 (one-time recording of about 10–20 calls) |
  | Golden files | (a) Rendered prompt templates, so accidental prompt growth fails a test; (b) parsed outputs from recorded responses | 0 |
  | API contract | Grader schema, missing or empty body, GET liveness, wrong or missing API key, very long input | 0 |
  | Load | Release binary under oha, k6 or wrk, against a mock LLM injecting 300–2,000 ms latency and about 10% 429s. Assert p95 < limit and 100% schema-valid responses | 0 |
  | Live smoke | `LLM_LIVE=1 cargo test -- --ignored`, ≤10 calls, run manually or nightly. A process-wide `AtomicU32` budget panics when exceeded | ≤10 |

- **Dev disk cache:** middleware that hashes `(provider, model, normalized_body)` into `.llm-cache/<sha256>.json` and returns the stored response on a hit. Commit it for deterministic CI, or gitignore it. Redact `Authorization` and `api-key` headers before committing any cassette.
- **Burn estimate without replay:** about 40 LLM-touching tests × 1–2 calls, run 15 times a day locally plus CI, is about 600–1,200 calls/day. That exceeds a Groq model's 1K RPD, and Gemini Flash (20 RPD) or OpenRouter (50/day) would be gone within the first run. With replay plus a capped smoke suite: ≤10 calls per run.
- **Prompt exploration:** iterate against a free fast model (Groq gpt-oss-20b) or a local model on the developer laptop (Ollama or llama.cpp, not the 1 GB server). Do final tuning against the real production model with recording on, and spend Azure credit there rather than free quotas.

### Gaps
- No data on how much traffic hackathon graders send, or how far they replay scripted inputs.
- The maintenance status of reqwest-vcr and cassetter was not checked.

---

## Q7. What do "agentic AI" hackathon problems require at the API level, and how do you stay within tight latency limits?

### Takeaway
Graded "agentic" hackathons typically:
- Expose a REST endpoint you build, often protected by `x-api-key`.
- Send multi-turn or single-shot JSON to it.
- Expect a fast reply in a fixed JSON schema.
- Require structured extraction or classification, for example UPI IDs, bank accounts or phishing links.
- Sometimes require a final callback or report.

Human-judged events reward visible tool-using loops.

To stay within tight limits:
- Make at most one LLM call per request on the hot path, returning a strict JSON object with the decision, the reply and the extracted fields.
- Run deterministic tools in code.
- Move multi-step agent work to background tasks, or spread it across conversation turns.
- Always have a schema-valid fallback.

### Cited Findings
- India AI Impact Buildathon 2026 (HCL × GUVI), Problem Statement 2, "Agentic Honeypot": detect scam messages, engage scammers with an autonomous agent, and extract intelligence such as UPI IDs, bank accounts and phishing links.
  - A final callback is POSTed to `https://hackathon.guvi.in/api/updateHoneyPotFinalResult` with `sessionId`, `scamDetected`, `totalMessagesExchanged`, `extractedIntelligence` and `agentNotes`.
  - Requests are authenticated with an `x-api-key` header, and teams choose the route path.
  - A GUVI "Honeypot Endpoint Tester" checks reachability and auth.
  - All of this is UNOFFICIAL, taken from participant repos — [Apurva654 repo](https://github.com/Apurva654/agentic-honeypot-buildathon); [K-vino repo](https://github.com/K-vino/agentic-scam-honeypot)
- Example details from one participant repo:
  - Request fields: `sessionId`, `message`, `conversationHistory`, `metadata`. Response: `{"status":"success","reply":"..."}`.
  - The tester may send GET, or POST with no body, so the repo deliberately avoids 405/422 responses.
  - Real evaluation reportedly uses a "Mock Scammer API".
  - Repo defaults: at most 20 messages per session, and a callback after at least 3 messages.

  — [K-vino repo](https://github.com/K-vino/agentic-scam-honeypot)
- AgentX Challenge 2026 is judged by humans reading execution traces. "Wrappers" without a real tool loop are capped at 40%. Scoring: 40 points for agentic architecture and autonomy, 30 for domain utility and execution. Teams get a 6-hour build window — [AgentX](https://hackthonagentx.netlify.app/)
- ET AI Hackathon (Agentic Edition) scaffold: an LLM judge must return strict JSON with `attack_type`, `confidence`, `action` and `reasoning` — [ET AI repo](https://github.com/JahnaviMuthyala/ET-AI-Hackathon-Agentic-Edition)
- Qloo's hackathon API keys carry rate and monthly quota limits, so external tools are quota-bound too — [Qloo guide](https://docs.qloo.com/reference/qloo-llm-hackathon-developer-guide)
- Each sequential call adds wait time. Combine steps when one request has enough information, parallelize independent lookups, and don't default to an LLM — [OpenAI latency optimization](https://developers.openai.com/api/docs/guides/latency-optimization)
- Groq structured outputs can't be combined with tool use — [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- Reasoning effort dominates first-token time. gpt-5-nano takes 0.8–1.0 s at minimal versus 4.7–12.4 s at medium (the default) — [arXiv 2601.03285](https://arxiv.org/pdf/2601.03285); [OpenAI GPT-5 cookbook](https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_new_params_and_tools)
- Agent loops shouldn't block; one API-for-agents guide recommends a 2 s timeout — [APILayer](https://blog.apilayer.com/how-to-choose-an-api-for-ai-agents-a-2026-evaluation-framework-with-real-examples/)

### Inferences
- **Typical API-level requirements:**
  1. Auth header check, returning the grader's expected error shape.
  2. Tolerant parsing: a missing or empty body still gets 200 and a valid schema.
  3. A fixed response schema.
  4. A per-turn latency limit.
  5. Session state keyed by `sessionId`: an in-memory map with TTL is enough, since 1 GB holds thousands of text sessions.
  6. Structured extraction and classification.
  7. An outbound callback or report.
  8. Correct behaviour under concurrent evaluator traffic.
- **Latency-safe "agentic" turn handler:**
  1. Run regex extraction and a keyword/embedding scam score. These take a few ms.
  2. If needed, make **one** strict-JSON LLM call returning `{is_scam, confidence, reply, extracted:{...}, next_action}`.
  3. Merge with the regex results; regex wins for exact tokens.
  4. Respond.
  5. After responding, use `tokio::spawn` for slow tool work such as URL reputation checks and the final callback, with its own timeouts and retries. Store the results in session state for later turns and the final report.
  6. The "agent loop" runs across conversation turns, not inside one HTTP request.
- **One call with tools vs. a multi-turn tool loop:** every tool round-trip adds another full LLM TTFT, at least 0.5–1.5 s on fast providers, plus tail latency. A 3-step loop is about 3–6 s at p50 and worse at p95, which doesn't fit 2–5 s limits.
  - Prefer the "model emits a JSON action, code executes the deterministic tools" pattern, which is one LLM call. On Groq this pattern is also required if you want strict schemas, because strict schemas and tools can't be combined.
  - Hard-cap any request at 2 LLM calls, and check the deadline between steps.
- **For human-judged events:** emit a structured trace (plan → tool → observation → decision) even when the steps are deterministic, and expose it, for example at `GET /trace/{sessionId}`. This shows "autonomy" without extra LLM calls.
- **If thousands of evaluator turns arrive:** serve scripted, repeated evaluator messages from the exact cache. Keep template replies per scam type or persona as the deterministic fallback. Spend Azure credit on the residual ambiguous turns.

### Gaps
- No official GUVI problem statement, scoring rubric or explicit response-time limit was found. Every detail above comes from participant repos.
- No authoritative survey of what automated-grading hackathon APIs require was found.

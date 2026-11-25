# Developer Target Catalog (100 Sites)

Generated from [`catalog/sites.yaml`](../catalog/sites.yaml). Total sites: **100** (`stable`: 50, `experimental`: 3, `candidate`: 39, `blocked`: 8).

Use the built-in pipeline to turn any site into a verified recipe:

```bash
uv run api-everything probe <site-id>
uv run api-everything scaffold <site-id> --probe --out-dir recipes_staging
uv run api-everything promote <site>.<endpoint> --recipes-dir recipes_staging
```

| # | ID | Site | Category | Status | Mode | Recipe | Notes |
|---|---|---|---|---|---|---|---|
| 1 | `hackernews` | Hacker News (Algolia) | news-community | `stable` | `xhr` | `hackernews.search` | Captures Algolia XHR JSON (hits, title, url, points, author). |
| 2 | `github` | GitHub | code-hosting | `stable` | `json_endpoint` | `github.explore` | Top starred repositories by topic via GitHub public JSON search endpoint. |
| 3 | `wikipedia` | Wikipedia | docs-reference | `stable` | `json_endpoint` | `wikipedia.summary` | Structured Wikimedia REST page summary (title, description, extract, content_urls). |
| 4 | `mastodon` | Mastodon (mastodon.social) | news-community | `stable` | `xhr` | `mastodon.explore` | Captures trending public statuses XHR on mastodon.social/explore. |
| 5 | `substack` | Substack | news-community | `stable` | `xhr` | `substack.search` | Captures Substack search fetch JSON (posts, newsletters, profiles). |
| 6 | `reddit` | Reddit | news-community | `experimental` | `json_endpoint` | `reddit.search` | Returns HTTP 403 block page for automated Chrome; kept experimental. |
| 7 | `quora` | Quora | news-community | `experimental` | `xhr` | `quora.answers` | Blocked by Cloudflare verification (HTTP 403) without manual login; placeholder matcher. |
| 8 | `npm` | npm Registry | package-registries | `stable` | `json_endpoint` | `npm.search` | JavaScript/TypeScript package search via registry.npmjs.org JSON (www.npmjs.com blocks bots). |
| 9 | `pypi` | PyPI | package-registries | `stable` | `json_endpoint` | `pypi.package` | Python package releases, dependencies, and maintainer metadata. |
| 10 | `crates` | crates.io | package-registries | `stable` | `xhr` | `crates.search` | Rust crate search and download stats via Ember XHR calls. |
| 11 | `rubygems` | RubyGems | package-registries | `stable` | `json_endpoint` | `rubygems.search` | Ruby gem search, versions, and reverse dependency counts. |
| 12 | `packagist` | Packagist | package-registries | `stable` | `json_endpoint` | `packagist.search` | PHP Composer package registry search JSON. |
| 13 | `pubdev` | pub.dev | package-registries | `stable` | `json_endpoint` | `pubdev.search` | Dart and Flutter package search and pub points. |
| 14 | `hexpm` | Hex.pm | package-registries | `stable` | `json_endpoint` | `hexpm.search` | Elixir and Erlang package registry JSON. |
| 15 | `nuget` | NuGet | package-registries | `stable` | `json_endpoint` | `nuget.search` | .NET NuGet package search and version listing. |
| 16 | `mavencentral` | Maven Central | package-registries | `candidate` | `json_endpoint` | `mavencentral.search` (planned) | Java/JVM artifact search on Maven Central. |
| 17 | `pkg_go_dev` | Go Modules (deps.dev) | package-registries | `candidate` | `json_endpoint` | `pkg_go_dev.package` (planned) | Go module versions, dependencies, and Scorecard metadata via deps.dev JSON. |
| 18 | `homebrew` | Homebrew Formulae | package-registries | `stable` | `json_endpoint` | `homebrew.formula` | Homebrew formula metadata, bottles, dependencies, and install analytics. |
| 19 | `conda_forge` | Anaconda / conda-forge | package-registries | `candidate` | `json_endpoint` | `conda_forge.package` (planned) | Conda-forge builds, platforms, and version metadata. |
| 20 | `jsr` | JSR Registry | package-registries | `candidate` | `xhr` | `jsr.search` (planned) | Modern TypeScript/Deno/Node JSR registry search. |
| 21 | `huggingface` | Hugging Face | ai-ml | `candidate` | `xhr` | `huggingface.models` (planned) | Open-weight AI models, downloads, likes, and pipeline tags. |
| 22 | `arxiv` | arXiv | ai-ml | `candidate` | `unknown` | `arxiv.search` (planned) | Preprint papers in CS, ML, math, and physics (Atom/XHR probe needed). |
| 23 | `semanticscholar` | Semantic Scholar | ai-ml | `candidate` | `xhr` | `semanticscholar.search` (planned) | Academic paper citations, abstracts, and open-access PDFs via XHR. |
| 24 | `openreview` | OpenReview | ai-ml | `candidate` | `json_endpoint` | `openreview.search` (planned) | ML conference papers (ICLR/NeurIPS/ICML), scores, and peer reviews. |
| 25 | `hf_papers` | Hugging Face Daily Papers | ai-ml | `candidate` | `xhr` | `hf_papers.daily` (planned) | Daily trending AI/ML research papers curated on Hugging Face. |
| 26 | `ollama` | Ollama Library | ai-ml | `candidate` | `unknown` | `ollama.search` (planned) | Local LLM weights, quantization tags, and pull counts. |
| 27 | `replicate` | Replicate | ai-ml | `candidate` | `xhr` | `replicate.explore` (planned) | Hosted inference models, run counts, and schema definitions. |
| 28 | `civitai` | Civitai | ai-ml | `stable` | `json_endpoint` | `civitai.models` | Diffusion models, LoRAs, and community checkpoints. |
| 29 | `kaggle` | Kaggle | ai-ml | `candidate` | `xhr` | `kaggle.datasets` (planned) | Public datasets, notebooks, and ML competition leaderboards. |
| 30 | `openrouter` | OpenRouter Models | ai-ml | `stable` | `json_endpoint` | `openrouter.models` | Live catalog of LLM pricing, context lengths, and provider routing. |
| 31 | `lmarena` | Chatbot Arena (LMArena) | ai-ml | `candidate` | `xhr` | `lmarena.leaderboard` (planned) | Crowdsourced LLM Elo ratings and model rankings. |
| 32 | `wandb` | Weights & Biases | ai-ml | `candidate` | `xhr` | `wandb.feed` (planned) | Public ML engineering reports and experiment benchmarks. |
| 33 | `together` | Together AI | ai-ml | `candidate` | `xhr` | `together.models` (planned) | Hosted open-source model catalog and context specs. |
| 34 | `smith_langchain` | LangSmith Hub | ai-ml | `candidate` | `xhr` | `smith_langchain.prompts` (planned) | Community LLM prompt templates and pull counts. |
| 35 | `lobsters` | Lobste.rs | news-community | `stable` | `json_endpoint` | `lobsters.hottest` | Computing-focused link aggregator with tags, scores, and comment counts. |
| 36 | `devto` | DEV Community | news-community | `stable` | `json_endpoint` | `devto.articles` | Developer blog posts, reactions, reading time, and author metadata. |
| 37 | `hashnode` | Hashnode | news-community | `candidate` | `xhr` | `hashnode.explore` (planned) | Engineering articles via Hashnode's GraphQL XHR feed. |
| 38 | `medium` | Medium | news-community | `blocked` | `xhr` | `medium.tag` (planned) | Frequently behind Cloudflare challenge on automated Chrome. |
| 39 | `stackoverflow` | Stack Overflow | docs-reference | `stable` | `json_endpoint` | `stackoverflow.search` | Stack Overflow Q&A search with scores, tags, and accepted answers. |
| 40 | `stackexchange` | Stack Exchange Sites | docs-reference | `candidate` | `json_endpoint` | `stackexchange.sites` (planned) | Directory of technical Q&A communities across Stack Exchange. |
| 41 | `slashdot` | Slashdot | news-community | `candidate` | `unknown` | `slashdot.feed` (planned) | Classic tech news headlines and discussion counts. |
| 42 | `infoq` | InfoQ | news-community | `candidate` | `xhr` | `infoq.news` (planned) | Software architecture news, QCon talks, and engineering trends. |
| 43 | `producthunt` | Product Hunt | news-community | `blocked` | `xhr` | `producthunt.feed` (planned) | Often enforces Cloudflare protection on headless Chrome. |
| 44 | `echojs` | Echo JS | news-community | `stable` | `json_endpoint` | `echojs.latest` | JavaScript and frontend engineering link feed JSON. |
| 45 | `dailydev` | daily.dev | news-community | `candidate` | `xhr` | `dailydev.feed` (planned) | Curated developer news feed via GraphQL XHR. |
| 46 | `bluesky` | Bluesky | news-community | `blocked` | `json_endpoint` | `bluesky.trends` (planned) | public.api.bsky.app returned HTTP 403 to automated Chrome when probed. |
| 47 | `lemmy` | Lemmy (programming.dev) | news-community | `stable` | `json_endpoint` | `lemmy.hot` | Federated programming forum posts and discussion counts. |
| 48 | `lesswrong` | LessWrong | news-community | `candidate` | `xhr` | `lesswrong.feed` (planned) | Technical rationality and AI alignment essays via GraphQL XHR. |
| 49 | `gitlab` | GitLab | code-hosting | `stable` | `json_endpoint` | `gitlab.search` | Public GitLab repositories, stars, and activity timestamps. |
| 50 | `codeberg` | Codeberg | code-hosting | `blocked` | `json_endpoint` | `codeberg.search` (planned) | codeberg.org/api/v1/repos/search returned HTTP 429 rate-limit block when probed. |
| 51 | `sourcehut` | SourceHut | code-hosting | `candidate` | `unknown` | `sourcehut.projects` (planned) | Minimalist open-source projects, mailing lists, and builds. |
| 52 | `launchpad` | Ubuntu Launchpad | code-hosting | `blocked` | `json_endpoint` | `launchpad.bugs` (planned) | Returned HTTP 403 block when probed. |
| 53 | `bugzilla` | Mozilla Bugzilla | code-hosting | `stable` | `json_endpoint` | `bugzilla.bugs` | Firefox and Gecko issue tracker REST JSON. |
| 54 | `chromium_bugs` | Chromium Issue Tracker | code-hosting | `candidate` | `xhr` | `chromium_bugs.issues` (planned) | Blink/V8/Chrome bug tracker internal XHR responses. |
| 55 | `deps_dev` | Google deps.dev | code-hosting | `stable` | `json_endpoint` | `deps_dev.package` | npm package identity and available versions via Google deps.dev. |
| 56 | `ecosystems` | Ecosyste.ms | code-hosting | `experimental` | `json_endpoint` | `ecosystems.package` | Returned HTTP 402 (Payment Required) on live check --all; kept experimental. |
| 57 | `libraries_io` | Libraries.io | code-hosting | `candidate` | `unknown` | `libraries_io.search` (planned) | Cross-ecosystem package discovery and dependent counts. |
| 58 | `ossinsight` | OSSInsight | code-hosting | `candidate` | `xhr` | `ossinsight.trending` (planned) | OSSInsight live analytics service scheduled for deprecation (Dec 2026); kept out of stable until a supported endpoint exists. |
| 59 | `dockerhub` | Docker Hub | cloud-devops | `blocked` | `xhr` | `dockerhub.search` (planned) | hub.docker.com/search returned HTTP 403 block page to automated Chrome when probed. |
| 60 | `quay` | Quay.io | cloud-devops | `stable` | `json_endpoint` | `quay.search` | Red Hat Quay container repository search JSON. |
| 61 | `artifacthub` | Artifact Hub | cloud-devops | `stable` | `json_endpoint` | `artifacthub.search` | Helm charts, Kubernetes operators, and OLM packages. |
| 62 | `terraform_registry` | Terraform Registry | cloud-devops | `stable` | `json_endpoint` | `terraform_registry.search` | Terraform modules and providers with download counts. |
| 63 | `ansible_galaxy` | Ansible Galaxy | cloud-devops | `candidate` | `json_endpoint` | `ansible_galaxy.search` (planned) | Ansible collections and automation roles search JSON. |
| 64 | `github_status` | GitHub Status | cloud-devops | `stable` | `json_endpoint` | `github_status.summary` | Live GitHub Actions, API, and Git operational status JSON. |
| 65 | `cloudflare_status` | Cloudflare Status | cloud-devops | `stable` | `json_endpoint` | `cloudflare_status.summary` | Cloudflare edge/DNS/Workers operational status and incidents. |
| 66 | `openai_status` | OpenAI Status | cloud-devops | `stable` | `json_endpoint` | `openai_status.summary` | OpenAI API, ChatGPT, and platform incident telemetry. |
| 67 | `vercel_status` | Vercel Status | cloud-devops | `stable` | `json_endpoint` | `vercel_status.summary` | Vercel builds, edge network, and serverless incident feed. |
| 68 | `npm_status` | npm Status | cloud-devops | `stable` | `json_endpoint` | `npm_status.summary` | npm registry uptime and active incident status. |
| 69 | `cncf_landscape` | CNCF Landscape | cloud-devops | `candidate` | `xhr` | `cncf_landscape.projects` (planned) | Cloud Native Computing Foundation graduated and incubating projects. |
| 70 | `caniuse` | Can I Use | cloud-devops | `stable` | `xhr` | `caniuse.search` | Browser support matrix data for web platform APIs. |
| 71 | `nvd` | NIST NVD (CVE Database) | security-cve | `stable` | `json_endpoint` | `nvd.cves` | Official NIST vulnerability feed with CVSS scores and CPEs. |
| 72 | `osv` | Google OSV | security-cve | `candidate` | `xhr` | `osv.search` (planned) | Open-source vulnerability database across PyPI, npm, Go, Rust, and Linux. |
| 73 | `cisa_kev` | CISA KEV Catalog | security-cve | `candidate` | `json_endpoint` | `cisa_kev.catalog` (planned) | CISA Known Exploited Vulnerabilities feed for security triage. |
| 74 | `epss` | FIRST EPSS Scores | security-cve | `stable` | `json_endpoint` | `epss.score` | Exploit Prediction Scoring System probability and percentile per CVE. |
| 75 | `github_advisories` | GitHub Security Advisories | security-cve | `stable` | `json_endpoint` | `github_advisories.list` | Reviewed CVE and GHSA advisories across package ecosystems. |
| 76 | `cve_org` | CVE.org | security-cve | `stable` | `json_endpoint` | `cve_org.record` | Official CVE Record JSON 5.0 metadata from CVE.org. |
| 77 | `crt_sh` | crt.sh Certificate Transparency | security-cve | `candidate` | `json_endpoint` | `crt_sh.certs` (planned) | Certificate Transparency subdomain and issuer logs. |
| 78 | `urlhaus` | abuse.ch URLhaus | security-cve | `candidate` | `json_endpoint` | `urlhaus.recent` (planned) | Recent malware distribution URLs for threat-intel pipelines. |
| 79 | `mdn` | MDN Web Docs | docs-reference | `stable` | `json_endpoint` | `mdn.search` | Mozilla Developer Network documentation search JSON. |
| 80 | `wikidata` | Wikidata | docs-reference | `candidate` | `json_endpoint` | `wikidata.search` (planned) | Knowledge graph entity IDs and structured descriptions. |
| 81 | `wikimedia_commons` | Wikimedia Commons | docs-reference | `stable` | `json_endpoint` | `wikimedia_commons.search` | Openly licensed media and diagram file search JSON (File namespace 6). |
| 82 | `ietf_datatracker` | IETF Datatracker | docs-reference | `blocked` | `json_endpoint` | `ietf_datatracker.docs` (planned) | Returned HTTP 403 block when probed. |
| 83 | `w3c` | W3C Specifications | docs-reference | `stable` | `json_endpoint` | `w3c.specs` | W3C web standards catalog and specification status. |
| 84 | `peps` | Python PEPs | docs-reference | `stable` | `json_endpoint` | `peps.list` | Complete machine-readable index of Python Enhancement Proposals. |
| 85 | `tc39` | TC39 Proposals | docs-reference | `stable` | `json_endpoint` | `tc39.proposals` | ECMAScript standardization proposals and stage tracking. |
| 86 | `techempower` | TechEmpower Benchmarks | docs-reference | `candidate` | `xhr` | `techempower.results` (planned) | Web framework throughput and latency benchmark results. |
| 87 | `db_engines` | DB-Engines Ranking | docs-reference | `candidate` | `unknown` | `db_engines.ranking` (planned) | Monthly database popularity scores across SQL and NoSQL engines. |
| 88 | `apis_guru` | APIs.guru Directory | apis-standards | `candidate` | `json_endpoint` | `apis_guru.list` (planned) | OpenAPI/Swagger directory of public web APIs. |
| 89 | `remoteok` | RemoteOK | productivity-jobs | `stable` | `json_endpoint` | `remoteok.jobs` | Remote software engineering job listings with tags and salary ranges. |
| 90 | `himalayas` | Himalayas | productivity-jobs | `stable` | `json_endpoint` | `himalayas.jobs` | Remote tech jobs with timezone, seniority, and compensation metadata. |
| 91 | `arbeitnow` | Arbeitnow | productivity-jobs | `stable` | `json_endpoint` | `arbeitnow.jobs` | European and remote engineering job board JSON. |
| 92 | `yc_companies` | Y Combinator Companies | productivity-jobs | `candidate` | `xhr` | `yc_companies.directory` (planned) | YC startup directory via Algolia XHR search (batch, tags, hiring status). |
| 93 | `wellfound` | Wellfound (AngelList) | productivity-jobs | `blocked` | `xhr` | `wellfound.jobs` (planned) | Protected by strict bot detection (DataDome); requires manual session. |
| 94 | `luma` | Lu.ma Tech Events | productivity-jobs | `candidate` | `xhr` | `luma.events` (planned) | Developer meetups, hackathons, and AI events via XHR JSON. |
| 95 | `openmeteo` | Open-Meteo | data-science | `stable` | `json_endpoint` | `openmeteo.forecast` | Free weather forecast JSON for developer demos and pipelines. |
| 96 | `openstreetmap` | OpenStreetMap Nominatim | data-science | `stable` | `json_endpoint` | `openstreetmap.geocode` | Open geocoding and reverse-geocoding coordinates JSON. |
| 97 | `worldbank` | World Bank Open Data | data-science | `stable` | `json_endpoint` | `worldbank.indicator` | Macroeconomic time-series indicators across countries. |
| 98 | `coingecko` | CoinGecko | data-science | `stable` | `json_endpoint` | `coingecko.trending` | Trending crypto tokens, prices, and market cap ranks. |
| 99 | `sec_edgar` | SEC EDGAR | data-science | `candidate` | `json_endpoint` | `sec_edgar.search` (planned) | Public US company 10-K/10-Q/8-K filings index JSON. |
| 100 | `crossref` | Crossref | data-science | `stable` | `json_endpoint` | `crossref.works` | Scholarly DOI metadata, authors, publishers, and citation counts. |

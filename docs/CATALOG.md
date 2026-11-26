# Developer Target Catalog (120 Sites)

Generated from [`catalog/sites.yaml`](../catalog/sites.yaml). Total sites: **120** (`stable`: 77, `experimental`: 25, `candidate`: 1, `blocked`: 17).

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
| 16 | `mavencentral` | Maven Central | package-registries | `experimental` | `json_endpoint` | `mavencentral.search` (planned) | search.maven.org frequently exceeds 10s page timeout. |
| 17 | `pkg_go_dev` | Go Modules (deps.dev) | package-registries | `stable` | `json_endpoint` | `pkg_go_dev.package` | Go module versions, dependencies, and Scorecard metadata via deps.dev JSON. |
| 18 | `homebrew` | Homebrew Formulae | package-registries | `stable` | `json_endpoint` | `homebrew.formula` | Homebrew formula metadata, bottles, dependencies, and install analytics. |
| 19 | `conda_forge` | Anaconda / conda-forge | package-registries | `stable` | `json_endpoint` | `conda_forge.package` | Conda-forge package metadata via Anaconda API (smaller packages stay under 5 MB). |
| 20 | `jsr` | JSR Registry | package-registries | `stable` | `json_endpoint` | `jsr.search` | Modern TypeScript/Deno/Node JSR package search JSON. |
| 21 | `huggingface` | Hugging Face | ai-ml | `stable` | `json_endpoint` | `huggingface.models` | Open-weight AI models, likes, and trending scores via Hugging Face public JSON API. |
| 22 | `arxiv` | arXiv | ai-ml | `experimental` | `unknown` | `arxiv.search` (planned) | export.arxiv.org returns Atom XML rather than JSON. |
| 23 | `semanticscholar` | Semantic Scholar | ai-ml | `blocked` | `json_endpoint` | `semanticscholar.search` (planned) | api.semanticscholar.org returned HTTP 429 rate-limit block. |
| 24 | `openreview` | OpenReview | ai-ml | `experimental` | `json_endpoint` | `openreview.search` (planned) | api2.openreview.net search query endpoint returned HTTP 400. |
| 25 | `hf_papers` | Hugging Face Daily Papers | ai-ml | `stable` | `json_endpoint` | `hf_papers.daily` | Daily trending AI/ML research papers via Hugging Face public JSON API. |
| 26 | `ollama` | Ollama Library | ai-ml | `experimental` | `unknown` | `ollama.search` (planned) | ollama.com/search is server-rendered HTML with no JSON XHR. |
| 27 | `replicate` | Replicate | ai-ml | `experimental` | `xhr` | `replicate.explore` (planned) | replicate.com/explore only emits Remix manifest JSON, not model list API. |
| 28 | `civitai` | Civitai | ai-ml | `stable` | `json_endpoint` | `civitai.models` | Diffusion models, LoRAs, and community checkpoints. |
| 29 | `kaggle` | Kaggle | ai-ml | `experimental` | `xhr` | `kaggle.datasets` (planned) | kaggle.com/datasets only emits feature-flag JSON on initial load. |
| 30 | `openrouter` | OpenRouter Models | ai-ml | `stable` | `json_endpoint` | `openrouter.models` | Live catalog of LLM pricing, context lengths, and provider routing. |
| 31 | `lmarena` | Chatbot Arena (LMArena) | ai-ml | `blocked` | `xhr` | `lmarena.leaderboard` (planned) | lmarena.ai/leaderboard returned HTTP 403 block to automated Chrome. |
| 32 | `wandb` | Weights & Biases | ai-ml | `experimental` | `xhr` | `wandb.feed` (planned) | wandb.ai only emits cookie-consent JSON on initial load. |
| 33 | `together` | Together AI | ai-ml | `experimental` | `xhr` | `together.models` (planned) | together.ai/models only emits cookie-consent JSON on initial load. |
| 34 | `smith_langchain` | LangSmith Hub | ai-ml | `experimental` | `xhr` | `smith_langchain.prompts` (planned) | smith.langchain.com/hub only emits status summary JSON on initial load. |
| 35 | `lobsters` | Lobste.rs | news-community | `stable` | `json_endpoint` | `lobsters.hottest` | Computing-focused link aggregator with tags, scores, and comment counts. |
| 36 | `devto` | DEV Community | news-community | `stable` | `json_endpoint` | `devto.articles` | Developer blog posts, reactions, reading time, and author metadata. |
| 37 | `hashnode` | Hashnode | news-community | `experimental` | `xhr` | `hashnode.explore` (planned) | hashnode.com/explore only emits changelog JSON on initial load. |
| 38 | `medium` | Medium | news-community | `blocked` | `xhr` | `medium.tag` (planned) | Frequently behind Cloudflare challenge on automated Chrome. |
| 39 | `stackoverflow` | Stack Overflow | docs-reference | `stable` | `json_endpoint` | `stackoverflow.search` | Stack Overflow Q&A search with scores, tags, and accepted answers. |
| 40 | `stackexchange` | Stack Exchange Sites | docs-reference | `stable` | `json_endpoint` | `stackexchange.sites` | Directory of technical Q&A communities across Stack Exchange. |
| 41 | `slashdot` | Slashdot | news-community | `experimental` | `unknown` | `slashdot.feed` (planned) | slashdot.org is server-rendered HTML with no content JSON XHR. |
| 42 | `infoq` | InfoQ | news-community | `experimental` | `xhr` | `infoq.news` (planned) | infoq.com/news is server-rendered HTML with no content JSON XHR. |
| 43 | `producthunt` | Product Hunt | news-community | `blocked` | `xhr` | `producthunt.feed` (planned) | Often enforces Cloudflare protection on headless Chrome. |
| 44 | `echojs` | Echo JS | news-community | `stable` | `json_endpoint` | `echojs.latest` | JavaScript and frontend engineering link feed JSON. |
| 45 | `dailydev` | daily.dev | news-community | `experimental` | `xhr` | `dailydev.feed` (planned) | app.daily.dev only emits boot config JSON when logged out. |
| 46 | `bluesky` | Bluesky | news-community | `blocked` | `json_endpoint` | `bluesky.trends` (planned) | public.api.bsky.app returned HTTP 403 to automated Chrome when probed. |
| 47 | `lemmy` | Lemmy (programming.dev) | news-community | `stable` | `json_endpoint` | `lemmy.hot` | Federated programming forum posts and discussion counts. |
| 48 | `lesswrong` | LessWrong | news-community | `stable` | `xhr` | `lesswrong.feed` | Technical rationality and AI alignment essays via GraphQL XHR. |
| 49 | `gitlab` | GitLab | code-hosting | `stable` | `json_endpoint` | `gitlab.search` | Public GitLab repositories, stars, and activity timestamps. |
| 50 | `codeberg` | Codeberg | code-hosting | `blocked` | `json_endpoint` | `codeberg.search` (planned) | codeberg.org/api/v1/repos/search returned HTTP 429 rate-limit block when probed. |
| 51 | `sourcehut` | SourceHut | code-hosting | `blocked` | `unknown` | `sourcehut.projects` (planned) | sr.ht/projects returned HTTP 502 Bad Gateway when probed. |
| 52 | `launchpad` | Ubuntu Launchpad | code-hosting | `blocked` | `json_endpoint` | `launchpad.bugs` (planned) | Returned HTTP 403 block when probed. |
| 53 | `bugzilla` | Mozilla Bugzilla | code-hosting | `stable` | `json_endpoint` | `bugzilla.bugs` | Firefox and Gecko issue tracker REST JSON. |
| 54 | `chromium_bugs` | Chromium Issue Tracker | code-hosting | `experimental` | `xhr` | `chromium_bugs.issues` (planned) | issues.chromium.org only emits internal RPC metadata when probed. |
| 55 | `deps_dev` | Google deps.dev | code-hosting | `stable` | `json_endpoint` | `deps_dev.package` | npm package identity and available versions via Google deps.dev. |
| 56 | `ecosystems` | Ecosyste.ms | code-hosting | `experimental` | `json_endpoint` | `ecosystems.package` | Returned HTTP 402 (Payment Required) on live check --all; kept experimental. |
| 57 | `libraries_io` | Libraries.io | code-hosting | `blocked` | `unknown` | `libraries_io.search` (planned) | libraries.io/search returned HTTP 403 block to automated Chrome. |
| 58 | `ossinsight` | OSSInsight | code-hosting | `candidate` | `xhr` | `ossinsight.trending` (planned) | OSSInsight live analytics service scheduled for deprecation (Dec 2026); kept out of stable until a supported endpoint exists. |
| 59 | `dockerhub` | Docker Hub | cloud-devops | `blocked` | `xhr` | `dockerhub.search` (planned) | hub.docker.com/search returned HTTP 403 block page to automated Chrome when probed. |
| 60 | `quay` | Quay.io | cloud-devops | `stable` | `json_endpoint` | `quay.search` | Red Hat Quay container repository search JSON. |
| 61 | `artifacthub` | Artifact Hub | cloud-devops | `stable` | `json_endpoint` | `artifacthub.search` | Helm charts, Kubernetes operators, and OLM packages. |
| 62 | `terraform_registry` | Terraform Registry | cloud-devops | `stable` | `json_endpoint` | `terraform_registry.search` | Terraform modules and providers with download counts. |
| 63 | `ansible_galaxy` | Ansible Galaxy | cloud-devops | `experimental` | `json_endpoint` | `ansible_galaxy.search` (planned) | galaxy.ansible.com/api/v3 search did not return JSON in browser load. |
| 64 | `github_status` | GitHub Status | cloud-devops | `stable` | `json_endpoint` | `github_status.summary` | Live GitHub Actions, API, and Git operational status JSON. |
| 65 | `cloudflare_status` | Cloudflare Status | cloud-devops | `stable` | `json_endpoint` | `cloudflare_status.summary` | Cloudflare edge/DNS/Workers operational status and incidents. |
| 66 | `openai_status` | OpenAI Status | cloud-devops | `stable` | `json_endpoint` | `openai_status.summary` | OpenAI API, ChatGPT, and platform incident telemetry. |
| 67 | `vercel_status` | Vercel Status | cloud-devops | `stable` | `json_endpoint` | `vercel_status.summary` | Vercel builds, edge network, and serverless incident feed. |
| 68 | `npm_status` | npm Status | cloud-devops | `stable` | `json_endpoint` | `npm_status.summary` | npm registry uptime and active incident status. |
| 69 | `cncf_landscape` | CNCF Landscape | cloud-devops | `stable` | `json_endpoint` | `cncf_landscape.projects` | CNCF Landscape categories, groups, and projects JSON. |
| 70 | `caniuse` | Can I Use | cloud-devops | `stable` | `xhr` | `caniuse.search` | Browser support matrix data for web platform APIs. |
| 71 | `nvd` | NIST NVD (CVE Database) | security-cve | `stable` | `json_endpoint` | `nvd.cves` | Official NIST vulnerability feed with CVSS scores and CPEs. |
| 72 | `osv` | Google OSV | security-cve | `stable` | `json_endpoint` | `osv.vuln` | Open-source vulnerability record JSON from OSV.dev. |
| 73 | `cisa_kev` | CISA KEV Catalog | security-cve | `stable` | `json_endpoint` | `cisa_kev.catalog` | CISA Known Exploited Vulnerabilities feed for security triage. |
| 74 | `epss` | FIRST EPSS Scores | security-cve | `stable` | `json_endpoint` | `epss.score` | Exploit Prediction Scoring System probability and percentile per CVE. |
| 75 | `github_advisories` | GitHub Security Advisories | security-cve | `stable` | `json_endpoint` | `github_advisories.list` | Reviewed CVE and GHSA advisories across package ecosystems. |
| 76 | `cve_org` | CVE.org | security-cve | `stable` | `json_endpoint` | `cve_org.record` | Official CVE Record JSON 5.0 metadata from CVE.org. |
| 77 | `crt_sh` | crt.sh Certificate Transparency | security-cve | `blocked` | `json_endpoint` | `crt_sh.certs` (planned) | crt.sh returned HTTP 502 Bad Gateway when probed. |
| 78 | `urlhaus` | abuse.ch URLhaus | security-cve | `experimental` | `json_endpoint` | `urlhaus.recent` (planned) | urlhaus-api.abuse.ch triggers browser file download instead of inline JSON view. |
| 79 | `mdn` | MDN Web Docs | docs-reference | `stable` | `json_endpoint` | `mdn.search` | Mozilla Developer Network documentation search JSON. |
| 80 | `wikidata` | Wikidata | docs-reference | `stable` | `json_endpoint` | `wikidata.search` | Knowledge graph entity IDs and structured descriptions. |
| 81 | `wikimedia_commons` | Wikimedia Commons | docs-reference | `stable` | `json_endpoint` | `wikimedia_commons.search` | Openly licensed media and diagram file search JSON (File namespace 6). |
| 82 | `ietf_datatracker` | IETF Datatracker | docs-reference | `blocked` | `json_endpoint` | `ietf_datatracker.docs` (planned) | Returned HTTP 403 block when probed. |
| 83 | `w3c` | W3C Specifications | docs-reference | `stable` | `json_endpoint` | `w3c.specs` | W3C web standards catalog and specification status. |
| 84 | `peps` | Python PEPs | docs-reference | `stable` | `json_endpoint` | `peps.list` | Complete machine-readable index of Python Enhancement Proposals. |
| 85 | `tc39` | TC39 Proposals | docs-reference | `stable` | `json_endpoint` | `tc39.proposals` | ECMAScript standardization proposals and stage tracking. |
| 86 | `techempower` | TechEmpower Benchmarks | docs-reference | `experimental` | `xhr` | `techempower.results` (planned) | techempower.com/benchmarks did not emit benchmark JSON within probe wait window. |
| 87 | `db_engines` | DB-Engines Ranking | docs-reference | `experimental` | `unknown` | `db_engines.ranking` (planned) | db-engines.com/en/ranking is server-rendered HTML with no JSON XHR. |
| 88 | `apis_guru` | APIs.guru Directory | apis-standards | `stable` | `json_endpoint` | `apis_guru.providers` | OpenAPI/Swagger directory providers list (list.json exceeds 5 MB cap). |
| 89 | `remoteok` | RemoteOK | productivity-jobs | `stable` | `json_endpoint` | `remoteok.jobs` | Remote software engineering job listings with tags and salary ranges. |
| 90 | `himalayas` | Himalayas | productivity-jobs | `stable` | `json_endpoint` | `himalayas.jobs` | Remote tech jobs with timezone, seniority, and compensation metadata. |
| 91 | `arbeitnow` | Arbeitnow | productivity-jobs | `stable` | `json_endpoint` | `arbeitnow.jobs` | European and remote engineering job board JSON. |
| 92 | `yc_companies` | Y Combinator Companies | productivity-jobs | `experimental` | `xhr` | `yc_companies.directory` (planned) | ycombinator.com/companies Algolia XHR did not fire within 30s in headless check. |
| 93 | `wellfound` | Wellfound (AngelList) | productivity-jobs | `blocked` | `xhr` | `wellfound.jobs` (planned) | Protected by strict bot detection (DataDome); requires manual session. |
| 94 | `luma` | Lu.ma Tech Events | productivity-jobs | `stable` | `xhr` | `luma.events` | Developer meetups, hackathons, and AI events via XHR JSON. |
| 95 | `openmeteo` | Open-Meteo | data-science | `stable` | `json_endpoint` | `openmeteo.forecast` | Free weather forecast JSON for developer demos and pipelines. |
| 96 | `openstreetmap` | OpenStreetMap Nominatim | data-science | `stable` | `json_endpoint` | `openstreetmap.geocode` | Open geocoding and reverse-geocoding coordinates JSON. |
| 97 | `worldbank` | World Bank Open Data | data-science | `stable` | `json_endpoint` | `worldbank.indicator` | Macroeconomic time-series indicators across countries. |
| 98 | `coingecko` | CoinGecko | data-science | `stable` | `json_endpoint` | `coingecko.trending` | Trending crypto tokens, prices, and market cap ranks. |
| 99 | `sec_edgar` | SEC EDGAR | data-science | `blocked` | `json_endpoint` | `sec_edgar.search` (planned) | efts.sec.gov returned HTTP 403 (requires custom SEC User-Agent header). |
| 100 | `crossref` | Crossref | data-science | `stable` | `json_endpoint` | `crossref.works` | Scholarly DOI metadata, authors, publishers, and citation counts. |
| 101 | `pypistats` | PyPI Stats | package-registries | `blocked` | `json_endpoint` | `pypistats.recent` (planned) | pypistats.org returned HTTP 429 rate-limit block when probed. |
| 102 | `npm_downloads` | npm Downloads | package-registries | `stable` | `json_endpoint` | `npm_downloads.weekly` | Weekly npm package download counts JSON. |
| 103 | `arch_aur` | Arch Linux AUR | package-registries | `experimental` | `json_endpoint` | `arch_aur.search` (planned) | aur.archlinux.org/rpc/v5/search did not return inline JSON in browser load. |
| 104 | `clojars` | Clojars | package-registries | `experimental` | `json_endpoint` | `clojars.search` (planned) | clojars.org/api/v1/search triggers file download instead of inline JSON view. |
| 105 | `metacpan` | MetaCPAN | package-registries | `stable` | `json_endpoint` | `metacpan.search` | Perl CPAN release search JSON via MetaCPAN. |
| 106 | `deno_land` | Deno Apiland | package-registries | `experimental` | `json_endpoint` | `deno_land.search` (planned) | apiland.deno.dev failed DNS resolution (ERR_NAME_NOT_RESOLVED) when probed. |
| 107 | `dns_google` | Google DNS-over-HTTPS | cloud-devops | `stable` | `json_endpoint` | `dns_google.resolve` | DNS A-record resolution JSON via dns.google. |
| 108 | `rdap` | RDAP Domain Lookup | security-cve | `stable` | `json_endpoint` | `rdap.domain` | Domain registration RDAP JSON lookup. |
| 109 | `shodan_internetdb` | Shodan InternetDB | security-cve | `stable` | `json_endpoint` | `shodan_internetdb.host` | Open ports, hostnames, and CVEs for an IP via Shodan InternetDB. |
| 110 | `ipapi` | ipapi.co | cloud-devops | `blocked` | `json_endpoint` | `ipapi.lookup` (planned) | ipapi.co returned HTTP 403 block when probed. |
| 111 | `openlibrary` | Open Library | docs-reference | `stable` | `json_endpoint` | `openlibrary.search` | Open Library book search JSON. |
| 112 | `pubmed` | PubMed E-utilities | data-science | `stable` | `json_endpoint` | `pubmed.search` | PubMed biomedical literature search JSON. |
| 113 | `zenodo` | Zenodo | data-science | `stable` | `json_endpoint` | `zenodo.records` | Open science datasets and publications JSON on Zenodo. |
| 114 | `datadog_status` | Datadog Status | cloud-devops | `blocked` | `json_endpoint` | `datadog_status.summary` (planned) | status.datadoghq.com returned HTTP 403 block when probed. |
| 115 | `anthropic_status` | Anthropic Status | cloud-devops | `stable` | `json_endpoint` | `anthropic_status.summary` | Anthropic API and Claude operational status JSON. |
| 116 | `reddit_status` | Reddit Status | cloud-devops | `stable` | `json_endpoint` | `reddit_status.summary` | Reddit platform operational status JSON. |
| 117 | `atlassian_status` | Atlassian Status | cloud-devops | `stable` | `json_endpoint` | `atlassian_status.summary` | Atlassian Jira/Confluence/Bitbucket status JSON. |
| 118 | `discord_status` | Discord Status | cloud-devops | `stable` | `json_endpoint` | `discord_status.summary` | Discord API and gateway operational status JSON. |
| 119 | `stripe_status` | Stripe Status | cloud-devops | `stable` | `json_endpoint` | `stripe_status.current` | Stripe API and dashboard operational status JSON. |
| 120 | `repology` | Repology | package-registries | `stable` | `json_endpoint` | `repology.project` | Cross-distro package version tracking JSON on Repology. |

# Developer Target Catalog (240 Sites)

Generated from [`catalog/sites.yaml`](../catalog/sites.yaml). Total sites: **240** (`stable`: 186, `experimental`: 35, `candidate`: 1, `blocked`: 18).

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
| 86 | `techempower` | TechEmpower Benchmarks | docs-reference | `experimental` | `json_endpoint` | `techempower.results` | TechEmpower web framework benchmark Round 23 JSON results. |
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
| 121 | `jsdelivr` | jsDelivr | package-registries | `stable` | `json_endpoint` | `jsdelivr.npm` | jsDelivr npm package versions and tags JSON. |
| 122 | `cdnjs` | cdnjs | package-registries | `stable` | `json_endpoint` | `cdnjs.search` | cdnjs frontend library search JSON. |
| 123 | `bundlephobia` | Bundlephobia | package-registries | `stable` | `json_endpoint` | `bundlephobia.size` | npm package bundle size and gzip cost JSON. |
| 124 | `wordpress_plugins` | WordPress Plugins | package-registries | `stable` | `json_endpoint` | `wordpress_plugins.search` | WordPress.org plugin directory search JSON. |
| 125 | `wordpress_themes` | WordPress Themes | package-registries | `stable` | `json_endpoint` | `wordpress_themes.search` | WordPress.org theme directory search JSON. |
| 126 | `firefox_addons` | Firefox Add-ons (AMO) | package-registries | `stable` | `json_endpoint` | `firefox_addons.search` | Mozilla Add-ons directory search JSON. |
| 127 | `debian_sources` | Debian Sources | code-hosting | `stable` | `json_endpoint` | `debian_sources.search` | Debian source package search JSON. |
| 128 | `gitea` | Gitea.com | code-hosting | `blocked` | `json_endpoint` | `gitea.search` (planned) | Probe returned doc=429, blocked=True, cands=0. |
| 129 | `go_proxy` | Go Module Proxy | package-registries | `stable` | `json_endpoint` | `go_proxy.latest` | Latest version and timestamp for a Go module via proxy.golang.org. |
| 130 | `hackage` | Hackage | package-registries | `stable` | `json_endpoint` | `hackage.versions` | Haskell Hackage preferred package versions JSON. |
| 131 | `gcp_status` | Google Cloud Status | cloud-devops | `stable` | `json_endpoint` | `gcp_status.incidents` | Google Cloud Platform incident history JSON. |
| 132 | `supabase_status` | Supabase Status | cloud-devops | `stable` | `json_endpoint` | `supabase_status.summary` | Supabase platform operational status JSON. |
| 133 | `render_status` | Render Status | cloud-devops | `stable` | `json_endpoint` | `render_status.summary` | Render cloud platform operational status JSON. |
| 134 | `netlify_status` | Netlify Status | cloud-devops | `stable` | `json_endpoint` | `netlify_status.summary` | Netlify platform operational status JSON. |
| 135 | `sentry_status` | Sentry Status | cloud-devops | `experimental` | `json_endpoint` | `sentry_status.summary` (planned) | Probe returned doc=200, blocked=False, cands=0. |
| 136 | `slack_status` | Slack Status | cloud-devops | `stable` | `json_endpoint` | `slack_status.current` | Slack workspace and API current operational status JSON. |
| 137 | `shopify_status` | Shopify Status | cloud-devops | `stable` | `json_endpoint` | `shopify_status.summary` | Shopify platform operational status JSON. |
| 138 | `twilio_status` | Twilio Status | cloud-devops | `stable` | `json_endpoint` | `twilio_status.summary` | Twilio communications API operational status JSON. |
| 139 | `sendgrid_status` | SendGrid Status | cloud-devops | `stable` | `json_endpoint` | `sendgrid_status.summary` | Twilio SendGrid email API operational status JSON. |
| 140 | `mongodb_status` | MongoDB Atlas Status | cloud-devops | `stable` | `json_endpoint` | `mongodb_status.summary` | MongoDB Atlas operational status JSON. |
| 141 | `pagerduty_status` | PagerDuty Status | cloud-devops | `experimental` | `json_endpoint` | `pagerduty_status.summary` (planned) | Probe returned doc=404, blocked=False, cands=0. |
| 142 | `zoom_status` | Zoom Status | cloud-devops | `stable` | `json_endpoint` | `zoom_status.summary` | Zoom platform operational status JSON. |
| 143 | `heroku_status` | Heroku Status | cloud-devops | `stable` | `json_endpoint` | `heroku_status.current` | Heroku platform operational status JSON. |
| 144 | `digitalocean_status` | DigitalOcean Status | cloud-devops | `stable` | `json_endpoint` | `digitalocean_status.summary` | DigitalOcean cloud operational status JSON. |
| 145 | `hashicorp_status` | HashiCorp Status | cloud-devops | `stable` | `json_endpoint` | `hashicorp_status.summary` | HashiCorp Cloud and Terraform operational status JSON. |
| 146 | `circleci_status` | CircleCI Status | cloud-devops | `stable` | `json_endpoint` | `circleci_status.summary` | CircleCI build platform operational status JSON. |
| 147 | `postman_status` | Postman Status | cloud-devops | `stable` | `json_endpoint` | `postman_status.summary` | Postman API platform operational status JSON. |
| 148 | `grafana_status` | Grafana Cloud Status | cloud-devops | `stable` | `json_endpoint` | `grafana_status.summary` | Grafana Cloud operational status JSON. |
| 149 | `fly_status` | Fly.io Status | cloud-devops | `stable` | `json_endpoint` | `fly_status.summary` | Fly.io edge compute operational status JSON. |
| 150 | `launchdarkly_status` | LaunchDarkly Status | cloud-devops | `stable` | `json_endpoint` | `launchdarkly_status.summary` | LaunchDarkly feature management operational status JSON. |
| 151 | `frankfurter` | Frankfurter FX Rates | data-science | `stable` | `json_endpoint` | `frankfurter.rates` | ECB foreign exchange rates JSON via Frankfurter. |
| 152 | `restcountries` | REST Countries | data-science | `experimental` | `json_endpoint` | `restcountries.search` (planned) | restcountries.com/v3.1/name/india redirected to an error JSON payload (legacy.json); kept out of stable. |
| 153 | `openml` | OpenML | ai-ml | `experimental` | `json_endpoint` | `openml.datasets` (planned) | Probe returned doc=500, blocked=False, cands=0. |
| 154 | `inspirehep` | INSPIRE-HEP | data-science | `stable` | `json_endpoint` | `inspirehep.papers` | Physics and CS preprint literature search JSON. |
| 155 | `tvmaze` | TVmaze | data-science | `stable` | `json_endpoint` | `tvmaze.shows` | TV show search JSON for demo apps. |
| 156 | `pokeapi` | PokéAPI | data-science | `stable` | `json_endpoint` | `pokeapi.pokemon` | Pokémon REST JSON for developer demos and tests. |
| 157 | `spacex` | SpaceX API | data-science | `experimental` | `json_endpoint` | `spacex.latest` (planned) | Probe failed: probe failed for https://api.spacexdata.com/v5/launches/latest: Page.goto: Timeout 15000ms exceeded. |
| 158 | `openfda` | openFDA | data-science | `stable` | `json_endpoint` | `openfda.events` | FDA adverse drug event reports JSON. |
| 159 | `endoflife` | endoflife.date | cloud-devops | `stable` | `json_endpoint` | `endoflife.product` | Release and end-of-life dates JSON via endoflife.date. |
| 160 | `hashicorp_releases` | HashiCorp Releases | cloud-devops | `stable` | `json_endpoint` | `hashicorp_releases.list` | Official HashiCorp product release builds JSON. |
| 161 | `arin_rdap` | ARIN RDAP IP | security-cve | `stable` | `json_endpoint` | `arin_rdap.ip` | IP network registration RDAP JSON via ARIN. |
| 162 | `nodejs_dist` | Node.js Releases | package-registries | `stable` | `json_endpoint` | `nodejs_dist.releases` | Official Node.js release versions and LTS metadata JSON. |
| 163 | `microlink` | Microlink | apis-standards | `stable` | `json_endpoint` | `microlink.preview` | OpenGraph and link-preview metadata JSON for any URL. |
| 164 | `wayback` | Internet Archive Wayback | docs-reference | `stable` | `json_endpoint` | `wayback.available` | Check closest archived snapshot JSON in the Wayback Machine. |
| 165 | `nager_date` | Nager.Date Holidays | data-science | `stable` | `json_endpoint` | `nager_date.holidays` | Public holidays JSON by year and ISO country code. |
| 166 | `timeapi` | TimeAPI.io | data-science | `experimental` | `json_endpoint` | `timeapi.zone` (planned) | Probe returned doc=502, blocked=False, cands=0. |
| 167 | `exchangerate` | ExchangeRate API | data-science | `stable` | `json_endpoint` | `exchangerate.latest` | Live currency exchange rates JSON by base currency. |
| 168 | `coinbase` | Coinbase Exchange Rates | data-science | `stable` | `json_endpoint` | `coinbase.rates` | Fiat and crypto exchange rates JSON from Coinbase. |
| 169 | `binance` | Binance Ticker | data-science | `stable` | `json_endpoint` | `binance.price` | Spot crypto ticker price JSON from Binance. |
| 170 | `zippopotam` | Zippopotam.us | data-science | `stable` | `json_endpoint` | `zippopotam.lookup` | Postal/ZIP code to city, state, and lat/lon JSON. |
| 171 | `open_elevation` | Open-Elevation | data-science | `stable` | `json_endpoint` | `open_elevation.lookup` | Terrain elevation JSON for latitude/longitude coordinates. |
| 172 | `sunrise_sunset` | Sunrise-Sunset | data-science | `stable` | `json_endpoint` | `sunrise_sunset.times` | Sunrise, sunset, and solar noon UTC timestamps JSON. |
| 173 | `spdx` | SPDX License List | security-cve | `stable` | `json_endpoint` | `spdx.licenses` | Official SPDX open-source license identifiers and OSI status JSON. |
| 174 | `litellm` | LiteLLM Model Pricing | ai-ml | `experimental` | `json_endpoint` | `litellm.pricing` (planned) | Probe returned doc=200, blocked=False, cands=0. |
| 175 | `sigstore_rekor` | Sigstore Rekor | security-cve | `stable` | `json_endpoint` | `sigstore_rekor.log` | Sigstore Rekor transparency log tree size and root hash JSON. |
| 176 | `certspotter` | Cert Spotter | security-cve | `stable` | `json_endpoint` | `certspotter.issuances` | Certificate Transparency issuances JSON for a domain. |
| 177 | `ipify` | ipify | cloud-devops | `stable` | `json_endpoint` | `ipify.ipv4` | Public IPv4 address JSON for runtime network checks. |
| 178 | `ipwho` | ipwho.is | cloud-devops | `stable` | `json_endpoint` | `ipwho.lookup` | IP geolocation, ISP, and timezone metadata JSON. |
| 179 | `bgpview` | BGPView | cloud-devops | `experimental` | `json_endpoint` | `bgpview.ip` (planned) | Probe failed: probe failed for https://api.bgpview.io/ip/8.8.8.8: Page.goto: net::ERR_NAME_NOT_RESOLVED at https:/ |
| 180 | `ripe_stat` | RIPEstat | cloud-devops | `stable` | `json_endpoint` | `ripe_stat.prefix` | RIPE NCC BGP prefix and announcing ASN overview JSON. |
| 181 | `dns_quad9` | Quad9 DNS-over-HTTPS | cloud-devops | `experimental` | `json_endpoint` | `dns_quad9.resolve` (planned) | Probe failed: probe failed for https://dns.quad9.net:5053/dns-query?name=github.com&type=A: Page.goto: Timeout 150 |
| 182 | `httpbin` | httpbin | apis-standards | `stable` | `json_endpoint` | `httpbin.json` | Deterministic sample JSON fixture for HTTP client tests. |
| 183 | `postman_echo` | Postman Echo | apis-standards | `stable` | `json_endpoint` | `postman_echo.get` | HTTP GET echo JSON (args, headers, url) for integration tests. |
| 184 | `astro_docs` | Astro Docs | docs-reference | `stable` | `xhr` | `astro_docs.search` | Captures search modal XHR on Astro Docs. |
| 185 | `caddy_docs` | Caddy Docs | docs-reference | `stable` | `xhr` | `caddy_docs.search` | Captures search modal XHR on Caddy Docs. |
| 186 | `drizzle_docs` | Drizzle ORM Docs | docs-reference | `stable` | `xhr` | `drizzle_docs.search` | Captures search modal XHR on Drizzle ORM Docs. |
| 187 | `hono_docs` | Hono Docs | docs-reference | `stable` | `xhr` | `hono_docs.search` | Captures search modal XHR on Hono Docs. |
| 188 | `pnpm_docs` | pnpm Docs | docs-reference | `stable` | `xhr` | `pnpm_docs.search` | Captures search modal XHR on pnpm Docs. |
| 189 | `ray_docs` | Ray Docs | docs-reference | `stable` | `xhr` | `ray_docs.search` | Captures search modal XHR on Ray Docs. |
| 190 | `react_docs` | React Docs | docs-reference | `stable` | `xhr` | `react_docs.search` | Captures search modal XHR on React Docs. |
| 191 | `nextjs_docs` | Next.js Docs | docs-reference | `stable` | `xhr` | `nextjs_docs.search` | Captures search modal XHR on Next.js Docs. |
| 192 | `nuxt_docs` | Nuxt Docs | docs-reference | `stable` | `xhr` | `nuxt_docs.search` | Captures search modal XHR on Nuxt Docs. |
| 193 | `pinia_docs` | Pinia Docs | docs-reference | `stable` | `xhr` | `pinia_docs.search` | Captures search modal XHR on Pinia Docs. |
| 194 | `playwright_docs` | Playwright Docs | docs-reference | `stable` | `xhr` | `playwright_docs.search` | Captures search modal XHR on Playwright Docs. |
| 195 | `reactrouter_docs` | React Router Docs | docs-reference | `stable` | `xhr` | `reactrouter_docs.search` | Captures search modal XHR on React Router Docs. |
| 196 | `webpack_docs` | Webpack Docs | docs-reference | `stable` | `xhr` | `webpack_docs.search` | Captures search modal XHR on Webpack Docs. |
| 197 | `alignmentforum` | Alignment Forum | ai-ml | `stable` | `xhr` | `alignmentforum.feed` | AI alignment research posts via Alignment Forum GraphQL XHR. |
| 198 | `devdocs` | DevDocs.io | docs-reference | `stable` | `xhr` | `devdocs.index` | Load DevDocs.io documentation catalog via browser XHR. |
| 199 | `npmtrends` | npm trends | package-registries | `stable` | `xhr` | `npmtrends.compare` | Compare npm package download trends via npmtrends.com XHR. |
| 200 | `opencollective` | Open Collective | code-hosting | `stable` | `xhr` | `opencollective.search` | Search open-source collectives via Open Collective GraphQL XHR. |
| 201 | `alpine_docs` | Alpine.js Docs | docs-reference | `stable` | `xhr` | `alpine_docs.search` | Captures search modal XHR on Alpine.js Docs. |
| 202 | `angular_docs` | Angular Docs | docs-reference | `stable` | `xhr` | `angular_docs.search` | Captures search modal XHR on Angular Docs. |
| 203 | `babel_docs` | Babel Docs | docs-reference | `stable` | `xhr` | `babel_docs.search` | Captures search modal XHR on Babel Docs. |
| 204 | `capacitor_docs` | Capacitor Docs | docs-reference | `stable` | `xhr` | `capacitor_docs.search` | Captures search modal XHR on Capacitor Docs. |
| 205 | `helm_docs` | Helm Docs | docs-reference | `stable` | `xhr` | `helm_docs.search` | Captures search modal XHR on Helm Docs. |
| 206 | `ionic_docs` | Ionic Docs | docs-reference | `stable` | `xhr` | `ionic_docs.search` | Captures search modal XHR on Ionic Docs. |
| 207 | `jest_docs` | Jest Docs | docs-reference | `stable` | `xhr` | `jest_docs.search` | Captures search modal XHR on Jest Docs. |
| 208 | `llamaindex_docs` | LlamaIndex Docs | docs-reference | `stable` | `xhr` | `llamaindex_docs.search` | Captures search modal XHR on LlamaIndex Docs. |
| 209 | `neon_docs` | Neon Docs | docs-reference | `stable` | `xhr` | `neon_docs.search` | Captures search modal XHR on Neon Docs. |
| 210 | `nestjs_docs` | NestJS Docs | docs-reference | `stable` | `xhr` | `nestjs_docs.search` | Captures search modal XHR on NestJS Docs. |
| 211 | `posthog_docs` | PostHog Docs | docs-reference | `stable` | `xhr` | `posthog_docs.search` | Captures search modal XHR on PostHog Docs. |
| 212 | `preact_docs` | Preact Docs | docs-reference | `stable` | `xhr` | `preact_docs.search` | Captures search modal XHR on Preact Docs. |
| 213 | `qwik_docs` | Qwik Docs | docs-reference | `stable` | `xhr` | `qwik_docs.search` | Captures search modal XHR on Qwik Docs. |
| 214 | `rsbuild_docs` | Rsbuild Docs | docs-reference | `stable` | `xhr` | `rsbuild_docs.search` | Captures search modal XHR on Rsbuild Docs. |
| 215 | `strapi_docs` | Strapi Docs | docs-reference | `stable` | `xhr` | `strapi_docs.search` | Captures search modal XHR on Strapi Docs. |
| 216 | `tanstack_docs` | TanStack Docs | docs-reference | `stable` | `xhr` | `tanstack_docs.search` | Captures search modal XHR on TanStack Docs. |
| 217 | `temporal_docs` | Temporal Docs | docs-reference | `stable` | `xhr` | `temporal_docs.search` | Captures search modal XHR on Temporal Docs. |
| 218 | `upstash_docs` | Upstash Docs | docs-reference | `stable` | `xhr` | `upstash_docs.search` | Captures search modal XHR on Upstash Docs. |
| 219 | `vue_docs` | Vue.js Docs | docs-reference | `stable` | `xhr` | `vue_docs.search` | Captures search modal XHR on Vue.js Docs. |
| 220 | `cheerio_docs` | Cheerio Docs | docs-reference | `stable` | `xhr` | `cheerio_docs.search` | Captures search modal XHR on Cheerio Docs. |
| 221 | `formik_docs` | Formik Docs | docs-reference | `stable` | `xhr` | `formik_docs.search` | Captures search modal XHR on Formik Docs. |
| 222 | `mikro_orm_docs` | MikroORM Docs | docs-reference | `stable` | `xhr` | `mikro_orm_docs.search` | Captures search modal XHR on MikroORM Docs. |
| 223 | `puppeteer_docs` | Puppeteer Docs | docs-reference | `stable` | `xhr` | `puppeteer_docs.search` | Captures search modal XHR on Puppeteer Docs. |
| 224 | `react_hook_form_docs` | React Hook Form Docs | docs-reference | `stable` | `xhr` | `react_hook_form_docs.search` | Captures search modal XHR on React Hook Form Docs. |
| 225 | `rollup_docs` | Rollup Docs | docs-reference | `stable` | `xhr` | `rollup_docs.search` | Captures search modal XHR on Rollup Docs. |
| 226 | `sequelize_docs` | Sequelize Docs | docs-reference | `experimental` | `xhr` | `sequelize_docs.search` | Captures search modal XHR on Sequelize Docs. |
| 227 | `strawberry_docs` | Strawberry GraphQL Docs | docs-reference | `stable` | `xhr` | `strawberry_docs.search` | Captures search modal XHR on Strawberry GraphQL Docs. |
| 228 | `swr_docs` | SWR Docs | docs-reference | `stable` | `xhr` | `swr_docs.search` | Captures search modal XHR on SWR Docs. |
| 229 | `testing_library_docs` | Testing Library Docs | docs-reference | `stable` | `xhr` | `testing_library_docs.search` | Captures search modal XHR on Testing Library Docs. |
| 230 | `valibot_docs` | Valibot Docs | docs-reference | `stable` | `xhr` | `valibot_docs.search` | Captures search modal XHR on Valibot Docs. |
| 231 | `webdriverio_docs` | WebdriverIO Docs | docs-reference | `stable` | `xhr` | `webdriverio_docs.search` | Captures search modal XHR on WebdriverIO Docs. |
| 232 | `airbyte_docs` | Airbyte Docs | docs-reference | `stable` | `xhr` | `airbyte_docs.search` | Captures search modal XHR on Airbyte Docs. |
| 233 | `cert_manager_docs` | cert-manager Docs | docs-reference | `stable` | `xhr` | `cert_manager_docs.search` | Captures search modal XHR on cert-manager Docs. |
| 234 | `chroma_docs` | Chroma Docs | docs-reference | `stable` | `xhr` | `chroma_docs.search` | Captures search modal XHR on Chroma Docs. |
| 235 | `crossplane_docs` | Crossplane Docs | docs-reference | `stable` | `xhr` | `crossplane_docs.search` | Captures search modal XHR on Crossplane Docs. |
| 236 | `dagster_docs` | Dagster Docs | docs-reference | `stable` | `xhr` | `dagster_docs.search` | Captures search modal XHR on Dagster Docs. |
| 237 | `kong_docs` | Kong Docs | docs-reference | `stable` | `xhr` | `kong_docs.search` | Captures search modal XHR on Kong Docs. |
| 238 | `milvus_docs` | Milvus Docs | docs-reference | `stable` | `xhr` | `milvus_docs.search` | Captures search modal XHR on Milvus Docs. |
| 239 | `prefect_docs` | Prefect Docs | docs-reference | `stable` | `xhr` | `prefect_docs.search` | Captures search modal XHR on Prefect Docs. |
| 240 | `typesense_docs` | Typesense Docs | docs-reference | `stable` | `xhr` | `typesense_docs.search` | Captures search modal XHR on Typesense Docs. |

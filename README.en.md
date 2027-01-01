# Knowledge Hub · 知识中枢

**English** · [简体中文](README.md)

[![License: CC BY-NC 4.0](https://img.shields.io/badge/license-CC%20BY--NC%204.0-lightgrey.svg)](LICENSE)
[![Platforms](https://img.shields.io/badge/platforms-macOS%20%7C%20Linux%20%7C%20fnOS%20NAS-lightgrey)](#download--install)
[![Releases](https://img.shields.io/badge/releases-latest-green)](https://gitee.com/pcmsc/knowledge/releases)

> **A self-hosted knowledge hub — not another "document store".**
> It pulls everything you have ever written or collected — files on your disks, articles, chats with
> Doubao / WorkBuddy / DSH, external standards and regulations — into one library, classifies it
> automatically, and turns it into a citable evidence base that **any agent can write from**.
> Ask a question, get the original passage. Point it at a model endpoint, get a Word / PPT / Excel
> deliverable with numbered citations. Core knowledge data and retrieval stay local; model requests go
> only to the endpoint *you* configured. 2.0 keeps optional native LangBot Space / marketplace /
> telemetry integrations — disable them if you do not want those external connections.

`CC BY-NC 4.0 licensed (non-commercial use only)` · `macOS 13+` · `fnOS NAS` · `Linux` · `Windows: x64 source installer (Python 3.12 required; Windows 11 ARM64 + x64 emulation, Windows 11 Enterprise ARM64 client desktop 25H2 (Prism x64 emulation with AVX/AVX2) fresh-install/real-OCR/WebView2-desktop-shell tests and Windows Server 2022 x64 fresh-install/real-OCR/WebView2-desktop-shell/official-uninstaller (admin and temporary standard non-admin user, --remove-program)/ClamAV-scan tests; Windows 10 client and native x64 Windows 11 client desktop, commercial real-time antivirus and SmartScreen download reputation still unaccepted; on the same Windows 11 Enterprise ARM64 client desktop 25H2 image a Mark-of-the-Web (ZoneId=3) `.cmd` entry showed "Open File - Security Warning" (Unknown Publisher; Cancel left it unexecuted) and the official 32-bit embeddable Python 3.12.10 was rejected by the installer precheck (rc=1; 32-bit unsupported); its WebView2 desktop shell also passed (visible native window, 10 nav pages clicked, 0 console exceptions, single instance, WM_CLOSE stops all four services); a temporary standard non-admin user (kbci, is_admin=false) on the same image also passed a fresh install, real PaddleOCR, the four services and the real WebView2 desktop shell (visible native window, 10 nav pages clicked, 0 console exceptions, single instance, WM_CLOSE stops all four services), and the official uninstaller (--remove-program) stopped the four services, removed the login autostart entry and deleted the program directory after exit while keeping the knowledge root and its pointer (verified for both the administrator and the temporary standard non-admin user kbci), and the official 安装知识中枢.cmd / 启动知识中枢.cmd double-click entries passed end-to-end (py -3.12 branch: install rc=0, native window and four services up, WM_CLOSE stopped all four), and the PATH python fallback branch was verified in a follow-up run (administrator and temporary standard non-admin user kbci: install rc=0, native window and four services up, WM_CLOSE stopped all four in 10.5 s / 10.2 s respectively); Edge WebView2 desktop window added in 2.0.60)`

> **Current version: 2.1.0 (Personal Edition, 2026-12-29).** Document management has Articles / Folders / WPS Docs / External Collection (since 2.0.94 this read-only tab replaces Upload; it has four sub-tabs — Industry Standards / Academic Literature / Laws & Regulations / Technical Specifications — showing collected documents with counts and an in-page full-text/source view; the upload API and existing files remain; 2.0.95 compacts the four sub-tabs into one slim row joined to the parent External Collection tab; 2.0.96 replaces the sidebar Semantic Search entry with Upload Documents and merges search/Q&A into the Knowledge Graph page as a Graph / Semantic Search switch; 2.0.97 reworks the Knowledge Graph page: it draws a readable default subgraph of about 150 highest-degree nodes / 300 links (other nodes are reachable by search, neighbour clicks or “Show more”), fits the whole subgraph by default without auto-zooming into a local cluster, grades labels by zoom, and makes the right panel 272–336px wide with native readable type, showing only brief stats + legend + relation types by default and full node details after a click, without clipping; 2.0.98 makes the desktop embed cover-fit the content area, removing the top/bottom blank bands, clipped bottom Graph/Cruise controls and stacked left-column text, with the right panel sizing to its content and scrolling internally for details and the graph card using the full height on narrow windows); ingest progress and pause/resume/check-now, plus the document-directory manager, live under Settings → Data Directories. Collected external items now land directly in the document-library root folders `学术文献 / 技术规范 / 行业标准 / 法律法规 / 政策 / 制度` with clean file names (no `__hash` suffix); law-library items are split into Laws & Regulations / Policies / Rules by title, and the old layout is migrated without losing files; since 2.0.89 the migration runs automatically before the first collection and retags vector/knowledge-page/graph paths to the new locations. Conversation archives are organised and labelled per source app (看谱软件, 知识中枢, Apple Music, 文砚, …). Since 2.0.90 Doubao conversations go to `豆包/`, WorkBuddy conversations to `WorkBuddy/`, unidentified DSH sessions to `DSH/`; temp-directory sessions no longer create bogus app folders and the source line no longer repeats the app name. Since 2.0.91, Doubao/WorkBuddy archives still sitting in old year folders are moved into their app folders on re-organise, and bogus app labels written by 2.0.89 are cleared. Since 2.0.92, duplicate ledger copies of the same session are reduced to the canonical file, and emptied app/year folders are pruned. 2.0.93 fixes the dedupe: when a ledger row still points to a moved-away folder the existing canonical copy is reused, and duplicate on-disk copies of an active session are removed by the session id in their header. The 2.0.87 collection changes (no stale per-source cap, 24-hour default schedule, relevance filtering) remain in effect. 2.0.99 removes the duplicate new shell: the legacy shell is now the only UI (Writing, Overview, Upload, Documents, Wiki, Knowledge Graph, Conversations, Evaluation, Settings, Runtime Environment), with the 2.0.94–2.0.98 Document-management External Collection, Upload menu entry, Semantic Search merged under Knowledge Graph, and the new graph layout all folded into it. The standalone new-shell entry, sidebar, top bar and duplicate views are gone; the product core keeps only the embedded upload/docs/settings components. Starting with 2.1.0, foreign External Collection items show a Chinese title and Chinese paraphrase by default, and the document detail offers "Translate full text (bilingual)": the arXiv PDF is downloaded, segmented and translated in batches (references/acknowledgments/formula-only blocks are skipped, per-paper character cap, resumable after interruption; newly collected papers are queued automatically while the existing backlog is on demand). Semantic Search now also queries the four External Collection libraries, so Chinese queries can find English papers through their Chinese paraphrase/full-text chunks.
>
> 2.1.0 record: `docs/evidence/S-741-20261229/`; 2.0.99 record: `docs/evidence/S-740-20261229/`; 2.0.98 record: `docs/evidence/S-739-20261229/`; 2.0.97 record: `docs/evidence/S-738-20261229/`; 2.0.96 record: `docs/evidence/S-737-20261229/`; 2.0.94/2.0.95 record: `docs/evidence/S-736-20261229/`; 2.0.93 record: `docs/evidence/release-2.0.93-20261229/`; 2.0.92 record: `docs/evidence/release-2.0.92-20261229/`; 2.0.91 record: `docs/evidence/release-2.0.91-20261229/`; 2.0.90 record: `docs/evidence/release-2.0.90-20261229/`; 2.0.89 record: `docs/evidence/release-2.0.89-20261229/`; 2.0.87 record: CHANGELOG and `docs/evidence/release-2.0.87-20261229/`; 2.0.88 record in `docs/evidence/release-2.0.88-20261229/`; 2.0.86 in `docs/evidence/release-2.0.86-20261229/`; 2.0.85 in `docs/evidence/release-2.0.85-20261229/`; 2.0.84 record in `docs/evidence/release-2.0.84-20261229/`.

---

## The problem

Ten years of files, thousands of documents, tens of thousands of attachments, a pile of chat logs.
They share five traits:

| Problem | What it looks like |
|---|---|
| **Can't find it** | You remember *a file* said this — not its name, not the drive. Cloud drives only search filenames. |
| **Can't organise it** | `final`, `final2`, `really-final`; folders maintained by memory and willpower. |
| **Can't read it all** | A 60-page standard, and you need three clauses out of it. |
| **Can't use it** | Hand an LLM five files and it only ever sees those five — and makes up the rest. |
| **Scattered everywhere** | Files on disk, articles in Feishu, chats in Doubao and WorkBuddy — none searchable together. |

**Files accumulate; knowledge doesn't.** They stay at the "file" layer: uncategorised, unlinked, and
unable to write anything for you.

## What it aims to be

A *hub* — not a store. Six goals; the first three bring knowledge **in**, the last three put it to **work**:

| # | Goal | When it's done |
|---|---|---|
| 1 | **Ingest and auto-classify everything** | Drop in a directory: no folder naming, no renaming. Format detection, chunking, dedup, then topic clustering over the existing vectors. |
| 2 | **Make use of existing AI-conversation data** | Already-ingested Doubao, WorkBuddy and DSH sessions stay in the library and remain searchable/citable; the single legacy shell keeps a standalone Conversations page; legacy conversation sync is deferred. |
| 3 | **Extensible external knowledge sources** | The design supports scheduled standards / laws / literature / technical-spec collection alongside your own material; External Collection is available in the single legacy shell (`Documents → External Collection`, read-only four categories, plus the collection settings page); existing data is kept. |
| 4 | **Write from that knowledge — and revise** | Evidence is numbered `[1]..[n]` first, then written per document genre, every sentence cited. Point at `[3]` and it goes back to the source line. |
| 5 | **Materials in, deliverables out** | Drop files and ask for "a plan based on this". Your material outranks the library, and conflicts are stated explicitly. Export to Word / PPT / Excel / PDF. |
| 6 | **Callable by any agent (MCP / REST)** | WorkBuddy, DSH, Claude Desktop, Cursor, Dify, your own scripts — one MCP server and one REST API, one shared evidence base. |

## How it works

```
          Browser · macOS WKWebView · fnOS desktop entry
                              │
                 Mixed gateway :8765 (kb-next/gateway)
        ┌────────────────────┼─────────────────────────┐
   legacy Flask app       kb-next agent           search API :8766
   Overview/Search/Kpages  Writing/Graph/Docs      /api/search /api/get /api/stats
   ingest & knowledge jobs Settings/WPS/Classify   for MCP & scripts
        └────────────────────┼─────────────────────────┘
                             ▼
  data/ LanceDB · BM25 · knowledge pages · graph · product state
  sources/ originals (untouched)   models/ BGE-small-zh-v1.5 ONNX
```

**Ingest** — format sniffing by file header (not extension), parsing of PDF / DOCX / DOC / XLSX /
PPTX / WPS / MD / TXT / CSV / HTML, OCR queue for scans, 600-character chunks with 80-character
overlap, BGE-small-zh-v1.5 embeddings on CPU via ONNX Runtime, LanceDB + BM25 (jieba) indexes.
Cross-process file locks, atomic JSON writes, resumable runs, content-hash idempotency.

**Retrieval** — pronoun resolution over multi-turn chat → dual recall (vector top-2k + BM25 top-2k) →
RRF fusion (k=60, 0.6 / 0.4) → relevance floor (drop vector < 0.20 and BM25 < 8; if everything is
dropped, return *empty* rather than guessing) → LLM rerank keeping 8 of 14 → numbered evidence
`[1]..[n]` with source filename and matching passage.

**Distillation** — each document is compiled by the LLM into a knowledge page: one-sentence summary,
3–6 key points, tags, category. **Every point must carry a verbatim evidence snippet**; snippets are
normalised and compared against the original text and dropped when they don't match. If all points are
dropped, the page is not written — no page is better than an unsupported one.

**Writing 2.0** — describe the task and the system auto-routes **genre × domain × task** (1 writing pack,
0–1 domain pack, 1 task pack), then shows a confirmation card with rationale, confidence and source.
You can change the picks or select manually before confirming; the skill set is frozen afterwards.
The fixed multi-role pipeline still runs interview → plan + evidence → confirmation → draft →
structure review → fact review → revise/polish → final (at most two rounds) and exports docx / xlsx /
pptx / pdf. New, revise, review and polish tasks are supported; formal documents keep A1–A8.
Your own uploaded material wins over library evidence, and disagreements are surfaced.

## Writing 2.0: describe the task, get the skills

2.0 changes “pick a skill first” into “understand the request, auto-select, confirm, then write”.

- **Automatic routing** — from your request the router picks **1 writing pack + 0–1 domain pack + 1 task pack** (genre × domain × task). The confirmation card shows the Chinese reason, confidence and source (rule / model / fallback / user) for each pick.
- **Editable, then frozen** — before confirming you can change the picks in the card, or switch the input-bar skill control to **Manual multi-select** (1 + 1 + 1 at most). The set is frozen after confirmation. If text has already been drafted and you switch packs, the app asks whether to rewrite with the new pack or keep what is written; the old version is kept.
- **24 skill packs** — 13 writing/office, 6 task, 5 domain. All 22 previously available skills remain and the 13 legacy seed IDs still work. Four packs are new (fiction, poetry, power & energy expert, engineering & project management expert), and eight existing writing packs — including papers/research reports, technical specifications and technical documentation — now carry samples. See the [2.0 core skill list](kb-next/docs/技能包清单-2.0核心.md) (Chinese).
- **Four writing tasks** — new, revise, review and polish; review first returns findings and only revises after your confirmation. The review checklist combines the genre baseline with domain-specific items; missing tools or plugins produce actionable links instead of a false promise.
- **Less friction** — the pre-writing interview defaults to 1 round (max 3); the confirmation card and pre-writing assistant text are shorter. External/promotional introductions use five customer-facing sections (what it is, which problem it solves, what value it brings, how it works, how to start) with a clean Word layout; simple introductions take a fast path. Formal official documents keep A1–A8 unchanged.
- **External skills** — ask in chat for a skill by name, or search under **Settings → Plugins & Skills**. Candidates show source, licence, update date and description; nothing is installed until you confirm a candidate and its URL. Installation runs catalogue checks plus licence, script, credential, path and size checks. Untrusted packages are not auto-installed, scripts are not auto-run, Chinese renaming/aliases are supported, and an installed pack is visible without a restart.

## Screenshots

Real screenshots of **2.0.42** captured on 2026-12-26 against the local demo library (5 self-made sample documents and 4 days / 24 demo conversation messages) — not mockups. The full set is listed in the [2.0.42 gallery](docs/界面一览-2.0.42.md) (Chinese).

| View | |
|---|---|
| **Overview** — documents, graph nodes, edges, topic density, recent ingest | ![Overview](docs/screenshots/01-overview.jpg) |
| **Semantic search** — hybrid recall, source filename + score on every hit | ![Search](docs/screenshots/02-search.jpg) |
| **Documents · Articles** — search/filter, rename/move/delete, read-only originals | ![Documents](docs/screenshots/03-docs.jpg) |
| **Documents · Directories / Upload** — manage folders, choose upload target, upload files or whole folders, NAS sources | ![Directories](docs/screenshots/15-docs-directories.jpg) ![Upload](docs/screenshots/16-docs-upload.jpg) |
| **Documents · WPS Docs** — synced WPS documents, status, manual sync and settings/help shortcuts (visible only when WPS sync is enabled) | ![WPS Docs](docs/screenshots/37-docs-wps.jpg) |
| **Knowledge pages** — compiled pages with verbatim evidence | ![Knowledge pages](docs/screenshots/04-wiki.jpg) |
| **Knowledge graph · Overview / Graph / Docs / Chats** — light shell + dark canvas, directed relations, focus and filters, zoom/pan/pinch, auto-cruise, LOD and reduced-motion support | ![Universe](docs/screenshots/05-graph.jpg) ![Universe graph](docs/screenshots/06-universe-graph.jpg) |
| **Writing** — 2.0 request understanding, skill confirmation card, interview, review and document deliverables | ![Agent](docs/screenshots/07-agent.jpg) ![Skill picker](docs/screenshots/14-skill-picker.jpg) |
| **Settings** — 14 sections: 7 knowledge/source sections plus the Writing group (models, chat assistant, channels, workflow/roles, plugins & skills, policy) and About | ![Settings](docs/screenshots/08-settings.jpg) |

## Knowledge sources

| Source | How it gets in | Status |
|---|---|---|
| Local files / folders | Drag into *Documents → Upload*, or add a NAS directory source from the same page | ✅ |
| Your own articles | Same pipeline: Word / Markdown / TXT / PDF / PPT / Excel / WPS / HTML | ✅ |
| Doubao chats | Existing archives remain in the library and searchable; the legacy *Conversation sync* entry is deferred in 2.0 | Existing data kept; sync deferred |
| WorkBuddy / companion agents | Existing on-disk sessions and attachments remain in the library; legacy conversation sync is deferred | Existing data kept; sync deferred |
| DSH / agent sessions | Existing sessions remain searchable; legacy conversation sync is deferred | Existing data kept; sync deferred |
| WPS cloud docs | Configure `kdocs-cli` and authorize once; background incremental text sync to `WPSDCS`, then review it under **Documents → WPS Docs** | ✅ (local authorization required) |
| Bot channels | WeChat bot login plus the native LangBot adapter catalogue (QQ, WeCom, DingTalk, Lark, Slack, Discord, Telegram, LINE, …); for bot messaging only, it does not read personal WeChat history | ✅ (platform credentials required for real traffic) |

**WPS cloud-doc workflow.** Install or point the app at `kdocs-cli`, open *Settings → WPS Sync*, authorize once (credentials stay on this machine), and leave scheduled sync enabled (5–1440 minutes; default 10). Sync uses ID/version/mtime/size incrementally, keeps cloud folder hierarchy, and pulls retrievable text only — standalone images/archives are skipped and inline images are omitted. Once enabled, *Documents → WPS Docs* lists only synced documents under `sources/workdocs/WPSDCS`, with search, ingest status, manual sync and shortcuts to sync settings/help. Synced text goes through the same ingest, retrieval, knowledge-page and graph pipeline. Personal WPS docs have no change push, so sync is periodic; remote deletion is recorded and never deletes local or cloud files. Failures back off and retry, preserve the old copy on transient/empty results, truncate long Chinese names by UTF-8 bytes, and avoid duplicate copies on retry.

## Download & install

**→ [Download page](docs/下载.md)** (Chinese) — one place per platform, newest build first. Only the current release is kept; older installers are removed.

Mirrors (same builds): [GitHub releases](https://github.com/ningxialaofnag/knowledge/releases/latest) ·
[Gitee releases](https://gitee.com/pcmsc/knowledge/releases)

| Platform | Package | Download |
|---|---|---|
| **fnOS NAS (x86_64)** | `kb-agent_<version>_all.fpk` (~83 MB) | **[Latest release](https://github.com/ningxialaofnag/knowledge/releases/latest)** · Install `nodejs_v22` from the App Center first · [guide (zh)](docs/安装-飞牛NAS.md) |
| **macOS 13+** (Apple Silicon / Intel) | `KnowledgeHub-<version>-macOS.dmg` (~56 MB) | **[Latest release](https://github.com/ningxialaofnag/knowledge/releases/latest)** · Double-click installer, native WKWebView app · [guide (zh)](docs/安装-macOS.md) |
| **Linux** (Debian / Ubuntu / openSUSE) | Docker or source | [deploy/README.md](deploy/README.md) |
| **Windows 10 / 11** | `知识中枢-<version>-Windows-x64.zip` | Requires 64-bit Python 3.12 and the VC++ runtime; install/upgrade/uninstall were tested on Windows 11 ARM64 + x64 emulation, and 2.0.72 fresh install plus real OCR passed on Windows Server 2022 x64 for both an admin and a standard user, the x64 WebView2 desktop shell passed (window, 10 nav pages, single instance, WM_CLOSE stops four services), the official uninstaller (--remove-program) passed for both the admin and a temporary standard non-admin user (rc=0, four services stopped, login autostart removed, program directory deleted, knowledge root and its pointer kept), and a ClamAV third-party engine scan of the official ZIP and extracted files found 0 infected; on a GitHub-hosted Windows 11 Enterprise ARM64 client desktop (25H2, Prism x64 emulation, AVX/AVX2) fresh install plus real OCR, the four services and the real WebView2 desktop shell passed (visible native window, 10 nav pages clicked, 0 console exceptions, single instance, WM_CLOSE stops all four services), and a temporary standard non-admin user (kbci, is_admin=false) on the same image passed a fresh install, real PaddleOCR, the four services and the real WebView2 desktop shell (visible native window, 10 nav pages clicked, 0 console exceptions, single instance, WM_CLOSE stops all four services); the official uninstaller (--remove-program) on the same image stopped the four services, removed the login autostart entry and deleted the program directory after exit while keeping the knowledge root, its files and its pointer (verified for both the administrator and the temporary standard non-admin user kbci), and the official 安装知识中枢.cmd / 启动知识中枢.cmd double-click entries passed end-to-end (py -3.12 branch: install rc=0, native window and four services up, WM_CLOSE stopped all four), and the PATH python fallback branch was verified in a follow-up run (administrator and temporary standard non-admin user kbci: install rc=0, native window and four services up, WM_CLOSE stopped all four in 10.5 s / 10.2 s respectively); on the same client-desktop image, Mark-of-the-Web (ZoneId=3) `.cmd` entry points showed "Open File - Security Warning" (Unknown Publisher; Cancel left them unexecuted) and the installer rejected the official 32-bit embeddable Python 3.12.10 (rc=1); Windows 10 client desktops, native x64 Windows 11 client desktops, commercial real-time antivirus and SmartScreen download reputation are not yet accepted; 2.0.60 adds an Edge WebView2 desktop window · [install guide](docs/安装-Windows.md) |

The table carries no version numbers on purpose: **version numbers expire, links do not.** The version in an
asset name is just that package's own name — the top entry on the releases page is the newest build.

### Quick start (macOS)

1. Mount the DMG and open **知识中枢 安装器** (allow it once in *Privacy & Security* if Gatekeeper blocks it).
2. Review the six-item checklist: environment → Python 3.12 → venv → old-site + agent dependencies → embedding model → program; click **一键全部安装** for missing items or install step by step. Existing runtimes are reused.
3. Click **下一步：配置** and configure two things: **model service** (OpenAI-compatible endpoint + key + model name,
   must pass *Test connection* before it saves) and **source directories**.
4. Saving starts background ingest and opens the native app window.

### Quick start (fnOS NAS)

App Center → *Manual install* → pick the `.fpk` → wait for *Started* → open
`http://<nas-address>:8765/` → configure the same two things.

### Minimal requirements (measured, not estimated)

| Item | Requirement |
|---|---|
| CPU | 2 cores, **no GPU needed** (i3-N305 class is fine) |
| RAM | 8 GB (4 GB is tight); main service ~2.4 GB at 148k chunks |
| Disk | ~1 GB program + ~1 GB models + index (3.2 GB at 113k chunks) |
| Concurrency | **single instance** — LanceDB file locks and in-process BM25; do not run multiple workers |

### From source

```bash
git clone https://gitee.com/pcmsc/knowledge.git
cd knowledge
python3.12 -m venv venv
./venv/bin/pip install -r deploy/requirements-server.txt
# put the BGE-small-zh model under models/ (layout: deploy/README.md)
cp deploy/.env.example .env
./start.sh    # web :8765 + API :8766
```

## Use it from other agents

MCP (stdio) — any MCP-capable client:

```json
{
  "mcpServers": {
    "knowledge-hub": {
      "command": "/path/to/knowledge/venv/bin/python",
      "args": ["/path/to/knowledge/mcp_kb_server.py"],
      "env": { "KB_API_URL": "http://127.0.0.1:8766" }
    }
  }
}
```

| MCP tool | Purpose |
|---|---|
| `kb_search` | Retrieve passages with source and relevance |
| `kb_get` | Fetch a full document by source |
| `kb_stats` | Library size and health |

REST, if you prefer:

| Endpoint | Purpose |
|---|---|
| `GET /api/search?q=...&k=5` | Passages + source + score |
| `GET /api/get?source=...` | Full text of one source |
| `GET /api/stats` | Size and health |

2.0 also keeps LangBot's native MCP server (`/mcp`, with six read-only knowledge-base tools added in 1.6.0), 40+ `/api/v1` control groups and `/llms.txt`; `/admin` redirects to the product Settings page. The bundled RAG remains replaced by Knowledge Hub.

## Measured scale

Sizes are live per installation — see **Overview** or `/api/stats`. The 2.0.42 screenshots were
captured on 2026-12-26 against the local demo library: **5 documents / 3 knowledge pages /
5 chunks / 96 graph nodes / 185 relations / 4 conversation days (24 messages)**. No production data is copied
into the public repo or screenshots.

## Privacy

- **Documents**: `sources/` — untouched, unrenamed, unmoved;
- **Indexes**: `data/` — vector store, knowledge pages, graph, caches;
- **Models**: `models/` — BGE-small-zh-v1.5 ONNX, CPU only;
- **LLM**: only the snippets retrieved for *your* question are sent to the endpoint *you* configured.

Knowledge Hub itself requires no account. The restored optional LangBot Space / marketplace / telemetry
modules follow LangBot's configuration and may connect to external services; disable them when not needed.
Deleting the directory does not revoke external platform authorizations or erase remote records.
For an offline-oriented setup, disable those external integrations and point the model endpoint at
local Ollama (`http://127.0.0.1:11434/v1`).
Searching for external skills sends a query to an online search service and may inspect the candidate
repository (e.g. GitHub) for licence and update facts.

## Tech stack

| Layer | Choice |
|---|---|
| Services | mixed gateway (:8765) + legacy Flask knowledge app + `kb-next` LangBot-based agent + search API (:8766) |
| Vector search | LanceDB (embedded, no DB server) |
| Keyword search | BM25 (`rank-bm25` + jieba), RRF-fused with vectors |
| Embeddings | BGE-small-zh-v1.5, ONNX Runtime, local CPU |
| Rerank | LLM ranking of candidates (can be disabled) |
| Knowledge pages | LLM compilation + verbatim evidence validation |
| Graph | Four views (Overview / Graph / Docs / Chats), directed relations, focus + filters, zoom/pan/pinch, auto-cruise, LOD and reduced-motion support |
| Writing routing & skills | 24 packs (13 writing/office, 6 task, 5 domain); rule + model routing for 1 writing + 0–1 domain + 1 task, frozen after confirmation; budgeted multi-skill injection; external skill search, user-confirmed URL install and catalogue checks |
| LLM | Any OpenAI-compatible endpoint (DeepSeek, Qwen, Kimi, Zhipu, Ollama) |
| Frontend | Build-free 2.0 user shell in `kb-next` (Writing/Overview/Search/Documents/Knowledge Pages/Graph/Evaluation/Settings) plus legacy knowledge APIs, served same-origin through the gateway |
| Charts | Hand-written WebGL + force-graph |
| Documents | python-docx / openpyxl / python-pptx / mammoth, LibreOffice fallback |

## Known limitations

- **No auth**: run it on localhost or a LAN only; put a reverse proxy with authentication in front if
  you expose it (see [SECURITY.md](SECURITY.md)).
- **Knowledge pages are model-written**: evidence guarantees the sentence exists in the source, not that
  it is the most important one. Go back to the original for authoritative wording.
- **Not every document has a page**: compilation is a background queue; RAG retrieval works regardless.
- Single instance, single machine; not tested for multi-writer concurrency.
- Retrieval quality depends on the local embedding model; changing models requires reindexing.
- `.pptx` files with under ~30 characters of body text are skipped as parse failures (known bug).
- Text PDFs only; scans go through the OCR queue (Apple Vision on macOS, PaddleOCR on Linux).
- **Personal Edition, not enterprise**: single user and single instance; no multi-tenancy, RBAC or cluster. The 2.0.99 user shell is the single legacy shell: Writing, Overview, Upload, Documents, Wiki, Knowledge Graph (with the Knowledge Graph / Semantic Search sub-tabs), Conversations, Evaluation, Settings, Runtime Environment; Documents has Articles / Folders / WPS Docs / External Collection.
- **Acceptance boundary**: 2.0.0 passed engineering acceptance, but this Mac did not perform real WPS cloud sync, real model drafting, real external-channel inbound/reply, or Space/marketplace transaction acceptance. Those need your own component, model endpoint or platform credentials.
- **Skill packs are data, not commands**: external skills pass catalogue checks (licence, scripts, credentials, path, size); scripts are never auto-run and untrusted packages are never auto-installed. Check the source and licence yourself; an installed pack can be removed.

## Status

**macOS and fnOS NAS packages ship and are in daily use here** — see [CHANGELOG](CHANGELOG.md) for versions.
APIs and data structures may still change; don't treat them as a stable protocol.

2.0.17 (Personal Edition) includes the 2.0.16 in-app Doubao sign-in and sync (S-609) and fixes a cancel-login race where an in-flight poll could overwrite the idle state: sign in inside Knowledge Hub, choose the Conversations archive or a local folder (including removable disks), and choose manual, interval or daily sync. It no longer depends on a desktop Doubao client or a Downloads daemon; an unavailable destination fails the run while keeping exported files. 2.0.15 fixed S-605–S-608 (external working-directory validation, Doubao real-time export recognition, throttled settings audit, corrected manual). Engineering tests are not personal sign-off, and do not cover the pending shell consolidation, Windows, real external-service acceptance, or a real phone scan confirmation. 2.0.16 is the Personal Edition, not an enterprise multi-tenant edition.

## License & contact

[CC BY-NC 4.0](LICENSE). Free to download, study, learn, modify and share for non-commercial purposes; any commercial use — including sale, paid services, commercial training, advertising monetisation, embedding in commercial products, or use of modified, derivative or repackaged versions for commercial purposes or for-profit enterprise projects — is prohibited. Without the author's written permission, the project or its modified versions may not be used for any commercial purpose, nor may anyone profit directly or indirectly from the project or its derivative works. Attribution to the original author and this licence notice must be retained when using and redistributing. Third-party notices in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Author: **Fang Zhining (方志宁)** · WeChat `fangzn600795` · [pcmsc@qq.com](mailto:pcmsc@qq.com)

Issues and ideas: [Gitee repository](https://gitee.com/pcmsc/knowledge/issues) or GitHub issues.
Paid setup / customisation / enterprise deployment is available — email for details.

If this saves you time, a star is worth more than a coffee.

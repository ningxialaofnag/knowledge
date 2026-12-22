# Knowledge Hub · 知识中枢

**English** · [简体中文](README.md)

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Platforms](https://img.shields.io/badge/platforms-macOS%20%7C%20Linux%20%7C%20fnOS%20NAS-lightgrey)](#download--install)
[![Releases](https://img.shields.io/badge/releases-latest-green)](https://gitee.com/pcmsc/knowledge/releases)

> **A self-hosted knowledge hub — not another "document store".**
> It pulls everything you have ever written or collected — files on your disks, articles, chats with
> Doubao / WorkBuddy / DSH, external standards and regulations — into one library, classifies it
> automatically, and turns it into a citable evidence base that **any agent can write from**.
> Ask a question, get the original passage. Point it at a model endpoint, get a Word / PPT / Excel
> deliverable with numbered citations. Core knowledge data and retrieval stay local; model requests go
> only to the endpoint *you* configured. 1.6.2 keeps optional native LangBot Space / marketplace /
> telemetry integrations — disable them if you do not want those external connections.

`MIT licensed` · `macOS 13+` · `fnOS NAS` · `Linux` · `Windows: in progress`

> **Current public release: 1.6.2 (2026-12-23).** This release closes the full B-01–B-29 audit and completes the WPS cloud-doc workflow: a dedicated **WPS Docs** tab under Documents, safer incremental sync (directory-listing failures no longer imply remote deletion, transient failures do not create duplicates or overwrite good copies, long Chinese names are byte-truncated) and a new **Classification** settings page (fast clustering or AI-assisted naming, editable draft, apply, rollback and health check). It also brings the document list to full viewport height, a fixed frame across all four graph views, a rearranged graph info/control column, a rebalanced overview first screen, and clearer sidebar primary/selected states. See the [complete 1.6.2 screenshot gallery](docs/界面一览-1.6.2.md) (Chinese).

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
| 2 | **Bring AI conversations in too** | Doubao exports, WorkBuddy/DSH sessions land in *Conversations*, archived by day, searchable, citable. |
| 3 | **Pull external sources on a schedule** | Standards / laws / academic literature / technical specs: crawled, parsed, indexed alongside your own material. |
| 4 | **Write from that knowledge — and revise** | Evidence is numbered `[1]..[n]` first, then written per document genre, every sentence cited. Point at `[3]` and it goes back to the source line. |
| 5 | **Materials in, deliverables out** | Drop files and ask for "a plan based on this". Your material outranks the library, and conflicts are stated explicitly. Export to Word / PPT / Excel / PDF. |
| 6 | **Callable by any agent (MCP / REST)** | WorkBuddy, DSH, Claude Desktop, Cursor, Dify, your own scripts — one MCP server and one REST API, one shared evidence base. |

## How it works

```
            Browser: Overview · Wiki · Graph · Writing Agent · Documents
                                    │
      ┌─────────────────────────────┴──────────────────────────────┐
      │  Flask :8765               FastAPI :8766                   │
      │  pages · search · Q&A · graph     /api/* for other programs │
      └─────────────────────────────┬──────────────────────────────┘
                                    │
      ┌─────────────────────────────┴──────────────────────────────┐
      │  Retrieval  vector (LanceDB) + BM25 → RRF → LLM rerank      │
      │  Distill    LLM compiles knowledge pages (verbatim checks)  │
      │  Generate   any OpenAI-compatible model (local Ollama OK)   │
      └─────────────────────────────┬──────────────────────────────┘
                                    │
      ┌─────────────────────────────┴──────────────────────────────┐
      │  Index   data/lancedb · data/bm25_fast                      │
      │          · data/knowledge_pages · graph JSON                │
      │  Originals  sources/  (your files — untouched, unrenamed)   │
      └─────────────────────────────┬──────────────────────────────┘
                                    ▲
   background ingest: collect → parse → chunk → embed → index (resumable)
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

**Writing** — retrieve, list numbered evidence, then write per genre (notice / plan / minutes / report /
briefing), export docx / xlsx / pptx / pdf to the directory you choose. Your own uploaded material wins
over library evidence, and disagreements are surfaced instead of smoothed over.

## Screenshots

Real screenshots of **1.6.2** captured on 2026-12-23 against the local demo library (5 test documents, 20 demo messages) — not mockups. All 36 current screenshots are listed in the [1.6.2 gallery](docs/界面一览-1.6.2.md).

| View | |
|---|---|
| **Overview** — documents, graph nodes, edges, topic density, recent ingest | ![Overview](docs/screenshots/01-overview.jpg) |
| **Quick jump (Ctrl/⌘+K)** — jump to a page, or search the whole library | ![Quick jump](docs/screenshots/14-quickjump.jpg) |
| **Semantic search** — hybrid recall, source filename + score on every hit | ![Search](docs/screenshots/02-search.jpg) |
| **Documents · Articles** — search/filter, rename/move/delete, read-only originals | ![Documents](docs/screenshots/03-docs.jpg) |
| **Documents · Directories / Upload** — manage folders, choose upload target, upload files or whole folders, NAS sources | ![Directories](docs/screenshots/15-docs-directories.jpg) ![Upload](docs/screenshots/16-docs-upload.jpg) |
| **Documents · WPS Docs** — synced WPS documents, status, manual sync and settings/help shortcuts (visible only when WPS sync is enabled) | ![WPS Docs](docs/screenshots/37-docs-wps.jpg) |
| **Wiki** — knowledge pages with verbatim evidence | ![Wiki](docs/screenshots/04-wiki.jpg) |
| **Knowledge graph · Overview / Graph / Docs / Chats** — light shell + dark canvas, directed relations, focus and filters, zoom/pan/pinch, auto-cruise, LOD and reduced-motion support | ![Universe](docs/screenshots/05-graph.jpg) ![Universe graph](docs/screenshots/06-universe-graph.jpg) |
| **Writing agent** — requirement interview, parallel planning, confirmation-gated drafting, review and document deliverables | ![Agent](docs/screenshots/07-agent.jpg) |
| **Settings** — 16 main-shell sections including WPS sync, models, channels, workflow/roles, skills and policy; the new settings shell also has Classification | ![Settings](docs/screenshots/08-settings.jpg) |

## Knowledge sources

| Source | How it gets in | Status |
|---|---|---|
| Local files / folders | Drag into *Documents*, or configure multiple source roots (first writable, rest read-only) | ✅ |
| Your own articles | Same pipeline: Word / Markdown / TXT / PDF / PPT / Excel / WPS / HTML | ✅ |
| Doubao chats | Export Markdown → *Conversation sync* in Settings (idempotent) | ✅ |
| WorkBuddy / companion agents | Sessions and generated files are picked up automatically | ✅ |
| DSH / agent sessions | Synced over the message bus | ✅ |
| WPS cloud docs | Configure `kdocs-cli` and authorize once; background incremental text sync to `WPSDCS`, then review it under **Documents → WPS Docs** | ✅ (local authorization required) |
| Messaging channels | WeChat QR login plus the native LangBot adapter catalogue (QQ, WeCom, DingTalk, Lark, Slack, Discord, Telegram, LINE, …) | ✅ (platform credentials required for real traffic) |

**WPS cloud-doc workflow.** Install or point the app at `kdocs-cli`, open *Settings → WPS Sync*, authorize once (credentials stay on this machine), and leave scheduled sync enabled (5–1440 minutes; default 10). Sync uses ID/version/mtime/size incrementally, keeps cloud folder hierarchy, and pulls retrievable text only — standalone images/archives are skipped and inline images are omitted. Once enabled, *Documents → WPS Docs* lists only synced documents under `sources/workdocs/WPSDCS`, with search, ingest status, manual sync and shortcuts to sync settings/help. Synced text goes through the same ingest, retrieval, knowledge-page and graph pipeline. Personal WPS docs have no change push, so sync is periodic; remote deletion is recorded and never deletes local or cloud files. Failures back off and retry, preserve the old copy on transient/empty results, truncate long Chinese names by UTF-8 bytes, and avoid duplicate copies on retry.

## Download & install

**→ [Download page](docs/下载.md)** (Chinese) — one place per platform, newest build first. Only the current release is kept; older installers are removed.

Mirrors (same builds): [GitHub releases](https://github.com/ningxialaofnag/knowledge/releases/latest) ·
[Gitee releases](https://gitee.com/pcmsc/knowledge/releases)

| Platform | Package | Download |
|---|---|---|
| **fnOS NAS (x86_64)** | `kb-agent_<version>_all.fpk` (~91 MB) | **[Latest release](https://github.com/ningxialaofnag/knowledge/releases/latest)** · Install `nodejs_v22` from the App Center first · [guide (zh)](docs/安装-飞牛NAS.md) |
| **macOS 13+** (Apple Silicon / Intel) | `KnowledgeHub-<version>-macOS.dmg` (~59 MB) | **[Latest release](https://github.com/ningxialaofnag/knowledge/releases/latest)** · Double-click installer, native WKWebView app · [guide (zh)](docs/安装-macOS.md) |
| **Linux** (Debian / Ubuntu / openSUSE) | Docker or source | [deploy/README.md](deploy/README.md) |
| **Windows 10 / 11** | — | 🚧 in progress |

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

1.6.2 also keeps LangBot's native MCP server (`/mcp`, with six read-only knowledge-base tools added in 1.6.0), 40+ `/api/v1` control groups and `/llms.txt`; `/admin` redirects to the product Settings page. The bundled RAG remains replaced by Knowledge Hub.

## Measured scale

Sizes are live per installation — see **Overview** or `/api/stats`. The 1.6.2 screenshots were
captured on 2026-12-23 against the local demo library: **5 documents / 5 knowledge pages /
23 chunks / 11 graph nodes / 10 relations / 20 demo messages**. No production data is copied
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
| LLM | Any OpenAI-compatible endpoint (DeepSeek, Qwen, Kimi, Zhipu, Ollama) |
| Frontend | Build-free legacy SPA + kb-next writing/settings/docs/graph shell, served same-origin through the gateway |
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

## Status

**macOS and fnOS NAS packages ship and are in daily use here** — see [CHANGELOG](CHANGELOG.md) for versions.
APIs and data structures may still change; don't treat them as a stable protocol.

## License & contact

[MIT](LICENSE). Third-party notices in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Author: **Fang Zhining (方志宁)** · WeChat `fangzn600795` · [pcmsc@qq.com](mailto:pcmsc@qq.com)

Issues and ideas: [Gitee repository](https://gitee.com/pcmsc/knowledge/issues) or GitHub issues.
Paid setup / customisation / enterprise deployment is available — email for details.

If this saves you time, a star is worth more than a coffee.

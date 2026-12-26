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
> only to the endpoint *you* configured. 2.0 keeps optional native LangBot Space / marketplace /
> telemetry integrations — disable them if you do not want those external connections.

`MIT licensed` · `macOS 13+` · `fnOS NAS` · `Linux` · `Windows: in progress`

> **Current version: 2.0.50 (Personal Edition, 2026-12-27).** 2.0.50 adds a Windows local service controller and self-update restart entry (S-661, code-level): `windows/kbctl.py` manages the four local services, and the updater calls it instead of bash on Windows; there is still no Windows installer, desktop shell, wizard, or hardware acceptance, so A-10 remains open. 2.0.49 fixes Windows Box native path checks, detached background launches and stability sampling (S-657–S-659), and restores the full check.sh lint gate (S-660); Windows hardware and installer remain unverified (A-10 open). 2.0.48 adds Windows nightly compilation without an upload signal (S-656): while the night switch is enabled, the window is active and backlog exists, the app watcher writes a schedule marker and runs the Python worker; it does not auto-start during the day or when the switch is off. Windows hardware/installers remain unverified; A-10 stays open. 2.0.47 fixes automatic compilation after upload on Windows (S-653): the in-app watcher consumes the upload marker and runs night_worker.py with the current Python interpreter instead of /bin/bash; it honors the schedule window, enable switch and batch size, and keeps the marker when no progress is made. Windows hardware/installers remain unverified; A-10 stays open. 2.0.46 fixes Windows default text encoding (S-646) and cross-drive path display/status fallbacks (S-647 code-level; A-10 remains open). 2.0.45 fixes the in-progress compile total growing with compiled (S-655): night_worker now decrements backlog as each document succeeds or is dropped. 2.0.44 fixes the macOS auto-compile chain after upload (S-648), the false 100% compile progress (S-641), duplicate files stuck as pending (S-642), and Windows import/liveness/gateway/OCR/path blockers (S-639/S-640/S-643–S-645/S-649–S-654). History: 2.0.43 fixes the `gen_kpages` candidate filter (S-632, low): a 0-byte `0000test.txt` sorted first, consumed one `limit` slot and failed into the retry cap; `knot.py` now skips files where `getsize == 0` (or stat fails), matching `fast_compile.candidates()`. It also fixes a writing-UI docs contract test that still pointed at the pre-A-14 gallery filename (S-637, low, test). 2.0.42 fixes a zombie-PID gate (S-634): `api_run_task` spawned tasks with `subprocess.Popen` and never called `wait()`, so a finished task became a `<defunct>` zombie; `os.kill(pid, 0)` still succeeds for a zombie, so the second "Compile documents" click got 409 "task compile_docs is running (PID ...)" until the app restarted. `_pid_alive()` now calls kill(0) and then `waitpid(WNOHANG)` to reap finished children and report them as stopped; `api_run_task`, `/api/task_status` and `/api/settings/status` share it. 2.0.41 completes the nebula cache fix (S-633 follow-up): the gateway route on 8765 is served by the kb-next `nebula_data` copy (not the legacy root copy), whose cache still waited for the 180 s TTL; it now uses the same `_graph_key()`/`_stale(age)` file-key check, and the 10 s window in `legacy_graph.get_graph()` also invalidates on graph.json mtime/size. 2.0.40 fixes two problems surfaced by a real compile on 2.0.39: (1) OOXML candidates produced no text (S-631) because the runtime does not ship `markitdown` while `fast_compile.read_text` relied on it alone, so 186 of the remaining 228 docx/xlsx/pptx candidates failed with "content too short"; it now uses `doc_pipeline.convert_to_md(..., allow_ocr=False)`, which falls back to reading OOXML parts directly. (2) After a compile subprocess wrote `graph.json`, the nebula view could keep showing the old graph for up to 180 seconds (S-633) because `invalidate()` only clears the writer process cache; the cached payload now compares the file mtime/size and refreshes in the background. 2.0.39 fixes `fast_compile.py::candidates()`, which always returned an empty list because document selection and `out.append(p)` were mistakenly indented inside `except OSError: continue`. As a result "Compile documents / Update knowledge base" reported started but sent zero documents to the model, so knowledge pages stayed at 0 and the graph had 0 nodes/edges. The candidate loop is restored; a unit test covers empty files, already compiled files, three failed attempts, unsupported extensions and size ordering. Read-only production check after the fix: 229 candidate documents. 2.0.38 fixes the inner square still visible in the desktop WKWebView: 2.0.37 passed in Chromium, but the user's WKWebView had cached the legacy response for `a11y.css?v=20261226a` from 2.0.36 and did not request it again after the 2.0.37 upgrade. Now all six stylesheets in `writing.html` use the new `?v=20261226b` query, and the page includes an inline fallback that removes the inner textarea outline so only the rounded `#box` focus ring remains even if the external a11y CSS is still stale. A new `stale-a11y` regression deliberately serves the legacy 2087-byte a11y CSS to prove the fallback. 2.0.37 fixes the static stylesheet routing for `/writing`: 2.0.36 updated kb-next's `a11y.css`, but the gateway still sent `/static/ui-v2/a11y.css` and three other styling files to the legacy station, so the production page was unchanged. All six stylesheets referenced by `/writing` now come from kb-next, with a gateway regression that fails if any writing stylesheet is not routed. Together with 2.0.36, the composer keeps only the rounded card's blue focus ring instead of a square outline inside a rounded box. 2.0.36 fixes the double focus outline in the smart-writing composer: the rounded composer already shows a blue focus ring, but the global accessibility stylesheet also drew a square 2px outline around the inner textarea. The inner outline is removed; the rounded focus ring remains visible. 2.0.35 fixes strict macOS installer signing (S-628): the DMG payload no longer contains the dangling `docs/shots` development screenshot link, the build rejects any dangling payload link, and `codesign --verify --strict` is checked both after signing and after mounting the DMG. 2.0.34 fixes upgrade logs and the legacy API PID still being written into the program directory `logs/` (S-616 residue): the stdout/stderr of the updater subprocess started by `update_engine` and the log reads/writes in `self_update` now follow the knowledge-root log directory, so `logs/update.log` is no longer recreated there. 2.0.33 fixes desktop-shell self-upgrade (S-627): the prebuilt universal `mac/KBShell` now travels with the source archive; archive updates validate the Mach-O, back up the old shell, atomically replace the launcher executable inside `~/Applications/知识中枢.app`, and refresh Info.plist/icon; failures restore the old shell and old version, and a previously signed bundle is re-signed ad-hoc and verified at the end. Machines upgrading from the old 2.0.32 updater are reconciled by the new release at startup, so the next reopening of the app runs the new shell. API PID also follows the knowledge-root log directory.2.0.32 adds an organized-library browser and controls (S-626 / audit A-20): open it from the **Organized library** card under Settings → Data folders or from the **Organized library: browse / retry / reclassify** button on the Document management page. Filter by state, fixed category or keyword; retry one or all pending items; manually assign ordinary documents to one of the nine fixed categories and undo step by step; name collisions receive a `(2)` suffix without overwriting, originals stay untouched, and conversation copies are still renamed under Conversations. 2.0.31 adds whole-root relocation (S-625): Settings → Data folders → Knowledge storage root → **Move to a new disk/folder**. The app checks that the target is an empty folder with enough free space, pauses writers (including background extraction), copies all knowledge files, verifies every regular file with SHA-256, rewrites known root paths inside configuration/state files, atomically switches the storage pointer and restarts the services; the page briefly disconnects and reconnects by itself. The old root is kept intact. A failed copy leaves the old root active; a failed first start on the new root rolls the pointer back and restores services. While relocation is running, kbctl refuses external start/restart/ingest. 2.0.30 fixes one remaining duplicate after 2.0.27 had already given the legacy message its local origin: the backfill now deduplicates all messages that carry an origin by `(session, seq, origin_id)` before handling origin-less legacy messages, removing only extra copies; the rules version is raised so upgraded installations rerun once. 2.0.29 added a rules-version gate to legacy-source backfill: installations that already ran the 2.0.27 backfill will still rerun once under the 2.0.28 deduplication and stale-organized-copy cleanup rules after upgrade, even when the source mapping signature is unchanged; later runs are skipped. 2.0.28 fixed a duplicate that could appear after a legacy WorkBuddy-exported message was given its local source: messages are deduplicated by `(session, seq, target source)`, keeping all unique messages and removing only the superseded legacy copy, including its stale organized Markdown copy; originals are untouched. 2.0.27 fixed a 2.0.26 issue where legacy WorkBuddy-exported messages could remain labelled “history” and appear as a second card beside the same conversation from the local client: legacy messages that uniquely map to a selected current data root now get their source; ambiguous same-prefix sessions from two computers are not guessed. 2.0.26 added source labels, custom display names and notes for synced conversations (S-622): conversations from multiple WorkBuddy / DSH sources (including a NAS or another computer) show which computer/source they came from, can be renamed or annotated from the conversation page, and keep that label across incremental syncs. The organized Markdown copies follow the custom name without changing original files or remote data. 2.0.25 added a unified knowledge storage root (choose the root before models; all knowledge data follows it), organize-on-ingest (9 fixed top-level types + year), copy-only migration that keeps old data, a knowledge-file allowlist, WorkBuddy local profile selection, and cross-device sources (mounted folder or read-only SSH pull). 2.0.25 fixes narrow-screen overflow on the settings page and rewrites legacy absolute config paths after migration. 2.0.23 adds in-app real-time WorkBuddy sync (S-618): while Knowledge Hub is running, a lightweight in-process watcher checks `projects/*.jsonl` for both the older `~/.workbuddy` and the Mac WorkBuddy AI data root `~/.workbuddy-ai`; after changes settle for 1.5 s it runs a WorkBuddy-only incremental export and ingest, so new messages normally appear under **Conversations** within seconds. It stops with the app and does not add a service or port. 2.0.22 renamed the WeChat section to **Bot channels** and states that WeChat login is only for bot messaging; it never reads, exports or syncs personal WeChat chat history. 2.0.21 fixed a desktop-shell crash after a successful Doubao official web login (S-615): the embedded web window is now hidden and retained, the WKUserContentController injection is removed, and the shell no longer closes the page or process from the login callback. The real Doubao login (saved nickname 老方) and first sync of 18 conversations / 13,005 messages / 40 Markdown files (56.1 s) succeeded. 2.0.20 fixed the Doubao 2046 security-verification loop (S-614) and added an in-app official web login; 2.0.19 clarified the WorkBuddy boundary (S-612); 2.0.18 fixed Doubao mobile QR confirmation (S-610) and removed the misleading WeChat-channel-as-chat-sync guidance (S-611). 2.0.17 added **in-app Doubao sign-in and sync** (S-609). The default entry is still the legacy single-page shell alongside the product shell; legacy collection/history/upload entries are pending a user decision.
>
> 2.0.50 engineering evidence: 9 new S-661 regressions (including a real start → healthy → stop run with four fake local services and the Windows restart entry), `tests.test_self_update` 5 passed, and the full gate **1543+180 passed** (68s / 0.85GB); still code-level/simulated verification with no real Windows run. 2.0.49 engineering evidence: S-657 3 + S-658 4 + S-659 2 new regressions passed; full gate **1534+180 passed** (61.9s+2.1s / 0.66GB); simulated code-level verification only, no real Windows run yet. S-660 fixes an existing S-653 test import order so full check.sh passes. 2.0.48 engineering evidence: 4 new S-656 regressions went from 4 failed on the old code to 4 passed; 21 adjacent Windows regressions passed; full gate **1525+180 passed** (66.3s+2.1s / 0.81GB); simulated code-level verification only, no real Windows run yet. 2.0.47 engineering evidence: 5 new S-653 regressions went from 5 failed on the old code to 5 passed; full gate **1521+180 passed** (64s / 0.81GB); simulated code-level verification only, no real Windows run yet. 2.0.46 engineering evidence: S-646 (2 tests) and S-647 (4 tests) went from red to green; full gate **1516+180 passed** (71s/0.82GB); evidence in docs/evidence/audit-20261227/. 2.0.45 engineering evidence: while auto-compiling, compiled+backlog stays stable; see docs/evidence/release-2.0.45-20261227/. 2.0.44 engineering evidence: 18 new regression tests; full gate **1510+180 passed** (64s); Windows no-fcntl import probe 7 modules OK; read-only production probe compile 7/229=3.06% and pending 2→0; evidence in docs/evidence/audit-20261227/. 2.0.43 engineering evidence: the new S-632 test `test_knot_zero_byte_candidates.py` failed before (1 failed: the zero-byte file entered the candidate list) and passes after (1 passed); `test_writing_ui_alignment.py` now reads the latest `docs/界面一览-*.md` gallery, with 3 targeted tests passing; full `kb-next/scripts/check.sh` **1495+180 passed** (83 s / 0.79 GB); release/upgrade records in `docs/evidence/release-2.0.43-20261226/`. 2.0.42 engineering evidence: `test_task_pid_alive_zombie.py` failed before (2 failed) and passes after (3 passed); full gate 1494+180 passed (65 s / 0.78 GB); release/upgrade records in `docs/evidence/release-2.0.42-20261226/`. 2.0.41 engineering evidence: `test_nebula_cache_kbnext.py` failed before (2 failed) and passes after (2 passed); on 2.0.40 a real compile of 3 documents (including an xlsx) succeeded — 38 nodes / 87 edges — but 8765 meta still waited 180 s; root cause in `docs/evidence/compile-real-20261226/post-2.0.40-probe.txt`; release/upgrade in `docs/evidence/release-2.0.41-20261226/`. 2.0.40 engineering evidence: `test_fast_compile_readtext.py` and `test_nebula_cache_graph_change.py` went from 4 failed to 4 passed; full gate 1489+180 passed; real compile output and release/upgrade records are in `docs/evidence/compile-real-20261226/` and `docs/evidence/release-2.0.40-20261226/`. 2.0.39 engineering evidence: `test_fast_compile_candidates.py` failed before the fix (empty candidate list) and passes after; read-only production root scan reports 229 candidates; release and upgrade records are in `docs/evidence/release-2.0.39-20261226/`. 2.0.38 engineering evidence: the `stale-a11y` legacy-cache regression failed on 2.0.37 with `outline=solid/2px` and should pass on the 2.0.38 package; release and upgrade records are in `docs/evidence/release-2.0.38-20261226/`. 2.0.37 engineering evidence: the gateway test parses every stylesheet in `writing.html` (1 failed before the routing fix, 1 passed after); production `check_writing_composer.py` 10/10 PASS; release and upgrade records are in `docs/evidence/release-2.0.37-20261226/`. 2.0.36 engineering evidence: the focus regression in `check_writing_composer.py` (2 failed before the fix; post-release result in `docs/evidence/release-2.0.36-20261226/`); the `kb-next/scripts/check.sh` run and release/local-upgrade records are in `docs/evidence/release-2.0.36-20261226/`. 2.0.35 engineering evidence: new `test_dmg_build_contract.py` **3/0**; the `kb-next/scripts/check.sh` run and release/local-upgrade records are in `docs/evidence/release-2.0.35-20261226/`. 2.0.34 engineering evidence: `tests/test_archive_update.py` **24/0**, `test_update_engine.py` 11/0, `test_storage_root.py` 40/0, `test_release_integrity.sh` 22/0; `kb-next/scripts/check.sh` **1479 + 180 passed**; release and local-upgrade records are in `docs/evidence/release-2.0.34-20261226/`. 2.0.33 engineering evidence: `tests/test_archive_update.py` **23/0**, `test_update_engine.py` 10/0, `test_storage_root.py` 40/0, `test_release_integrity.sh` 22/0; `kb-next/scripts/check.sh` **1479 + 180 passed**; release and local-upgrade records are in `docs/evidence/release-2.0.33-20261226/`. 2.0.32 engineering evidence: `tests/test_organizer_manage.py` **35/0**, `test_organizer.py` 28/0, `test_conv_labels.py` 50/0, `test_storage_root.py` 39/0, `test_storage_migrate.py` 26/0; `kb-next/scripts/check.sh` **1479 + 180 passed**; isolated settings UI audit 6 profiles **FAIL:0**; release and local-upgrade records are in `docs/evidence/release-2.0.32-20261226/`. 2.0.31 engineering evidence: `test_storage_relocate.py` **37/0**, `test_storage_relocate_e2e.py` **11/0**, `test_storage_relocate_kbctl.py` **3/0**; existing `test_storage_root.py` 39/0 and `test_storage_migrate.py` 26/0; release and local-upgrade records are in `docs/evidence/release-2.0.31-20261226/`. 2.0.30 engineering evidence: `tests/test_conv_labels.py` **50/0** (duplicates that already carry the same origin are removed too); release and local-upgrade records are in `docs/evidence/release-2.0.30-20261226/`. 2.0.29 engineering evidence: `tests/test_conv_labels.py` **50/0** (including the backfill rules-version gate, legacy-source deduplication and superseded organized-copy cleanup); release and local-upgrade records are in `docs/evidence/release-2.0.29-20261226/`. 2.0.28 engineering evidence: `tests/test_conv_labels.py` **50/0**; release and local-upgrade records are in `docs/evidence/release-2.0.28-20261226/`. 2.0.27 engineering evidence: `tests/test_conv_labels.py` **47/0** (two WorkBuddy sources, two DSH sources, duplicate names, repeat sync, legacy-source backfill, organized copies, originals unchanged); release and local-upgrade records are in `docs/evidence/release-2.0.27-20261226/`. 2.0.26 engineering evidence: `kb-next/scripts/check.sh` **1479 + 180 passed**; `tests/test_conv_labels.py` 44/0; release and local-upgrade records are in `docs/evidence/release-2.0.26-20261226/`. 2.0.25 evidence: new storage-root/migration/organizer/WorkBuddy-selection/cross-device regressions 39+26+28+8+15 passed, see `docs/evidence/s616-s617-20261226/IMPLEMENTATION-20261226.md`; real local migration and real NAS cross-device checks are pending release. 2.0.23 engineering evidence: `kb-next/scripts/check.sh` **1479 + 180 passed**; `tests/test_wb_live_sync.py` **15/0**, `tests/test_conv_sync_simplify.py` 35/0 and the existing conversation regressions pass; an isolated end-to-end watcher run (real subprocess, no model load) exported the initial and appended messages within one second, recorded in `docs/evidence/release-2.0.23-20261226/`. Dual-mirror release and local upgrade records are in the same directory. Real-time WorkBuddy sync runs only while the app is running, reads only this computer's local records and does not use private APIs or bring in other computers or mobile cloud tasks. Real WPS, model drafting and external-channel flows were not re-accepted this round. This is engineering verification, not personal sign-off by the user. Personal Edition, not an enterprise multi-tenant edition.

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
| 2 | **Make use of existing AI-conversation data** | Already-ingested Doubao, WorkBuddy and DSH sessions stay in the library and remain searchable/citable; the 2.0 shell no longer has a standalone Conversations page and legacy conversation sync is deferred. |
| 3 | **Extensible external knowledge sources** | The design supports scheduled standards / laws / literature / technical-spec collection alongside your own material; **2.0 defers external collection**, keeps existing data, and does not mount the collection entry point. |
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
- **Personal Edition, not enterprise**: single user and single instance; no multi-tenancy, RBAC or cluster. The 2.0 user shell has 8 pages (Writing, Overview, Semantic Search, Documents, Knowledge Pages, Knowledge Graph, Evaluation, Settings); the old quick-jump, standalone Conversations page and Runtime Environment page are gone; external collection and legacy conversation sync are deferred, with existing data kept.
- **Acceptance boundary**: 2.0.0 passed engineering acceptance, but this Mac did not perform real WPS cloud sync, real model drafting, real external-channel inbound/reply, or Space/marketplace transaction acceptance. Those need your own component, model endpoint or platform credentials.
- **Skill packs are data, not commands**: external skills pass catalogue checks (licence, scripts, credentials, path, size); scripts are never auto-run and untrusted packages are never auto-installed. Check the source and licence yourself; an installed pack can be removed.

## Status

**macOS and fnOS NAS packages ship and are in daily use here** — see [CHANGELOG](CHANGELOG.md) for versions.
APIs and data structures may still change; don't treat them as a stable protocol.

2.0.17 (Personal Edition) includes the 2.0.16 in-app Doubao sign-in and sync (S-609) and fixes a cancel-login race where an in-flight poll could overwrite the idle state: sign in inside Knowledge Hub, choose the Conversations archive or a local folder (including removable disks), and choose manual, interval or daily sync. It no longer depends on a desktop Doubao client or a Downloads daemon; an unavailable destination fails the run while keeping exported files. 2.0.15 fixed S-605–S-608 (external working-directory validation, Doubao real-time export recognition, throttled settings audit, corrected manual). Engineering tests are not personal sign-off, and do not cover the pending shell consolidation, Windows, real external-service acceptance, or a real phone scan confirmation. 2.0.16 is the Personal Edition, not an enterprise multi-tenant edition.

## License & contact

[MIT](LICENSE). Third-party notices in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Author: **Fang Zhining (方志宁)** · WeChat `fangzn600795` · [pcmsc@qq.com](mailto:pcmsc@qq.com)

Issues and ideas: [Gitee repository](https://gitee.com/pcmsc/knowledge/issues) or GitHub issues.
Paid setup / customisation / enterprise deployment is available — email for details.

If this saves you time, a star is worth more than a coffee.

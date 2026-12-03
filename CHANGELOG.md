# Changelog

[English](CHANGELOG.md) | [繁體中文](CHANGELOG.zh-TW.md)

All notable changes to the DocGraphical project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.3.0] - 2026-12-03

### Changed
- **Electron now a pure browser on :5003**: `DEFAULT_PORT` 5002→5003 and the
  embedded Python backend is no longer spawned, so a single browser server
  (:5003) serves both the Electron window and browsers. Removes the second
  process that previously raced on the shared workspace manifest.

### Added
- **Workspace-isolated MCP + catalog APIs**: every MCP content tool (`toc`, `section`, `search`, `graph`, `index`) now takes a `workspace` + `repo` target and is validated server-side — paths outside the selected repo are refused (symlink-safe realpath containment), and a repo in another workspace is unreachable.
  - New discovery tools: `docgraphical_workspaces` (the only cross-workspace surface — coordinates and counts, never content) and `docgraphical_repo_info` (a repo's file list + heading outlines).
  - New HTTP endpoints: `GET /api/catalog` (cross-workspace discovery) and `GET /api/repo/info` (workspace-scoped file listing).
  - Agent onboarding: lock a single workspace per server via env `DOCGRAPHICAL_ACTIVE_WORKSPACE` (then callers may omit `workspace`); errors list valid candidates so an agent self-corrects in one round-trip.
  - Global/cross-workspace search removed: scope is always one repo.

## [3.2.0] - 2026-12-02

### Added
- **Self-Update Check (opencode-style)**:
  - On boot the UI compares the local version against the latest GitHub Release tag (`GET /api/update/check`, 6-hour cache, best-effort, works offline).
  - When a newer tag exists, a dismissible banner offers one-click update: source checkouts fast-forward via `git pull --ff-only` on a clean tree only (`POST /api/update/perform`, refuses on dirty trees); packaged installs get the release download link instead.
  - Pure stdlib implementation, identical behaviour on Linux / macOS / Windows.

## [3.1.0] - 2026-11-26

### Added
- **Per-Tab Workspace Independence**:
  - Each browser tab now keeps its own active workspace (`sessionStorage` + `X-Workspace-Id` header injected on every `/api` call); switching workspaces in one tab no longer flips other tabs.
  - Request-scoped workspace resolution (`get_request_workspace_id()`) drives roots config, graph, prompts, and settings reads; the server-global manifest `active` is only the default for brand-new tabs. Checkbox selection is also scoped per workspace.
- **Excluded-Directories Management**:
  - New `GET /api/paths/excluded` and `POST /api/paths/forget` endpoints; the repository manager now renders an excluded-directories section below the repo table with one-click **Restore** (re-add) and **Remove** (forget) actions.
- **In-Document Find Bar (Ctrl/Cmd+F)**:
  - Floating find bar docked inside the Markdown reader with live highlight, match counter (`n / total`), Enter/Shift+Enter navigation, and Esc to close — required for Electron, which has no native find UI.

### Fixed
- **Workspace create/delete buttons dead**: `promptCreateWorkspace` / `confirmDeleteWorkspace` called undefined `openCyberPrompt` / `openCyberConfirm`; now call the existing `showCyberPrompt` / `showCyberConfirm` with matching signatures.
- **Duplicate `cyber-prompt-modal`**: removed the second copy with colliding element IDs.
- **`/api/graph` HTTP 500 from schemaless SQLite files**: 0-byte / half-written DBs left by crashed indexing runs no longer poison merged reads — the resolver prefers DBs containing the core schema (`nodes`, `edges`, `files`), and reads return empty ("unindexed") instead of 500 (`fetch_graph_data`, `get_concepts_tree`, `lint_repository` hardened).
- **`DOC_CATALOG.md` stuck at "pending" on fresh repos**: catalog compilation now performs a full parse (file node + heading nodes, concepts still excluded) instead of a files-row-only upsert.
- **Port-pinned config bypassed workspaces** (`app.py -p 5003` + `DOCGRAPHICAL_CONFIG`): requests carrying a workspace id now resolve to that workspace, and `save_config` mirrors `load_config` so workspace writes no longer leak into the port file.
- **LLM settings page always visible**: `#stg-page-llm { display: flex !important; }` overrode tab switching; the `!important` on `display` is removed.
- Scan input no longer cleared after a successful add.

### Changed
- LLM provider settings stay port-global (shared across workspaces on the same port), as before.

---

## [3.0.6] - 2026-11-10

### Added & Improved
- **Multi-Repository Concept Scope & Global Matching**:
  - Added an interactive concept repository scope selector to the Ingest panel, supporting single repository, custom subset selection, or global multi-repo matching.
  - Dynamically triggers real-time official concept matching on selection change, with full English, Traditional Chinese, and Japanese i18n support.
- **Ingest Save & Lock Safeguard**:
  - Once document summaries are written and indexed into the knowledge base, the concept repository selector, concept pills, and filename input are locked with disabled states (`cursor: not-allowed`) to prevent accidental overwrites while clearly showcasing established wiki links.
- **Robust SSE Streaming & Multi-Repo Exploration**:
  - Implemented SSE streaming endpoints (`/api/crawl/refresh/stream` and `/api/concepts/scan/recount-one/stream`) for real-time progress visualization and cancelability.
  - Enhanced Vine crawling and Prospect recounting pipelines to seamlessly aggregate across registered repositories.

---

## [3.0.5] - 2026-11-06

### Added & Improved
- **Prospect Pipeline Upgraded to Hierarchical AST Section Mining**:
  - Expanded candidate discovery beyond root markdown files (`md`) to full AST headings (`md` level 0 -> `h1` level 1 -> `h2` level 2 -> subheadings).
  - **Hierarchical Priority Sorting & Capped Quota**: Discovered candidate sections are sorted strictly by `md -> h1 -> h2` hierarchy and capped at a maximum of 20 items.
  - **Surgical Unlink & Windows Drive Letter Normalization**: Unlinking a document cleanly removes all child `heading::` edge links in SQLite graph and ensures immediate cache-busting and drawer count synchronization; fixed Windows drive letter path resolution (`D:repo` -> `D:/repo`).

---

## [3.0.4] - 2026-11-03

### Added
- **Complete Workspace Context Isolation (Prompts & Settings Integration)**:
  - Upgraded workspaces to dedicated profile directories (`~/.docgraphical/workspaces/<id>/`).
  - **Prompt Templates per Workspace**: System prompt templates for concept scans, crawling, and multimodal ingest (`prompts.json`) are now isolated per workspace, enabling distinct AI personalities and workflows per domain.
  - **LLM Providers & Active Model per Workspace**: Provider credentials and default models (`llm.json`) now automatically follow the active workspace with seamless global fallback and automatic inheritance upon creation.
  - **Image Filter Ingest Thresholds per Workspace**: Geometric and entropy filter presets (`image_settings.json`) now adapt to each workspace's technical documentation requirements.
  - **Live Dynamic Re-render**: Switching workspaces instantly reloads the Prompt Manager, LLM provider dialog, and image settings panels without requiring a browser refresh.

---

## [3.0.3] - 2026-11-03

### Added
- **Multi-Workspace Management Suite (CLI & Web UI)**:
  - Added full workspace management lifecycle (`create`, `rename`, `switch`, `delete`, `list`) with semantic ID mapping and per-workspace isolated configuration profiles.
  - Pixel-perfect vertical and horizontal alignment for top bar Workspace capsule selector with sleek glassmorphism dropdown and divider separator.
  - In-place interactive workspace renaming with instant UI synchronization and hotkey support (`Enter` / `Esc`).
  - Added CLI subcommand `docgraph workspace <list|create|rename|switch|delete>` and server startup argument `-w/--workspace`.
  - Comprehensive unit test coverage for workspaces CRUD operations.

---

## [3.0.2] - 2026-11-02

### Added
- **Gamified Onboarding Guidance System**:
  - Highlights Settings tabs and Browse button with pulsing red exclamation badges when no repositories exist, providing clear hover tooltips.
  - Highlights LLM Providers tab with an alert badge when no default model is configured.
  - Displays a pulsing badge on the settings gear button summarizing all missing configuration steps.
  - Marks empty/catalog-only repos in the Explorer tree with a `⚠️ Needs Ingest` action button, and tracks empty repo counts on the activity drawer badge.
- **KaTeX Mathematical Formula Rendering**:
  - Native KaTeX rendering for block formulas `$$...$$` and inline formulas `$...$`.
  - Built-in KaTeX formatting guidelines in Prompt Manager.

### Fixed & Improved
- **Comprehensive Trilingual Support (i18n)**: All badges, drawers, file pickers, image settings, and linting tools fully support Traditional Chinese (`zh`), English (`en`), and Japanese (`ja`).
- **Filesystem Traversal Deadlock Protection**: Prevents drive roots (`C:\`, `D:\`) from being scanned as single repos; excludes deep system folders and enforces a 10-level directory depth limit.
- **Empty State Toast Debouncing**: Eliminates flickering toast popups on clean empty instances.

---

## [3.0.1] - 2026-10-30

### Added
- **Omni-Channel Ingest**: One-click Web Crawling that strips ads/scripts and formats clean Markdown notes; Hybrid Multimodal Summarization combining text/clipboard documents with diagrams and screenshots, embedding relative image links directly into summaries.
- **Knowledge Topology Compound Ingest**: Secondary pass during document ingestion that extracts matching concepts and mines candidate terms for human review via interactive pills.
- **Knowledge Library Linting & Governance**: Dedicated governance drawer providing a comprehensive 5-dimension health audit (orphans, broken links, circular references, empty sections, unindexed concepts) and 0–100 score with one-click navigation.
- **Image & Attachment Alt-Text Indexing**: Full-text `search_doc` penetrates `![Alt](Path)` image tags and filenames; the MCP chat loop automatically inspects active document attachments.

### Changed
- Refined 3D graph concept capsule border width (0.2 fine line) for enhanced visual clarity.
- Updated Explorer tree body and prompt manager cards to a sleek slate white-gray (`#262c36`).
- Hardened Vine Crawling to strictly enforce human-review gates and prevent background auto-commit.

---

## [3.0.0] - 2026-10-26

### Added
- **AI conversational knowledge retrieval**: floating chat panel answering through DocGraphical's own MCP tools (`docgraphical_search`, `docgraphical_toc`, `docgraphical_section`, `docgraphical_graph`) — every answer assembled from verbatim slices, no embeddings.
- **Streaming tool loop**: `POST /api/chat` emits SSE events (`tool_call`, `tool_result`, `delta`, `citation`, `done`, `error`), bounded to five tool rounds per turn.
- **Grounded citations**: `[[file#heading]]` anchors in answers become click targets that open the exact section in the viewer and locate it on the 3D map.
- **Context-aware, read-only retrieval**: the open document travels with the conversation; tools can only read, never write to the library.
- **Prompt manager**: drawer panel for all six LLM prompts (concept scan, vine seed/file/finish, ingest text/vision) with category tabs, live search, default-template preview, and safe reset; custom prompts persist in `~/.docgraphical/prompts.json`.
- **OS locale auto-detection**: Traditional Chinese / English / Japanese detected from the system on first launch, persisted in localStorage.
- **CI and tag-driven releases**: `.github/workflows/ci.yml` gates lint + `pytest` + frontend syntax checks; `.github/workflows/release.yml` builds the distribution and publishes the GitHub Release with notes extracted from this file.

### Changed
- All version strings (`package.json`, `pyproject.toml`, both `__init__.py`, frontend asset tag) unified on the 3.x line.
- README (EN / zh-TW) now documents the AI conversation panel, the prompt manager, and the release pipeline; roadmap phases 2 and 3 marked done.

### Fixed
- Directory browse dialog hang on disconnected Windows network drives (logical drive bitmask enumeration instead of the slow drive-type query).
- Non-destructive repository exclusion from the monitoring list.

## [1.7.0] - 2026-10-26

### Added
- Prompts Manager drawer with customizable runtime prompt templates for concept scan, vine crawl (seed, file inspection, finish review), and ingestion (text, vision).
- Categorized prompt tabs (All, Concept Scan, Vine Crawl, Ingestion) and live keyword search across prompt keys and prompt text.
- Cyber confirmation modal with default prompt preview on reset (eliminates browser native alert/confirm popups).
- Cross-platform OS and browser locale auto-detection on first visit with localStorage preference persistence.
- Complete universal multi-language support (English, Traditional Chinese, Japanese) for all toolbar buttons, 3D controls, AST layers, relationship links, and action modals.

### Fixed
- Fixed directory browse dialog hang on disconnected Windows network drives (replaced slow drive type query with pure logical drive bitmask enumeration).
- Fixed non-destructive repository exclusion from monitoring list.

## [1.6.9] - 2026-10-26

### Changed
- Aligned every version string (`package.json`, `pyproject.toml`, both `__init__.py`, frontend asset tag) from the stale 1.0.0 to the release line; backfilled CHANGELOG coverage (EN/zh-TW) for v1.3.0–v1.6.8.

## [1.6.8] - 2026-10-26

### Fixed
- Drill-down display is now selection-scoped and temporary: selecting a hidden node reveals only its upward ancestor chain (node → … → H1 → file) through a per-node id set, never touching `hiddenKinds` / legend.
- First click on a hidden heading after refresh now shows its ball immediately: chain nodes never laid out before are seeded at their ancestor's coordinates, so the camera centers on the node itself — no second click needed.
- Clicking back up (e.g. H3 → H2) automatically re-hides the lower kinds; the 3D only gains that chain's nodes instead of a 42/81-ball flood.

## [1.6.7] - 2026-10-26

### Fixed
- The revealed 3D label no longer lags one selection behind: the label pass now refreshes at `focusOnNode`, the single writer of `activeNode`.
- New single source of truth (`resolveRevealedNodeId` + `labelStyleFor`) shared by the refresh pass and lazily-created label sprites, so a plate is born with the correct color and opacity.

## [1.6.6] - 2026-10-22

### Changed
- Selecting an LOD-hidden node temporarily unhides its kind so the node itself appears in 3D and the highlight path runs visibly from the selected node up to its ancestors (later refined by 1.6.8 into a selection-scoped id set).

## [1.6.5] - 2026-10-22

### Fixed
- The camera for a hidden selected node centers on the nearest visible ancestor instead of flying to empty space on stale coordinates or staying put.

## [1.6.4] - 2026-10-21

### Fixed
- The Discover Concepts dialog scope panel is now a one-way reference of the Explorer selection: read-only checkboxes; the dialog never writes back to the outer graph or selection.

## [1.6.3] - 2026-10-21

### Added
- Scope-panel checkboxes two-way synced with the Explorer selection; Prospect scan sends the checked repos (multi-repo supported) while Vine takes the first checked repo.

## [1.6.2] - 2026-10-21

### Added
- The Discover Concepts dialog gains a left "scan scope" panel (920px two-column layout): a 300px repository/.md scope column with an active-repo marker.

## [1.6.1] - 2026-10-21

### Fixed
- `ja` locale defined in four i18n scopes so the candidate tab, unlink action, scan dialog and concept modal stop throwing.

## [1.6.0] - 2026-10-20

### Added
- Full Japanese UI plus plain-language release copy.

### Fixed
- Two crash fixes, including a white-screen startup failure.

## [1.5.0] - 2026-10-18

### Added
- Concept layer live: concept tags, spotlight, wiki-link edges and draft-review UX (staged runs/items, scan evidence).

### Fixed
- Crawler hardening.

## [1.4.0] - 2026-10-08

### Added
- Batch ingest formats: txt / md / csv / html / eml plus direct-to-vision images.
- Concept-layer foundations, batch ingest pipeline and workstation UX improvements.

## [1.3.0] - 2026-10-06

### Added
- Repositioned as a KM-oriented knowledge management platform.

## [1.0.0] - 2026-09-18

### Added
- **Deterministic AST Parser**: Line-by-line state machine parser with strict fenced code block protection.
- **Surgical Section Slicer**: Extracts exact heading content and child subtrees while saving ~97.4% tokens.
- **TOC Outline Extractor**: Rapid outline generation with line anchors in text and JSON formats.
- **Dual Runtime Support**: Full feature parity across Python 3.9+ and Node.js 18+ runtimes.
- **Model Context Protocol (MCP) Server**: Native stdio JSON-RPC 2.0 server supporting `docgraphical_toc`, `docgraphical_section`, `docgraphical_search`, `docgraphical_graph`, and `docgraphical_index`.
- **3D Visual AST Studio**: WebGL force-directed graph with slot-based stage swap, immediate ancestor centering, dynamic SpriteText shrine reveal, and subtle translucent galactic depth.
- **Desktop Studio Application**: Electron wrapper with cross-platform desktop build configurations.
- **Comprehensive Documentation Suite**: Dignified, formal bilingual documentation in English and Traditional Chinese.

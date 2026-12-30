# Desktop Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Rebuild the desktop window's look and layout around the document.

**Architecture:** Chrome is generated from a `Theme` for both jamielab and Paper.
`DocumentTabs` replaces `QTabWidget`, so the tab bar sits above a splitter holding
the editor and the pages. The page reports its reading position to `TocPanel`.

**Tech Stack:** PyQt6 (<6.12), QtWebEngine, pytest

**Spec:** `docs/superpowers/specs/2026-12-28-desktop-redesign-design.md`

## Global Constraints

- No edits under `src/md_preview_server/`; no new dependencies.
- No hand-typed hex outside `*.tokens.json`.
- Connect page and watcher signals to bound methods, not lambdas.
- Tests: `uv run pytest`. Run the core and desktop suites side by side.

## Review Focus

- Dragging tabs into a new order: each tab still shows its own document.
- Closing a tab left of the current one: the current document stays.
- A document linking to `mdview://app/open…`: blocked.
- Documents with no headings, or shorter than the window: no error, line reads as complete.
- Recent file names with spaces, `&`, `<` or `#`: shown literally and open correctly.

## Tasks

### Task 1: Themes and document style
**Files:** `theme.py`, `resources/design/paper.tokens.json`, `resources/css/desktop.css`, `page_template.html`, `editor.py`, `find_bar.py`
**Produces:** `load_paper_theme() -> Theme`; `MarkdownEditor.set_theme(Theme)`
- [ ] Tests: Paper tokens pass the contrast guard and equal the `light` variables in `style.css`; switching to Paper removes `#39ff88` from the app stylesheet and uses Paper's accent; editor headings recolour.
- [ ] Generate QSS and palette from either theme; remove inner frames; set document rules.
- [ ] Regenerate `theme-jamielab.css`.

### Task 2: Contents panel
**Files:** `toc_panel.py`, `resources/js/page.js`, `document_view.py`
**Produces:** `TocPanel.set_reading(index: int, fraction: float, at_end: bool)`, `TocPanel.current_anchor() -> str | None`, `DocumentView.fetch_reading(callback)`, `DocumentView.fetch_stats(callback)`
- [ ] Tests: scrolling to the end marks the last heading; clicking a heading marks it; short and heading-less documents are handled.

### Task 3: Tabs above the editor
**Files:** create `document_tabs.py`; modify `main_window.py`
**Produces:** `DocumentTabs`, with the `QTabWidget` methods and signals the window already uses
- [ ] Tests: move, close-left and close-current keep view and label together; the tab bar is as wide as editor plus preview.

### Task 4: Top bar and status bar
**Files:** create `top_bar.py`, `icons/lucide/panel-left.svg`; modify `main_window.py`
**Produces:** `TopBar`, `PathLabel.set_path(folders: list[str], name: str)`
- [ ] Tests: Save shows only while editing; Edit is hidden without a document; menu shortcuts still exist; word count and zoom are shown.

### Task 5: Start screen
**Files:** `document_view.py`, `resources/css/desktop.css`, `main_window.py`
**Produces:** `welcome_html(recent: list[Path]) -> str`, `DocumentPage.actionRequested(str, str)`
- [ ] Tests: recents are listed and escaped; clicking one opens it; the same link in a document is blocked.

### Task 6: Verify
- [ ] Screenshot every state in jamielab and Paper, plus one other theme.
- [ ] Run the full suite, confirm `src/md_preview_server/` is unchanged, update `CLAUDE.md`.

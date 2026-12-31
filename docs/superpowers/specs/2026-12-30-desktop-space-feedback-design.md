# Desktop app: space and feedback

**Status:** approved 2026-12-30 (approach 2).

## Why

The look works; space and feedback don't. Folder search shows one and a half
results, small windows squeeze the document, long headings are cut off, and the
status bar keeps saying things that are no longer true.

## Goals

- **Search:** Files and Search share the left panel as two tabs. Results are
  grouped by file, matching words are highlighted, the folder name is short.
- **Small windows:** Contents hides first, then Files, and both return when
  there is room. A panel the user opens or closes stays that way.
- **Contents:** long headings wrap onto a second line, keeping the `#` marks and
  the reading line.
- **Status bar:** messages clear after a few seconds. "editing" shows only while
  editing. Errors and warnings stay until the next message or tab change.
  A limit on live reload shows whenever nothing else does.

## Non-goals and constraints

- Colours, shortcuts and stored settings keep working as they are.
- Panels hidden for lack of room are saved as open.
- No new dependencies. The browser app does not change.

## Approaches

| Approach | Trade-off |
|---|---|
| 1. Adjust sizes in place | Quicker, but search stays squeezed |
| **2. Tabbed left panel, automatic hiding (chosen)** | More work; keeps Files and Contents side by side |
| 3. One switchable sidebar | Most room, but Files and Contents never show together |

## Modules

- `panel_fit.py`, `PanelFit`: decides which panels fit. The user's choices reach
  it only through each dock's `toggleViewAction()`.
- `status_messages.py`, `StatusMessages`: `show(message, state, keep)`,
  `set_idle(text, state)`, `dismiss()`. Owns the timer.
- `row_text.py`, `RowText`: text wrapped to a few lines with marked words; used by
  the Contents and Search rows.
- `search_panel.py` keeps its interface and gains a theme.

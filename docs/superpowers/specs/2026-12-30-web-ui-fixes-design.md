# Browser app UI fixes

**Status:** on hold since 2026-12-30, not built; the desktop app comes first.

## Why

The browser app should feel polished without losing its terminal character.
Today the file list cannot be opened on a phone, Paper is muddied by colours
meant for dark themes, and pop-ups ignore Escape.

## Goals

- **Phones:** a menu button that is always visible in the top bar; the file list
  slides over the page.
- **Themes:** every colour comes from the chosen theme. A new theme is one list
  of variables.
- **Pop-ups:** all four close with Escape, keep keyboard focus inside and return
  it afterwards. Enter confirms, except on Delete.
- **File buttons:** pin, rename and delete are reachable by touch and keyboard.
- **Home page:** pinned and recent files first, then New File and Change
  Directory. The welcome text shows only when there are no files.

## Non-goals and constraints

- No redesign of the look, no new dependencies, no build step.
- The editor and the assistant keep their behaviour; only their colours change.
- `style.css` is shared with the desktop app, whose documents must still render
  correctly in every theme.

## Approaches

| Approach | Trade-off |
|---|---|
| 1. Patch each spot | Quickest, but the bugs return with the next theme or pop-up |
| **2. One module per concern (chosen)** | Slightly more work; each rule lives in one place |
| 3. Rebuild on a UI framework | Far more than these problems need |

## Modules

- **Theme variables** (`style.css`): rules outside the theme blocks use no literal
  colours. A test enforces this.
- **Dialog** (`static/js/dialog.js`): `mdvDialog.open(id, {focus})` and
  `mdvDialog.close(id)`. Escape, backdrop, focus and Enter stay inside it.

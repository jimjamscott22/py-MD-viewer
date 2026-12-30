# Desktop app redesign

**Status:** approved 2026-12-28 (approach 2, "restyle and rearrange").

## Why

The desktop app should look modern and put the document first. Today every
panel is a box inside a box, twelve toolbar icons compete equally, green marks
everything, opening the editor cuts tab names off, the start screen is one grey
line, and the Paper theme leaves panels dark with unreadable labels.

## Goals

- **Contents panel (signature):** a flat list with each heading's real `#` marks.
  A line beside it fills as you read; the current section lights up.
- **Top bar:** one row with the menus, files toggle, file path, find, Edit and
  contents toggle. Save appears only while editing. Open, reload, zoom, print and
  PDF stay in the menus with their shortcuts.
- **Panels:** no inner frames, quiet titles, a clear highlight on the open file.
- **Document:** jamielab headings use `ink`, links `teal`. `phosphor` marks the
  main action and reading position (syntax highlighting keeps its colours).
  Lines stop at a readable width. The file path above the text is removed.
- **Editor:** tabs span the full width above the source and the preview.
- **Start screen:** recent files, Open file and Open folder.
- **Status bar:** word count, reading time and zoom.
- **Paper:** a light version of the whole window, including the open editor.

## Non-goals and constraints

- The browser app does not change: no edits under `src/md_preview_server/`.
- The normal window frame stays. No new dependencies or fonts.
- `jamielab.tokens.json` stays as it is. All six themes and every shortcut stay.
- Amber, Dracula, Nord and Terminal change the document only, as today.
- Only the app's own start screen may trigger open actions; a document that
  links to the same addresses stays blocked.

## Approaches

| Approach | Trade-off |
|---|---|
| 1. Restyle only | Safest, but toolbar, tabs and start screen keep their problems |
| **2. Restyle and rearrange (chosen)** | Fixes the layout; moving the tabs is the risky part |
| 3. Also draw a custom window frame | Dragging and snapping can misbehave on Linux |

## Decisions made while planning

- Paper gets its own `paper.tokens.json`, in the jamielab format, with values
  from the shared light theme. A test keeps the two in step.
- The contents list no longer collapses: its marks replace indentation.
- Clicking a heading keeps it highlighted until you scroll, even near the end of
  the document where it cannot reach the top.
- With no file open, the side panels say what will appear there.

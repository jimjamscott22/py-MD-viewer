# MD Viewer icon

The [original concept](md-viewer-concept.png) came from the built-in imagegen tool. The [shared SVG](../../src/md_preview_server/static/md-viewer.svg) uses the app’s theme colors and simplified folds for small sizes. Edit `app_icon_svg` in `src/md_viewer_desktop/theme.py` and run `uv run python -m md_viewer_desktop.theme` to regenerate it.

## Generation prompt

```text
Use case: logo-brand. Design a crisp square launcher icon for MD Viewer, a Markdown reader. A bold angular capital M made from a single folded ribbon, its center plunging into a sharp downward arrow tip. Bright phosphor green front faces, teal folded facets, on a nearly black green rounded square. Flat vector geometry, symmetrical, strong negative space, readable at 16px. Center the large mark. Transparent outside the tile. No other lettering, shadows, gradients or mockup.
```

"""jamielab design tokens → document CSS, Qt stylesheet and palette.

``resources/design/jamielab.tokens.json`` is the single source of truth.
Nothing downstream hand-types a hex value: the CSS variables for the
rendered document, the QSS for the chrome and the ``QPalette`` are all
built from a :class:`Theme` loaded from that file.

Regenerate the checked-in document CSS and app icon after editing the tokens::

    uv run python -m md_viewer_desktop.theme
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

RESOURCES = Path(__file__).resolve().parent / "resources"
DESIGN = RESOURCES / "design"
TOKENS_PATH = DESIGN / "jamielab.tokens.json"
# Dark themes styled from their own tokens file; see palettes_css().
DARK_PALETTES = ("terminal", "amber", "dracula", "nord")
GENERATED_CSS_PATH = RESOURCES / "css" / "theme-jamielab.css"
APP_ICON_PATH = RESOURCES.parents[1] / "md_preview_server" / "static" / "md-viewer.svg"

REQUIRED_COLORS = (
    "ground",
    "icon-background",
    "panel",
    "hairline",
    "edge",
    "ink",
    "ink-muted",
    "phosphor",
    "teal",
    "amber",
    "danger",
)
REQUIRED_TYPE = ("display", "h1", "h2", "body", "code", "small", "label")
REQUIRED_SPACE = ("space-1", "space-2", "space-4", "space-6")
REQUIRED_RADIUS = ("radius-none", "radius-sm", "radius-md")

FONT_FAMILY = "IBM Plex Mono"
FONT_STACK = '"IBM Plex Mono", ui-monospace, monospace'

# (file stem, CSS weight, CSS style) for the vendored Plex Mono faces.
FONT_FACES = (
    ("IBMPlexMono-Regular", 400, "normal"),
    ("IBMPlexMono-Italic", 400, "italic"),
    ("IBMPlexMono-Medium", 500, "normal"),
    ("IBMPlexMono-SemiBold", 600, "normal"),
)


class ThemeError(ValueError):
    """Raised when a tokens file is missing or malformed."""


@dataclass(frozen=True)
class TextStyle:
    size: int
    line: int
    weight: int


@dataclass(frozen=True)
class Theme:
    name: str
    color: dict[str, str]
    space: dict[str, int]
    radius: dict[str, int]
    type: dict[str, TextStyle]
    code: dict[str, str] = field(default_factory=dict)  # optional syntax colours
    scanlines: bool = False


def _px(value: str | int, label: str) -> int:
    if isinstance(value, int):
        return value
    match = re.fullmatch(r"\s*(\d+)(?:px)?\s*", str(value))
    if not match:
        raise ThemeError(f"{label}: expected a pixel value, got {value!r}")
    return int(match.group(1))


def _require(found: dict, required: tuple[str, ...], group: str) -> None:
    missing = [name for name in required if name not in found]
    if missing:
        raise ThemeError(f"missing {group} token(s): {', '.join(missing)}")


def load_theme(path: Path = TOKENS_PATH) -> Theme:
    """Load and validate a jamielab-format tokens file.

    ``extends`` names a sibling file that supplies any group left out, so a
    palette only has to list its colours.
    """
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if "extends" in data:
            data = json.loads((path.parent / data["extends"]).read_text(encoding="utf-8")) | data
    except (OSError, json.JSONDecodeError) as exc:
        raise ThemeError(f"cannot read tokens file {path}: {exc}") from exc

    try:
        code = {t["name"]: t["value"] for t in data.get("code", {}).get("tokens", [])}
        color = {t["name"]: t["value"] for t in data["color"]["tokens"]}
        space = {t["name"]: _px(t["value"], t["name"]) for t in data["spacing"]["tokens"]}
        radius = {t["name"]: _px(t["value"], t["name"]) for t in data["radius"]["tokens"]}
        type_styles = {
            style["name"]: TextStyle(
                size=_px(style["fontSize"], style["name"]),
                line=_px(style["lineHeight"], style["name"]),
                weight=int(style["fontWeight"]),
            )
            for group in data["type"]["groups"]
            for style in group["styles"]
        }
    except (KeyError, TypeError) as exc:
        raise ThemeError(f"malformed tokens file {path}: {exc}") from exc

    _require(color, REQUIRED_COLORS, "color")
    _require(type_styles, REQUIRED_TYPE, "type")
    _require(space, REQUIRED_SPACE, "spacing")
    _require(radius, REQUIRED_RADIUS, "radius")
    for name, value in (*color.items(), *code.items()):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)):
            raise ThemeError(f"color token {name} must be #rrggbb, got {value!r}")

    return Theme(
        name=data.get("name", "jamielab"),
        color=color,
        space=space,
        radius=radius,
        type=type_styles,
        code=code,
        scanlines=bool(data.get("scanlines", False)),
    )


@lru_cache(maxsize=None)
def load_named_theme(name: str) -> Theme:
    """The bundled theme ``name``, from ``resources/design/<name>.tokens.json``."""
    return load_theme(DESIGN / f"{name}.tokens.json")


# ── Contrast (WCAG 2.x) ─────────────────────────────────────────────


def relative_luminance(hex_color: str) -> float:
    channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground: str, background: str) -> float:
    lighter, darker = sorted(
        (relative_luminance(foreground), relative_luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


# ── Rendered document CSS ───────────────────────────────────────────


def css_variables(t: Theme) -> str:
    """Return the ``theme-jamielab.css`` stylesheet: the fonts, then the rules."""
    lines = [
        "/* GENERATED by md_viewer_desktop.theme from jamielab.tokens.json.",
        "   Do not edit; run `uv run python -m md_viewer_desktop.theme`. */",
        "",
    ]
    for stem, weight, style in FONT_FACES:
        lines += [
            "@font-face {",
            f'    font-family: "{FONT_FAMILY}";',
            f'    src: url("mdview://app/fonts/{stem}.woff2") format("woff2");',
            f"    font-weight: {weight};",
            f"    font-style: {style};",
            "    font-display: block;",
            "}",
        ]
    return "\n".join([*lines, "", document_rules(t)])


@lru_cache(maxsize=1)
def palettes_css() -> str:
    """Rules for the other themes. Served as ``mdview://app/css/palettes.css``."""
    rules = [document_rules(load_named_theme(name)) for name in DARK_PALETTES]
    return "\n".join([*rules, paper_code_css()])


def _blend(a: str, b: str, amount: float) -> str:
    """``a`` moved towards ``b``; ``amount`` runs from 0 to 1."""
    pairs = [(int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in pairs)


def chart_colors(t: Theme) -> list[str]:
    """Twelve colours for diagram slices, accent first, each unlike the last.

    Taken from the theme's own colours and shades of them. Slice labels are
    drawn in ``ground``, so every colour keeps 3:1 against it.
    """

    def distance(a: str, b: str) -> int:
        return sum((int(a[i : i + 2], 16) - int(b[i : i + 2], 16)) ** 2 for i in (1, 3, 5))

    ground = t.color["ground"]
    names = ("phosphor", "teal", "amber", "danger", "ink", "ink-muted", "edge")
    own = list(dict.fromkeys([*(t.color[name] for name in names), *t.code.values()]))
    shades = [_blend(color, ground, amount) for amount in (0.2, 0.35, 0.5) for color in own]
    pool = [color for color in (*own, *shades) if contrast_ratio(color, ground) >= 3]
    chosen = [pool.pop(0)]
    while len(chosen) < 12:
        chosen.append(max(pool, key=lambda color: min(distance(color, other) for other in chosen)))
    return chosen


def document_rules(t: Theme) -> str:
    """Document rules for one theme, all scoped to its ``data-theme`` value.

    Maps tokens onto the variables ``style.css`` already uses, so no
    selector in ``style.css`` has to change.
    """
    c = t.color
    ty = t.type
    root = f':root[data-theme="{t.name}"]'
    variables = {
        # Raw tokens, for rules below and for page scripts.
        **{f"--{name}": c[name] for name in REQUIRED_COLORS},
        **{f"--chart-{i}": color for i, color in enumerate(chart_colors(t), 1)},
        "--color-bg": c["ground"],
        "--color-sidebar-bg": c["ground"],
        "--color-bg-accent": c["panel"],
        "--color-surface": c["panel"],
        "--color-surface-strong": c["panel"],
        "--color-code-bg": c["panel"],
        "--color-table-alt": c["panel"],
        "--color-border": c["hairline"],
        "--color-border-strong": c["edge"],
        "--color-blockquote-border": c["edge"],
        "--color-text": c["ink"],
        "--color-text-secondary": c["ink-muted"],
        "--color-link": c["teal"],
        "--color-accent": c["phosphor"],
        "--color-accent-strong": c["phosphor"],
        "--color-success": c["phosphor"],
        "--color-danger": c["danger"],
        "--font-display": FONT_STACK,
        "--font-body": FONT_STACK,
        "--font-mono": FONT_STACK,
        "--font-prose": FONT_STACK,
        "--color-shadow": "none",
        "--glow-sm": "none",
        "--glow-md": "none",
        "--scanline": "none",
        "--gradient-page": c["ground"],
        "--gradient-accent": c["phosphor"],
    }

    if t.scanlines:
        del variables["--scanline"]  # keep the overlay style.css draws
    heading = c.get("heading", c["ink"])

    lines = [f"{root} {{"]
    lines += [f"    {name}: {value};" for name, value in variables.items()]
    lines += ["}", ""]

    def text_rule(selector: str, style: TextStyle) -> list[str]:
        return [
            f"{selector} {{",
            f"    font-size: {style.size}px;",
            f"    line-height: {style.line}px;",
            f"    font-weight: {style.weight};",
            "}",
        ]

    lines += [
        f"{root} html {{ font-size: {ty['body'].size}px; }}",
        f"{root} body {{ background: {c['ground']}; }}",
        f"{root} .surface-panel {{ box-shadow: none; border-radius: {t.radius['radius-md']}px; }}",
        f"{root} .surface-panel::before {{ display: none; }}",
    ]
    lines += text_rule(f"{root} .markdown-body", ty["body"])
    lines += text_rule(f"{root} .markdown-body h1", ty["h1"])
    lines += text_rule(f"{root} .markdown-body h2", ty["h2"])
    lines += text_rule(f"{root} .markdown-body code,\n{root} .markdown-body pre", ty["code"])
    lines += [
        *(f"{root} .markdown-body h{level} {{ color: {heading}; }}" for level in range(1, 7)),
        f"{root} .markdown-body code {{ color: {c['ink']}; }}",
        f"{root} .markdown-body pre code {{ font-size: inherit; line-height: inherit; }}",
        f"{root} .markdown-body pre,",
        f"{root} .codehilite {{",
        f"    background: {c['panel']};",
        f"    border-radius: {t.radius['radius-none']}px;",
        f"    padding: {t.space['space-4']}px;",
        "}",
        f"{root} .codehilite pre {{ padding: 0; border: 0; margin: 0; }}",
        f"{root} .frontmatter-item dt {{",
        f"    font-size: {ty['label'].size}px;",
        f"    line-height: {ty['label'].line}px;",
        f"    font-weight: {ty['label'].weight};",
        "}",
        f"{root} :focus-visible {{ outline: 2px solid {c['phosphor']}; outline-offset: 2px; }}",
        f"{root} ::selection {{ background: {c['phosphor']}; color: {c['ground']}; }}",
        "",
        "/* Code highlighting: JamielabStyle (Pygments), scoped to this theme. */",
        codehilite_css(t, f"{root} .codehilite"),
    ]
    return "\n".join(lines)


def write_generated_css(t: Theme, path: Path = GENERATED_CSS_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(css_variables(t), encoding="utf-8")
    return path


# ── Code highlighting (Pygments) ────────────────────────────────────


def pygments_style(t: Theme) -> type:
    """Build a Pygments style class from tokens.

    Uses the theme's ``code`` tokens. Without them: keywords ``phosphor``,
    strings ``amber``, names/functions ``teal``, comments ``ink-muted``.
    Errors are ``danger`` and everything else ``ink`` on ``panel``. Every token inherits a colour from ``Token``, so
    no rule from the shared ``codehilite.css`` leaks through.
    """
    from pygments.style import Style
    from pygments.token import (
        Comment,
        Error,
        Generic,
        Keyword,
        Name,
        Number,
        Operator,
        String,
        Text,
        Token,
    )

    c = t.color
    code = {
        "keyword": c["phosphor"],
        "string": c["amber"],
        "function": c["teal"],
        "type": c["teal"],
        "number": c["ink"],
        "operator": c["ink"],
        "comment": c["ink-muted"],
        **t.code,
    }
    styles = {
        Token: c["ink"],
        Text: c["ink"],
        Comment: f"italic {code['comment']}",
        Comment.Preproc: f"noitalic {code['comment']}",
        Keyword: code["keyword"],
        Operator: code["operator"],
        Operator.Word: code["keyword"],
        String: code["string"],
        Number: code["number"],
        Name.Function: code["function"],
        Name.Class: code["type"],
        Name.Builtin: code["type"],
        Name.Decorator: code["function"],
        Name.Namespace: code["type"],
        Name.Tag: code["type"],
        Name.Exception: code["type"],
        Error: f"{c['danger']} bg:{c['panel']}",
        Generic.Heading: f"bold {c['phosphor']}",
        Generic.Subheading: f"bold {c['teal']}",
        Generic.Deleted: c["danger"],
        Generic.Inserted: c["phosphor"],
        Generic.Error: c["danger"],
        Generic.Emph: "italic",
        Generic.Strong: "bold",
        Generic.Prompt: c["ink-muted"],
        Generic.Output: c["ink-muted"],
    }
    return type(
        "JamielabStyle",
        (Style,),
        {
            "name": t.name,
            "background_color": c["panel"],
            "highlight_color": c["ground"],
            "line_number_color": c["ink-muted"],
            "line_number_background_color": c["panel"],
            "styles": styles,
        },
    )


def codehilite_css(t: Theme, selector: str = ".codehilite") -> str:
    """Pygments CSS for ``JamielabStyle`` under ``selector``.

    Only the scoped background and token rules: ``get_style_defs()`` also
    emits bare ``pre``/line-number rules that would leak into other themes.
    """
    from pygments.formatters import HtmlFormatter

    formatter = HtmlFormatter(style=pygments_style(t))
    # Reset weight/style first: codehilite.css sets bold/italic on some
    # tokens, and Pygments emits no rule for "not bold". Less specific than
    # the token rules below, more specific than codehilite.css.
    reset = [f"{selector} * {{ font-weight: normal; font-style: normal }}"]
    rules = reset + formatter.get_background_style_defs(selector) + formatter.get_token_style_defs(selector)
    return "\n".join(rules) + "\n"


PRINT_CODE_STYLE = "default"  # Pygments' stock light style


def _darken_to_read(hex_color: str, background: str) -> str:
    """``hex_color``, darkened just enough for 4.5:1 on ``background``."""
    if len(hex_color) == 4:  # Pygments shortens #aa22ff to #A2F
        hex_color = "#" + "".join(digit * 2 for digit in hex_color[1:])
    channels = [int(hex_color[i : i + 2], 16) for i in (1, 3, 5)]
    while contrast_ratio(hex_color, background) < 4.5:
        channels = [int(channel * 0.97) for channel in channels]
        hex_color = "#" + "".join(f"{channel:02x}" for channel in channels)
    return hex_color


def _light_code_rules(selector: str) -> str:
    """Pygments' built-in light style, with its fainter colours darkened."""
    from pygments.formatters import HtmlFormatter

    background = load_named_theme("paper").color["panel"]
    formatter = HtmlFormatter(style=PRINT_CODE_STYLE)
    # "default" leaves plain names uncoloured; use the page text colour (the
    # light theme's) instead of codehilite.css's dark greens.
    rules = [
        f"{selector}, {selector} * {{ color: var(--color-text); font-weight: normal; font-style: normal }}"
    ]
    rules += formatter.get_background_style_defs(selector)
    rules += [
        re.sub(
            r"(?<![\w-])color: (#[0-9a-fA-F]{6}|#[0-9a-fA-F]{3})\b",
            lambda match: f"color: {_darken_to_read(match[1], background)}",
            rule,
        )
        for rule in formatter.get_token_style_defs(selector)
    ]
    return "\n".join(rules) + "\n"


def print_code_css() -> str:
    """Code colours for print/PDF, which always come out light-on-white.

    Served as ``mdview://app/css/print.css``.
    """
    return "@media print {\n" + _light_code_rules(".markdown-body .codehilite") + "}\n"


def paper_code_css() -> str:
    """Code colours for the Paper theme."""
    return _light_code_rules(':root[data-theme="light"] .codehilite')


# ── App icon ────────────────────────────────────────────────────────


def app_icon_svg(t: Theme) -> str:
    """Fold the Markdown down arrow into the center of a ribbon M."""
    c = t.color
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">\n'
        "  <!-- GENERATED by md_viewer_desktop.theme from jamielab.tokens.json. -->\n"
        f'  <rect width="64" height="64" rx="12" fill="{c["icon-background"]}"/>\n'
        f'  <path fill="{c["phosphor"]}" d="M8 50V18L19 12L32 28L45 12L56 18V50L45 43'
        'V24L36 35V40H40L32 52L24 40H28V35L19 24V43Z"/>\n'
        f'  <path fill="{c["teal"]}" d="M19 12L25.5 20L19 24Z M45 12L38.5 20L45 24Z '
        'M8 44L19 37V43L8 50Z M56 44L45 37V43L56 50Z"/>\n'
        "</svg>\n"
    )


def write_app_icon(t: Theme, path: Path = APP_ICON_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(app_icon_svg(t), encoding="utf-8")
    return path


# ── Qt chrome ───────────────────────────────────────────────────────

_QSS_TEMPLATE = """
* {{ font-family: "{family}"; font-size: {small_size}px; }}
QMainWindow, QDialog, QDockWidget, #top-bar, #document-tabs {{ background: {ground}; color: {ink}; }}
QLabel {{ color: {ink}; background: transparent; }}
QLabel[muted="true"] {{ color: {ink_muted}; }}
QLabel[state="warning"] {{ color: {amber}; }}
QLabel[state="error"] {{ color: {danger}; }}
QSplitter::handle, QMainWindow::separator {{ background: {hairline}; width: 1px; height: 1px; }}
QMainWindow::separator:hover, QSplitter::handle:hover {{ background: {edge}; }}

QTreeView, QListView, QPlainTextEdit {{
  background: {ground}; color: {ink}; border: 0; outline: 0;
  selection-background-color: {phosphor}; selection-color: {ground}; }}
QTreeView, QListView {{ selection-background-color: {panel}; selection-color: {teal};
                       show-decoration-selected: 1; }}
QTreeView::item, QListView::item {{ padding: {space_1}px {space_1}px; border: 1px solid transparent; }}
QTreeView::item:hover, QListView::item:hover {{ background: {panel}; }}
QTreeView::item:selected, QListView::item:selected {{ background: {panel}; color: {teal}; }}
QTreeView::item:focus, QListView::item:focus {{ border-color: {edge}; }}

QLineEdit {{ background: {ground}; color: {ink}; border: 1px solid {edge}; border-radius: {radius_sm}px;
            padding: {space_1}px {space_2}px;
            selection-background-color: {phosphor}; selection-color: {ground}; }}
QLineEdit:focus {{ border-color: {phosphor}; }}

QPushButton {{ background: transparent; color: {ink}; border: 1px solid {edge};
              border-radius: {radius_sm}px; padding: {space_1}px {space_4}px; }}
QPushButton:hover {{ background: {panel}; border-color: {ink_muted}; }}
QPushButton:focus {{ border-color: {phosphor}; }}
QPushButton[primary="true"] {{ background: {phosphor}; color: {ground}; border-color: {phosphor}; font-weight: 600; }}
QPushButton[primary="true"]:hover, QPushButton[primary="true"]:focus {{ border-color: {ink}; }}
QPushButton[danger="true"]  {{ color: {danger}; border-color: {danger}; }}
QToolButton {{ background: transparent; color: {ink}; border: 1px solid transparent;
              border-radius: {radius_sm}px; padding: {space_1}px; }}
QToolButton:hover {{ background: {panel}; }}
QToolButton:focus {{ border-color: {phosphor}; }}
QToolButton#tab-close {{ padding: 0; margin-left: {space_1}px; }}

QTabBar {{ background: {ground}; border: 0; }}
QTabBar::tab {{ background: {ground}; color: {ink_muted}; padding: {space_2}px {space_4}px;
               border: 0; border-right: 1px solid {hairline}; border-bottom: 1px solid transparent; }}
QTabBar::tab:selected {{ background: {panel}; color: {ink}; }}
QTabBar::tab:hover {{ color: {ink}; }}
QTabBar::tab:selected:focus {{ border-bottom-color: {ink_muted}; }}
QTabBar#panel-tabs::tab {{ background: transparent; border: 0; border-bottom: 1px solid transparent;
                           padding: 0 0 {space_1}px 0; margin-right: {space_4}px; }}
QTabBar#panel-tabs::tab:selected {{ border-bottom-color: {phosphor}; }}
QTabBar#panel-tabs::tab:focus {{ color: {phosphor}; }}
#tab-rule {{ background: {hairline}; }}

#top-bar {{ border-bottom: 1px solid {hairline}; }}
#find-bar {{ background: {ground}; border-top: 1px solid {hairline}; }}
QMenuBar {{ background: transparent; color: {ink_muted}; }}
QMenuBar::item {{ background: transparent; padding: {space_1}px {space_2}px; border-radius: {radius_sm}px; }}
QMenuBar::item:selected {{ background: {panel}; color: {ink}; }}
QMenu {{ background: {panel}; color: {ink}; border: 1px solid {edge}; padding: {space_1}px 0; }}
QMenu::item {{ padding: {space_1}px {space_6}px; }}
QMenu::item:selected {{ background: {phosphor}; color: {ground}; }}
QMenu::item:disabled {{ color: {ink_muted}; background: transparent; }}
QMenu::separator {{ background: {hairline}; height: 1px; margin: {space_1}px 0; }}
QStatusBar {{ background: {ground}; color: {ink_muted}; border-top: 1px solid {hairline}; }}
QStatusBar::item {{ border: 0; }}
QStatusBar QLabel {{ color: {ink_muted}; padding: {space_1}px {space_2}px; }}
QStatusBar QLabel[state="warning"] {{ color: {amber}; }}
QStatusBar QLabel[state="error"] {{ color: {danger}; }}
QToolTip {{ background: {panel}; color: {ink}; border: 1px solid {edge}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle {{ background: {hairline}; border-radius: {radius_md}px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {edge}; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def qss(t: Theme) -> str:
    """Fill the app stylesheet template from tokens."""
    values = {name.replace("-", "_"): value for name, value in t.color.items()}
    values.update({name.replace("-", "_"): value for name, value in t.space.items()})
    values.update({name.replace("-", "_"): value for name, value in t.radius.items()})
    values.update(
        family=FONT_FAMILY,
        small_size=t.type["small"].size,
    )
    return _QSS_TEMPLATE.format(**values).strip() + "\n"


def palette(t: Theme) -> "QPalette":
    from PyQt6.QtGui import QColor, QPalette

    c = {name: QColor(value) for name, value in t.color.items()}
    Role = QPalette.ColorRole
    Group = QPalette.ColorGroup
    pal = QPalette()
    assignments = {
        Role.Window: "ground",
        Role.AlternateBase: "ground",
        Role.Base: "panel",
        Role.Button: "panel",
        Role.ToolTipBase: "panel",
        Role.WindowText: "ink",
        Role.Text: "ink",
        Role.ButtonText: "ink",
        Role.ToolTipText: "ink",
        Role.BrightText: "ink",
        Role.PlaceholderText: "ink-muted",
        Role.Highlight: "phosphor",
        Role.HighlightedText: "ground",
        Role.Link: "teal",
        Role.LinkVisited: "teal",
        Role.Mid: "edge",
        Role.Dark: "edge",
        Role.Midlight: "hairline",
        Role.Light: "hairline",
        Role.Shadow: "ground",
    }
    for role, token in assignments.items():
        pal.setColor(role, c[token])
    for role in (Role.WindowText, Role.Text, Role.ButtonText):
        pal.setColor(Group.Disabled, role, c["ink-muted"])
    return pal


def load_fonts() -> list[str]:
    """Register the vendored Plex Mono faces with Qt. Returns loaded families."""
    from PyQt6.QtGui import QFontDatabase

    families: set[str] = set()
    for stem, _, _ in FONT_FACES:
        font_id = QFontDatabase.addApplicationFont(str(RESOURCES / "fonts" / f"{stem}.woff"))
        if font_id >= 0:
            families.update(QFontDatabase.applicationFontFamilies(font_id))
    return sorted(families)


def apply(app: "QApplication", t: Theme) -> None:
    """Fusion style + palette + QSS + default font."""
    from PyQt6.QtGui import QFont

    app.setStyle("Fusion")
    app.setPalette(palette(t))
    app.setStyleSheet(qss(t))
    font = QFont(FONT_FAMILY)
    font.setPixelSize(t.type["small"].size)
    app.setFont(font)


def main() -> int:
    t = load_theme()
    for path in (write_generated_css(t), write_app_icon(t)):
        print(f"wrote {path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

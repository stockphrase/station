"""Themes.

Each theme is a YAML file in the journal's ``themes`` folder. Copy one, give it
a new name, and change the values. A theme can start with ``extends: meadow``
and list only the colours it changes. Missing or mistyped values are filled
in from the base theme, and a warning explains what happened.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .entries import load_yaml

COLOR_KEYS = ("background", "card", "border", "text", "muted", "accent", "on-accent", "empty")
LIST_KEYS = {"shades": 4, "tracker-colors": None}
TONE_KEYS = ("good", "warn", "bad", "neutral")

# Colours for the markdown highlighter in the writing area, and the editor's
# selection, current line and caret. A theme can set any of them under
# `syntax:`; the rest are worked out from the theme's main colours.
SYNTAX_KEYS = ("heading", "heading-mark", "emphasis", "strong", "code", "code-block",
               "link", "link-symbol", "link-url", "list-marker", "quote", "rule",
               "tag", "done", "selection", "current-line", "caret")


# How much larger each heading level is than body text, # through ######.
DEFAULT_HEADING_SCALE = [1.6, 1.35, 1.2, 1.1, 1.0, 1.0]


def syntax_defaults(c: dict[str, Any]) -> dict[str, str]:
    """Highlight colours for a theme that doesn't set its own, made from its main colours."""
    return {
        "heading": c["accent"], "heading-mark": c["muted"], "emphasis": c["text"],
        "strong": c["text"], "code": c["tones"]["warn"], "code-block": c["muted"],
        "link": c["accent"], "link-symbol": c["muted"], "link-url": c["muted"],
        "list-marker": c["accent"], "quote": c["muted"], "rule": c["muted"],
        "tag": c["accent"], "done": c["muted"], "selection": c["accent"],
        "current-line": c["empty"], "caret": c["accent"],
    }
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

BUILTIN: dict[str, dict[str, Any]] = {
    "ember": {
        "name": "Ember", "mode": "dark",
        "background": "#15120F", "card": "#1E1A16", "border": "#342D26",
        "text": "#ECE4DA", "muted": "#9A8E81", "accent": "#E8833A",
        "on-accent": "#2A1405", "empty": "#2A241E",
        "shades": ["#4A3220", "#6B4220", "#A85E24", "#E8833A"],
        "tones": {"good": "#5DCAA5", "warn": "#E0B44C", "bad": "#E24B4A", "neutral": "#9A8E81"},
        "tracker-colors": ["#E8833A", "#E0B44C", "#5DCAA5", "#85B7EB", "#AFA9EC", "#ED93B1"],
    },
    "meadow": {
        "name": "Meadow", "mode": "light",
        "background": "#F6F1E4", "card": "#FBF8F0", "border": "#E2D9C3",
        "text": "#2E3A2C", "muted": "#6F6F57", "accent": "#4F7A4A",
        "on-accent": "#F6F1E4", "empty": "#ECE5D2",
        "shades": ["#D3E2C4", "#A3C38E", "#6E9A5E", "#3F6A3A"],
        "tones": {"good": "#3F7A5A", "warn": "#B8862A", "bad": "#B04A3F", "neutral": "#9A957F"},
        "tracker-colors": ["#4F7A4A", "#B8763A", "#3F6E8C", "#8A5A8C", "#A84B3F"],
    },
    "slate": {
        "name": "Slate", "mode": "dark",
        "background": "#12161B", "card": "#1A2027", "border": "#2B333D",
        "text": "#E3E8EE", "muted": "#8A95A3", "accent": "#4FB3A9",
        "on-accent": "#08201D", "empty": "#232A33",
        "shades": ["#1D3B39", "#25605B", "#348F86", "#5DCAA5"],
        "tones": {"good": "#5DCAA5", "warn": "#E0B44C", "bad": "#E26A5A", "neutral": "#8A95A3"},
        "tracker-colors": ["#4FB3A9", "#85B7EB", "#E0B44C", "#AFA9EC", "#ED93B1"],
    },
    "paper": {
        "name": "Paper", "mode": "light",
        "background": "#FAFAF7", "card": "#FFFFFF", "border": "#E4E3DD",
        "text": "#1F2430", "muted": "#696D78", "accent": "#3B5B92",
        "on-accent": "#FFFFFF", "empty": "#EEEEEA",
        "shades": ["#D6E0F0", "#9DB4DA", "#5F83BE", "#2F4F86"],
        "tones": {"good": "#2F7A5A", "warn": "#A8781F", "bad": "#A8403A", "neutral": "#9A9CA3"},
        "tracker-colors": ["#3B5B92", "#B8763A", "#2F7A5A", "#8A5A8C", "#A84B3F"],
    },
}

BUILTIN["al-dark"] = {
    "name": "Al Dark", "mode": "dark",
    # From the Al Dark GtkSourceView scheme and its Pop palette.
    "background": "#363230", "card": "#3F3B39", "border": "#4C4845",
    "text": "#F6F6F6", "muted": "#999999", "accent": "#FAA41A",
    "on-accent": "#3F3B39", "empty": "#4C4845",
    "shades": ["#6E5531", "#9C6F2A", "#CB8A22", "#FAA41A"],
    "tones": {"good": "#73C48F", "warn": "#FFCE51", "bad": "#F15D22", "neutral": "#999999"},
    "tracker-colors": ["#FAA41A", "#48B9C7", "#73C48F", "#8D9DF7", "#D86EEB", "#FF3077", "#FFCE51"],
    "syntax": {
        "heading": "#FAA41A", "heading-mark": "#BE7704", "emphasis": "#F6F6F6", "strong": "#F6F6F6",
        "code": "#F15D22", "code-block": "#505FB5", "link": "#FAA41A", "link-symbol": "#BE7704",
        "link-url": "#FAA41A", "list-marker": "#39939E", "quote": "#999999", "rule": "#FFCE51",
        "tag": "#48B9C7", "done": "#999999", "selection": "#39939E", "current-line": "#4C4845",
        "caret": "#F6F6F6",
    },
    # The scheme's heading1–heading6 sizes.
    "heading-scale": [2.5, 2.0, 1.7, 1.5, 1.3, 1.2],
}

TEMPLATE_HEADER = """\
# {name} theme for Station.
# Copy this file to make your own theme: rename it (for example mine.yaml),
# change `name`, and edit any colour. Colours are hex values like "#4F7A4A".
# To change only a few colours, start a new file with `extends: {slug}`
# and list just those colours. The app picks up changes when you save.
# Colours under `syntax:` are for the markdown highlighting in the writing
# area; any you leave out are worked out from the colours above.
# `heading-scale` sets how large headings are, for # through ######.

"""


@dataclass
class Theme:
    """One colour theme, ready to use: its name, light or dark, its colours and any problems
    found."""
    slug: str
    name: str
    mode: str
    colors: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    builtin: bool = False

    def css_variables(self) -> str:
        """The theme as CSS custom properties, for the app's pages."""
        lines = [f"--{k}: {self.colors[k]};" for k in COLOR_KEYS]
        for i, c in enumerate(self.colors["shades"], start=1):
            lines.append(f"--shade-{i}: {c};")
        for k, c in self.colors["tones"].items():
            lines.append(f"--tone-{k}: {c};")
        for i, c in enumerate(self.colors["tracker-colors"], start=1):
            lines.append(f"--tracker-{i}: {c};")
        for k, c in self.colors["syntax"].items():
            lines.append(f"--md-{k}: {c};")
        for i, x in enumerate(self.colors["heading-scale"], start=1):
            lines.append(f"--md-h{i}-scale: {x:g};")
        return ":root {\n  " + "\n  ".join(lines) + f"\n  color-scheme: {self.mode};\n}}"


def write_builtin_themes(themes_dir: Path, overwrite: bool = False) -> None:
    """Copy the built-in themes into the themes folder as files you can edit (never overwriting
    yours)."""
    themes_dir.mkdir(parents=True, exist_ok=True)
    for slug, data in BUILTIN.items():
        path = themes_dir / f"{slug}.yaml"
        if path.exists() and not overwrite:
            continue
        body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
        path.write_text(TEMPLATE_HEADER.format(name=data["name"], slug=slug) + body, encoding="utf-8")


def load_themes(themes_dir: Path) -> dict[str, Theme]:
    """All themes: built-ins, overridden or joined by files in ``themes_dir``."""
    raw: dict[str, dict[str, Any]] = {k: dict(v) for k, v in BUILTIN.items()}
    errors: dict[str, list[str]] = {}
    if themes_dir.is_dir():
        for path in sorted(themes_dir.glob("*.y*ml")):
            slug = path.stem.lower()
            try:
                data = load_yaml(path.read_text(encoding="utf-8")) or {}
                if not isinstance(data, dict):
                    raise ValueError("expected key: value lines")
                raw[slug] = data
            except (yaml.YAMLError, ValueError) as e:
                errors.setdefault(slug, []).append(f"{path.name} couldn't be read ({e}); using defaults")
                raw.setdefault(slug, {"extends": "ember", "name": slug.title()})
    themes = {}
    for slug in raw:
        theme = _resolve(slug, raw, set())
        theme.warnings = errors.get(slug, []) + theme.warnings
        theme.builtin = slug in BUILTIN and raw[slug] == BUILTIN[slug]
        themes[slug] = theme
    return themes


def _resolve(slug: str, raw: dict[str, dict[str, Any]], seen: set[str]) -> Theme:
    """Work out a theme's colours: start from its base ('extends' or a built-in), then apply its
    own."""
    data = raw[slug]
    warnings: list[str] = []
    parent_slug = str(data.get("extends") or "").lower() or None
    if parent_slug and (parent_slug in seen or parent_slug == slug):
        warnings.append(f"extends {parent_slug!r} loops back on itself; ignoring it")
        parent_slug = None
    if parent_slug and parent_slug not in raw:
        warnings.append(f"extends {parent_slug!r}, which doesn't exist; using a built-in base")
        parent_slug = None
    mode = data.get("mode")
    if parent_slug:
        base = _resolve(parent_slug, raw, seen | {slug})
    else:
        # A file named after a built-in fills its gaps from that built-in;
        # any other theme falls back to Meadow (light) or Ember (dark).
        fallback = slug if slug in BUILTIN else ("meadow" if mode == "light" else "ember")
        base = Theme(fallback, BUILTIN[fallback]["name"], BUILTIN[fallback]["mode"],
                     _copy_colors(BUILTIN[fallback]))
    colors = _copy_colors(base.colors)
    if mode not in ("light", "dark"):
        if mode is not None:
            warnings.append(f"mode {mode!r} should be light or dark; using {base.mode}")
        mode = base.mode

    for key in COLOR_KEYS:
        if key in data:
            v = _hex(data[key])
            if v:
                colors[key] = v
            else:
                warnings.append(f"{key}: {data[key]!r} isn't a hex colour; kept {colors[key]}")
    for key, size in LIST_KEYS.items():
        if key in data:
            vals = data[key] if isinstance(data[key], list) else []
            good = [_hex(v) for v in vals]
            if not vals or not all(good) or (size and len(good) != size):
                need = f"exactly {size} " if size else ""
                warnings.append(f"{key} needs {need}hex colours; kept the base theme's")
            else:
                colors[key] = good
    if "tones" in data and isinstance(data["tones"], dict):
        for k in TONE_KEYS:
            if k in data["tones"]:
                v = _hex(data["tones"][k])
                if v:
                    colors["tones"][k] = v
                else:
                    warnings.append(f"tones.{k}: {data['tones'][k]!r} isn't a hex colour")

    if "syntax" in data:
        if isinstance(data["syntax"], dict):
            for k, v in data["syntax"].items():
                if k not in SYNTAX_KEYS:
                    warnings.append(f"syntax.{k} isn't a known highlight (expected one of {', '.join(SYNTAX_KEYS)})")
                    continue
                h = _hex(v)
                if h:
                    colors["syntax"][k] = h
                else:
                    warnings.append(f"syntax.{k}: {v!r} isn't a hex colour")
        else:
            warnings.append("syntax should be a list of name: colour lines")
    if "heading-scale" in data:
        hs = data["heading-scale"]
        try:
            vals = [float(x) for x in hs]
            if len(vals) != 6 or not all(0.5 <= x <= 4 for x in vals):
                raise ValueError
            colors["heading-scale"] = vals
        except (TypeError, ValueError):
            warnings.append("heading-scale needs 6 numbers between 0.5 and 4, for # through ######")
    # Fill in highlights the theme doesn't set. A theme that changes its main
    # colours without its own syntax colours gets highlights to match them.
    own = set((data.get("syntax") or {}) if isinstance(data.get("syntax"), dict) else {})
    inherited = set(base.colors.get("syntax") or {}) if parent_slug or slug in BUILTIN else set()
    defaults = syntax_defaults(colors)
    for k in SYNTAX_KEYS:
        if k not in own and k not in inherited:
            colors["syntax"][k] = defaults[k]

    for fg, bg, minimum in (("text", "background", 4.5), ("text", "card", 4.5),
                            ("muted", "card", 3.0), ("on-accent", "accent", 3.0)):
        ratio = contrast(colors[fg], colors[bg])
        if ratio < minimum:
            warnings.append(f"{fg} on {bg} has low contrast ({ratio:.1f}:1); it may be hard to read")

    return Theme(slug, str(data.get("name") or slug.title()), mode, colors, warnings)


def _copy_colors(src: dict[str, Any]) -> dict[str, Any]:
    """A copy of a theme's colours that can be changed without changing the original."""
    out = {k: src[k] for k in COLOR_KEYS}
    out["shades"] = list(src["shades"])
    out["tracker-colors"] = list(src["tracker-colors"])
    out["tones"] = dict(src["tones"])
    out["syntax"] = dict(src.get("syntax") or {})
    out["heading-scale"] = list(src.get("heading-scale") or DEFAULT_HEADING_SCALE)
    return out


def _hex(v: Any) -> str | None:
    """A colour as #RRGGBB in capitals, or None if it isn't a colour code."""
    s = str(v).strip()
    if not HEX_RE.match(s):
        return None
    if len(s) == 4:
        s = "#" + "".join(c * 2 for c in s[1:])
    return s.upper()


def _luminance(hex_color: str) -> float:
    """How bright a colour looks, from 0 (black) to 1 (white), as used for contrast."""
    h = hex_color.lstrip("#")
    def ch(c: str) -> float:
        """One colour channel's brightness, adjusted the way the eye sees it."""
        x = int(c, 16) / 255
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = ch(h[0:2]), ch(h[2:4]), ch(h[4:6])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """How easy two colours are to tell apart, from 1 (the same) to 21 (black on white)."""
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)

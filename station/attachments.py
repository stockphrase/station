"""Files attached to days.

A file added to a day is copied into an attachments folder, filed by year and
month, and the day's note lists it:

    attachments:
    - '[[attachments/2026/12/photo.jpg]]'      when the journal is in an Obsidian vault
    - attachments/2026/12/photo.jpg            otherwise, relative to the journal folder

Inside a vault the references are Obsidian links, written from the vault's
top folder, so Obsidian shows them as links in the note's properties. The
folder is `attachments` at the top of the vault (or of the journal), unless
settings.yaml names another under attachments_folder.
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .journal import Journal

IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".bmp"}
WIKI_RE = re.compile(r"^!?\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]$")


def find_vault(start: Path) -> Path | None:
    """The Obsidian vault a folder is in: the nearest folder above it with .obsidian."""
    p = start.resolve()
    for folder in (p, *p.parents):
        if (folder / ".obsidian").is_dir():
            return folder
    return None


class Attachments:
    def __init__(self, journal: "Journal"):
        self.j = journal
        self.vault = find_vault(journal.entries_dir) if journal.entries_dir.exists() else None
        base = self.vault or journal.root
        name = str(journal.settings.get("attachments_folder") or "attachments").strip()
        folder = Path(name).expanduser()
        self.folder = folder if folder.is_absolute() else base / folder
        self.base = base

    # ---- adding --------------------------------------------------------------

    def _target(self, d: dt.date, filename: str) -> Path:
        name = Path(filename).name
        name = re.sub(r"[\x00-\x1f/\\\\:*?\"<>|]", "_", name).strip(" .") or "file"
        folder = self.folder / f"{d.year:04d}" / f"{d.month:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        stem, suffix = Path(name).stem, Path(name).suffix
        target, n = folder / name, 1
        while target.exists():
            n += 1
            target = folder / f"{stem} {n}{suffix}"
        return target

    def add_path(self, d: dt.date, src: Path) -> str:
        """Copy a file from elsewhere on the computer; returns its reference."""
        src = Path(src).expanduser()
        if not src.is_file():
            raise ValueError(f"there's no file at {src}")
        target = self._target(d, src.name)
        shutil.copy2(src, target)
        return self.ref(target)

    def add_bytes(self, d: dt.date, filename: str, chunks) -> str:
        """Save a file sent from the page, given as an iterable of byte chunks."""
        target = self._target(d, filename)
        try:
            with open(target, "wb") as f:
                for chunk in chunks:
                    f.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return self.ref(target)

    # ---- references ----------------------------------------------------------

    def ref(self, path: Path) -> str:
        try:
            rel = path.resolve().relative_to(self.base.resolve()).as_posix()
        except ValueError:
            return str(path)
        return f"[[{rel}]]" if self.vault else rel

    def resolve(self, ref: str) -> Path | None:
        """The file a reference points to, if it's inside the journal or vault."""
        ref = str(ref).strip()
        m = WIKI_RE.match(ref)
        if m:
            ref = m.group(1).strip()
        p = Path(ref).expanduser()
        if not p.is_absolute():
            p = (self.vault or self.j.root) / p
            if not p.exists() and self.vault and m:
                # Obsidian also finds a link by its file name alone.
                found = next(self.vault.rglob(Path(ref).name), None)
                p = found or p
        p = p.resolve()
        if not any(_inside(p, root) for root in self.roots()):
            return None
        return p

    def roots(self) -> list[Path]:
        return [r.resolve() for r in {self.folder, self.j.root, self.vault or self.j.root} if r]

    def info(self, ref: str) -> dict:
        p = self.resolve(ref)
        m = WIKI_RE.match(str(ref).strip())
        name = Path(m.group(1) if m else str(ref)).name
        out = {"ref": ref, "name": name, "image": Path(name).suffix.lower() in IMAGE_TYPES,
               "exists": bool(p and p.is_file())}
        if out["exists"]:
            out["uri"] = p.as_uri()
            out["size"] = p.stat().st_size
        return out

    def link_text(self, ref: str) -> str:
        """How to mention an attachment in the note's writing."""
        info = self.info(ref)
        m = WIKI_RE.match(str(ref).strip())
        if m:
            return ("!" if info["image"] else "") + f"[[{m.group(1)}]]"
        label = Path(info["name"]).stem or info["name"]
        return f"[{label}]({info.get('uri') or ref})"


def _inside(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False

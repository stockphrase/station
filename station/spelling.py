"""Spellchecking from the system's Hunspell dictionaries.

Pop!_OS, like most Linux systems, keeps the dictionaries that Firefox and
LibreOffice use in /usr/share/hunspell. Each language is a .dic file of base
words with flags, and an .aff file of rules that turn a flagged word into its
other forms (plurals, past tenses, possessives). This reads both and keeps
every form in a set, so checking a word is a lookup.

Words you add are kept in dictionary.txt in the journal folder, one per line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SEARCH = [Path("/usr/share/hunspell"), Path("/usr/share/myspell"), Path("/usr/share/myspell/dicts"),
          Path.home() / ".local/share/hunspell"]


def available() -> dict[str, Path]:
    """Installed languages, such as {"en_US": Path("/usr/share/hunspell/en_US.dic")}."""
    out: dict[str, Path] = {}
    for folder in SEARCH:
        if folder.is_dir():
            for dic in sorted(folder.glob("*.dic")):
                if dic.with_suffix(".aff").exists() and re.match(r"^[a-z]{2,3}(_[A-Z]{2})?$", dic.stem):
                    out.setdefault(dic.stem, dic)
    return out


@dataclass
class Rule:
    """One rule from a dictionary's .aff file: what to cut off a word, what to add, and when it
    applies."""
    strip: str
    add: str
    condition: re.Pattern


class Dictionary:
    """Every word form in one language's dictionary, ready for checking and suggestions."""
    def __init__(self, dic: Path):
        """Read a language's .dic and .aff files."""
        self.words: set[str] = set()
        self.nosuggest: set[str] = set()
        self.rep: list[tuple[str, str]] = []
        self.try_chars = "esianrtolcdugmfphbyvkw'"
        self._load(dic.with_suffix(".aff"), dic)

    # ---- reading ---------------------------------------------------------

    def _load(self, aff: Path, dic: Path) -> None:
        """Read the rules from the .aff file, then use them to make every form of every word in
        the .dic file."""
        pfx: dict[str, tuple[bool, list[Rule]]] = {}
        sfx: dict[str, tuple[bool, list[Rule]]] = {}
        nosuggest_flag = None
        for line in aff.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if not parts or parts[0].startswith("#"):
                continue
            kind = parts[0]
            if kind == "TRY" and len(parts) > 1:
                self.try_chars = parts[1]
            elif kind == "NOSUGGEST" and len(parts) > 1:
                nosuggest_flag = parts[1]
            elif kind == "REP" and len(parts) == 3:
                self.rep.append((parts[1].replace("_", " "), parts[2].replace("_", " ")))
            elif kind in ("PFX", "SFX") and len(parts) >= 4:
                table = pfx if kind == "PFX" else sfx
                flag = parts[1]
                if len(parts) == 4 and parts[3].isdigit():          # header: SFX D Y 4
                    table[flag] = (parts[2] == "Y", [])
                elif flag in table and len(parts) >= 5:              # rule: SFX D y ied [^aeiou]y
                    strip = "" if parts[2] == "0" else parts[2]
                    add = "" if parts[3] == "0" else parts[3].split("/")[0]
                    cond = parts[4]
                    pattern = "^" + cond if kind == "PFX" else cond + "$"
                    try:
                        table[flag][1].append(Rule(strip, add, re.compile("." if cond == "." else pattern)))
                    except re.error:
                        continue
        lines = dic.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[1:]:
            word, _, flags = line.strip().partition("/")
            flags = flags.split()[0] if flags else ""
            if not word or any(c.isdigit() for c in word):
                continue
            forms = {word}
            suffixed: list[tuple[str, bool]] = []
            for f in flags:
                if f in sfx:
                    cross, rules = sfx[f]
                    for r in rules:
                        if word.endswith(r.strip) and r.condition.search(word):
                            new = (word[: len(word) - len(r.strip)] if r.strip else word) + r.add
                            forms.add(new)
                            suffixed.append((new, cross))
            for f in flags:
                if f in pfx:
                    cross, rules = pfx[f]
                    for r in rules:
                        bases = [word] + [w for w, c in suffixed if c and cross]
                        for base in bases:
                            if base.startswith(r.strip) and r.condition.search(base):
                                forms.add(r.add + base[len(r.strip):])
            self.words |= forms
            if nosuggest_flag and nosuggest_flag in flags:
                self.nosuggest |= forms

    # ---- checking --------------------------------------------------------

    def check(self, word: str, extra: set[str] = frozenset()) -> bool:
        """True if a word is spelled right (allowing for capitals, apostrophes, hyphens and your
        own words)."""
        w = word.replace("’", "'").strip("'")
        if not w or any(c.isdigit() for c in w) or len(w) == 1:
            return True
        if "-" in w:
            return all(self.check(p, extra) for p in w.split("-") if p)
        for form in (w, w.lower(), w.capitalize()):
            if form in self.words or form in extra:
                # A lowercase dictionary word can be capitalised or in capitals;
                # a capitalised one (a name) must keep its capital.
                if form == w or w[0].isupper():
                    return True
        if w.endswith("'s") and self.check(w[:-2], extra):
            return True
        return False

    def suggest(self, word: str, extra: set[str] = frozenset(), limit: int = 6) -> list[str]:
        """Likely corrections for a misspelled word, most likely first."""
        w = word.replace("’", "'")
        low = w.lower()
        def ok(c: str) -> bool:
            """True if a suggestion is a real word (or two real words) that may be suggested."""
            if " " in c:
                return all(ok(p) for p in c.split())
            return (c in self.words or c in extra) and c not in self.nosuggest
        seen: list[str] = []

        def add(c: str):
            """Add a suggestion, unless it's already there or is the word itself."""
            if c not in seen and c != low:
                seen.append(c)

        for a, b in self.rep:                              # common misspellings first
            if a in low:
                c = low.replace(a, b)
                if ok(c) or ok(c.capitalize()):
                    add(c if ok(c) else c.capitalize())
        # Typos are most often two letters swapped, then a letter missing or
        # extra, then a wrong letter, so suggestions come in that order.
        first = self._edits(low)
        ranked = sorted(first.items(), key=lambda kv: (kv[1], kv[0][:1] != low[:1], kv[0]))
        for c, _ in ranked:
            if ok(c):
                add(c)
            elif ok(c.capitalize()):
                add(c.capitalize())
        if len(seen) < 3 and len(low) <= 14:
            for e in list(first):
                for c in self._edits(e):
                    if ok(c):
                        add(c)
                if len(seen) >= limit * 2:
                    break
        out = seen[:limit]
        if w[:1].isupper():
            out = [c[:1].upper() + c[1:] for c in out]
        if w.isupper() and len(w) > 1:
            out = [c.upper() for c in out]
        return out

    def _edits(self, w: str) -> dict[str, int]:
        """Every string one edit away, with how likely that kind of typo is (lower is likelier)."""
        letters = "".join(c for c in self.try_chars.lower() if c.isalpha() or c == "'")
        splits = [(w[:i], w[i:]) for i in range(len(w) + 1)]
        out: dict[str, int] = {}
        def put(c: str, rank: int):
            """Note a possible correction, keeping the likeliest kind of typo if it's found
            twice."""
            if c not in out or rank < out[c]:
                out[c] = rank
        for a, b in splits:
            if len(b) > 1:
                put(a + b[1] + b[0] + b[2:], 0)          # two letters swapped
            if b:
                put(a + b[1:], 1)                       # an extra letter
            for c in letters:
                put(a + c + b, 1)                       # a missing letter
                if b:
                    put(a + c + b[1:], 2)               # a wrong letter
            if a and b and a in self.words and b in self.words:
                put(a + " " + b, 3)                     # two words run together (least likely)
        out.pop(w, None)
        return out


_cache: dict[str, Dictionary] = {}


def load(language: str) -> Dictionary | None:
    """A language's dictionary, read once and then kept."""
    if language in _cache:
        return _cache[language]
    path = available().get(language)
    if path is None:
        return None
    _cache[language] = Dictionary(path)
    return _cache[language]


# Words Station itself uses, which dictionaries tend not to have.
BUILTIN = {"todo", "todos", "Todo", "Todos"}


def personal_words(root: Path) -> set[str]:
    """Your own words from dictionary.txt, plus a few Station uses (like 'todo')."""
    f = root / "dictionary.txt"
    if not f.exists():
        return set(BUILTIN)
    return BUILTIN | {l.strip() for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}


def add_personal(root: Path, word: str) -> None:
    """Add a word to dictionary.txt."""
    word = word.strip().replace("’", "'")
    if not word or len(word) > 60 or any(c.isspace() for c in word):
        raise ValueError("that can't be added to the dictionary")
    f = root / "dictionary.txt"
    words = personal_words(root) - BUILTIN if word not in BUILTIN else personal_words(root)
    if word in words:
        return
    header = "" if f.exists() else "# Words added to Station's spellcheck, one per line.\n"
    with open(f, "a", encoding="utf-8") as out:
        out.write(header + word + "\n")

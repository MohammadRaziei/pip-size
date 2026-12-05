"""
Read pip requirements files (``-r requirements.txt``).

Supported: one requirement per line, comments, ``\\`` line continuation, ``-r other.txt``
includes (relative to the including file), per-line ``--hash=...`` options and environment
markers (evaluated by the resolver). Options that do not change what gets downloaded are
ignored; things that cannot be sized from PyPI metadata (direct URLs, local paths, editable
installs) are skipped with a warning instead of failing the whole file.
"""

from __future__ import annotations

import logging
import re
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement

from .errors import RequirementsFileError

log = logging.getLogger(__name__)

_COMMENT   = re.compile(r"(^|\s+)#.*$")
_REQ_OPTS  = re.compile(r"\s+--[A-Za-z]")                 # ` --hash=sha256:...` ends the requirement
_INCLUDE   = {"-r", "--requirement"}
_CONSTRAIN = {"-c", "--constraint"}
_EDITABLE  = {"-e", "--editable"}
_INDEX     = {"-i", "--index-url", "--extra-index-url", "-f", "--find-links"}
_FLAGS     = {                                              # harmless for sizing
    "--no-index", "--pre", "--prefer-binary", "--require-hashes", "--trusted-host",
    "--no-binary", "--only-binary", "--use-feature", "--no-deps", "--no-cache-dir",
}


@dataclass
class ParsedRequirements:
    requirements: list[Requirement] = field(default_factory=list)
    warnings:     list[str]         = field(default_factory=list)


def parse_requirements_file(path: str) -> ParsedRequirements:
    """Parse *path* (``-`` reads stdin) and every file it includes with ``-r``."""
    parsed = ParsedRequirements()
    _read(path, parsed, chain=())
    return parsed


def _read(path: str, parsed: ParsedRequirements, chain: tuple[Path, ...]) -> None:
    if path == "-":
        text, origin, base = sys.stdin.read(), "stdin", Path.cwd()
    else:
        file = Path(path)
        resolved = file.resolve()
        if resolved in chain:
            raise RequirementsFileError(f"{path}: recursive -r inclusion")
        try:
            text = file.read_text(encoding="utf-8")
        except OSError as exc:
            raise RequirementsFileError(f"cannot read requirements file {path!r}: {exc}") from exc
        origin, base, chain = path, file.parent, chain + (resolved,)

    for lineno, line in _logical_lines(text):
        where = f"{origin}:{lineno}"
        if line.startswith("-"):
            _option(line, where, base, parsed, chain)
        else:
            _requirement(line, where, parsed)


def _logical_lines(text: str):
    """Yield (first_line_number, line) with continuations joined and comments removed."""
    pending, start = "", 0
    for number, raw in enumerate(text.splitlines(), 1):
        if not pending:
            start = number
        if raw.rstrip().endswith("\\"):
            pending += raw.rstrip()[:-1] + " "
            continue
        line = _COMMENT.sub("", pending + raw).strip()
        pending = ""
        if line:
            yield start, line
    if pending.strip():
        line = _COMMENT.sub("", pending).strip()
        if line:
            yield start, line


def _option(line: str, where: str, base: Path, parsed: ParsedRequirements, chain: tuple[Path, ...]) -> None:
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        raise RequirementsFileError(f"{where}: cannot parse {line!r}: {exc}") from exc
    flag, _, inline = tokens[0].partition("=")
    value = inline or (tokens[1] if len(tokens) > 1 else "")
    if len(flag) > 2 and not flag.startswith("--"):          # -rfile.txt
        flag, value = flag[:2], tokens[0][2:]

    if flag in _INCLUDE:
        if not value:
            raise RequirementsFileError(f"{where}: {flag} needs a file name")
        target = value if value == "-" or Path(value).is_absolute() else str(base / value)
        _read(target, parsed, chain)
    elif flag in _CONSTRAIN:
        parsed.warnings.append(f"{where}: constraints file ignored ({value})")
    elif flag in _EDITABLE:
        parsed.warnings.append(f"{where}: editable install ignored ({value})")
    elif flag in _INDEX:
        parsed.warnings.append(f"{where}: {flag} ignored, sizes always come from PyPI")
    elif flag in _FLAGS:
        log.debug("%s: ignoring option %s", where, flag)
    else:
        parsed.warnings.append(f"{where}: unsupported option {flag} ignored")


def _requirement(line: str, where: str, parsed: ParsedRequirements) -> None:
    text = _REQ_OPTS.split(line, maxsplit=1)[0].strip()
    if _is_path_or_url(text):
        parsed.warnings.append(f"{where}: {text!r} is a path or URL and cannot be sized from PyPI, skipped")
        return
    try:
        req = Requirement(text)
    except InvalidRequirement as exc:
        raise RequirementsFileError(f"{where}: invalid requirement {text!r}: {exc}") from exc
    if req.url:
        parsed.warnings.append(f"{where}: {req.name!r} is a direct URL reference and cannot be sized from PyPI, skipped")
        return
    parsed.requirements.append(req)


def _is_path_or_url(text: str) -> bool:
    return (
        text.startswith((".", "/", "~"))
        or "://" in text
        or text.lower().endswith((".whl", ".tar.gz", ".zip", ".tgz"))
    )

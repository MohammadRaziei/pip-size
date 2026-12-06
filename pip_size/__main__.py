"""
pip-size: Calculate the real download size of a PyPI package and its dependencies.
No downloads. No pip subprocess. Pure PyPI JSON API + packaging.

Usage:
    pip-size "requests"
    pip-size ./dist/mypkg-1.0-py3-none-any.whl          # local wheel: size + METADATA read from the file
    pip-size "requests" --no-deps
    pip-size "requests==2.31.0"
    pip-size "requests" --all-extras
    pip-size "requests" -v                               # trace the steps on stderr, like curl -v
    pip-size "requests" -vv                              # ... plus HTTP requests, wheel scoring, cache
    pip-size "requests" --no-cache
    pip-size --clear-cache

Skipping (kept in the tree, shown with their size, not counted in the total):
    pip-size "fastapi" --skip numpy,pandas --skip "nvidia-*"
    pip-size "fastapi" --skip-installed
    pip freeze | pip-size "fastapi" --skip-file -

Proxy support:
    pip-size "requests" --proxy http://user:pass@host:8080
    pip-size "requests" --proxy socks5://user:pass@host:1080
    HTTP_PROXY=http://host:8080  pip-size "requests"          # env var fallback
    ALL_PROXY=socks5://host:1080 pip-size "requests"
"""

import sys
import logging
import argparse

from . import Cache, PipSize, trace
from .api import FORMATS
from .__about__ import __version__

log = logging.getLogger("pip_size")

# ─────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────

def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive integer")
    return value


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Calculate real download size of a PyPI package. Zero downloads."
    )
    parser.add_argument(
        "packages",
        nargs="*",
        metavar="package",
        help='a requirement ("requests", "requests==2.31.0", "requests[security]") '
             'or the path to a local .whl file (optionally "x.whl[extra]"), or a source to build a wheel from first: a project directory, an sdist archive, or a VCS URL ("git+https://..."). '
             'Give several, separated by spaces, to size each one on its own, side by side '
             '("mmdr mermaidx", or two versions: "mermaidx==0.11.0 mermaidx==0.10.0"); '
             'quote one that contains < or > ("flask>=3")',
    )
    parser.add_argument(
        "-r", "--requirement",
        action="append",
        default=[],
        metavar="FILE",
        help="Size a whole requirements file, like pip install -r (repeatable; '-' reads stdin). "
             "Shared dependencies are counted once. Shown as one more result next to any packages given.",
    )
    parser.add_argument("--version", action="version", version=f"pip-size {__version__}")
    parser.add_argument(
        "--no-deps",
        action="store_true",
        help="Show size of the package itself only, without resolving dependencies.",
    )
    parser.add_argument(
        "-a", "--all-extras",
        action="store_true",
        help=(
            "Activate EVERY extra declared by the root package (worst-case install of this "
            "package). Extras of dependencies are activated only when their parent requests "
            "them, like pip. Each extra-gated package is labelled [extra: <name>]."
        ),
    )
    parser.add_argument(
        "--all-extras-deep",
        action="store_true",
        help=(
            "Like --all-extras, but also activate every extra of every dependency at every "
            "level. Unbounded: test/dev extras are included, so the tree can reach thousands "
            "of packages."
        ),
    )
    parser.add_argument(
        "--extras",
        metavar="PATTERNS",
        default=None,
        help=(
            "Comma-separated names or glob patterns of extras to activate on the ROOT package "
            "only, like pkg[extra1,extra2] but with wildcards. Examples: 'test', 'test,dev', "
            "'dev*', '*' (every extra). Can be combined with --all-extras."
        ),
    )
    skipping = parser.add_argument_group(
        "skipping",
        "Skipped dependencies stay in the tree with their size and are tagged [skipped: ...], "
        "but are not added to the total and their own dependencies are not expanded.",
    )
    skipping.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="NAMES",
        help="Comma-separated package names or glob patterns to skip (repeatable), e.g. numpy,'nvidia-*'.",
    )
    skipping.add_argument(
        "--skip-installed",
        action="store_true",
        help="Skip packages already installed in this environment, "
             "when the installed version satisfies the requirement.",
    )
    skipping.add_argument(
        "--installed-from",
        metavar="PYTHON",
        default=None,
        help="Like --skip-installed, but inspect the environment of this python executable "
             "(e.g. /opt/venv/bin/python). Implies --skip-installed.",
    )
    skipping.add_argument(
        "--skip-file",
        action="append",
        default=[],
        metavar="FILE",
        help="Skip every package listed in a pip-freeze / requirements file (repeatable). "
             "Use '-' to read the list from stdin.",
    )
    parser.add_argument(
        "--proxy",
        metavar="URL",
        default=None,
        help=(
            "Proxy URL for all PyPI requests; overrides the HTTPS_PROXY / HTTP_PROXY / ALL_PROXY "
            "environment variables. Examples: http://user:pass@host:8080, socks5://host:1080 "
            "(SOCKS4 is not supported)."
        ),
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass cache and always fetch fresh data from PyPI.",
    )
    parser.add_argument(
        "--clear-cache",
        action="store_true",
        help=f"Delete all cached PyPI responses and exit.  (cache dir: {Cache.directory()})",
    )
    parser.add_argument(
        "--bytes",
        action="store_true",
        help="Report all sizes in raw bytes instead of human-readable units.",
    )
    parser.add_argument(
        "--format",
        choices=FORMATS,
        help="What to print: tree (default), list (one line per package, like ls -l: own size, then the "
             "path 'requests / urllib3==2.8.0'), json (the full tree) or total (only the total size).",
    )
    parser.add_argument(
        "--sort",
        choices=("tree", "size", "name"),
        help="Order of the list format: tree (default), size (largest first) or name. Implies --format list.",
    )
    parser.add_argument(
        "--top",
        type=_positive_int,
        metavar="N",
        help="Show only the N largest packages of the list format (implies --format list and --sort size).",
    )

    parser.add_argument(
        "-v", "--verbose",
        action="count",
        default=0,
        help="Trace the resolution steps on stderr, in the style of curl -v ('* ...' lines). "
             "Repeat (-vv) to add HTTP requests, wheel scoring, marker evaluation and cache hits.",
    )
    parser.add_argument(
        "--extra-verbose",
        action="store_true",
        help="Same as -vv.",
    )

    args = parser.parse_args()

    verbosity = max(args.verbose, 2 if args.extra_verbose else 0)
    if verbosity:
        trace.enable(logging.DEBUG if verbosity >= 2 else logging.INFO)
    else:
        logging.basicConfig(level=logging.WARNING)

    if args.clear_cache:
        removed = Cache.clear()
        print(f"🗑  Cache cleared — {removed} file(s) removed.  ({Cache.directory()})")
        sys.exit(0)

    fmt = args.format
    if (args.sort or args.top) and fmt not in (None, "list"):
        parser.error(f"--sort and --top only apply to the list format, not {fmt}")
    if fmt is None and (args.sort or args.top):
        fmt = "list"
    if not args.packages and not args.requirement:
        parser.error("a package or -r/--requirement FILE is required")

    try:
        extras_filter = None
        if args.extras:
            extras_filter = {p.strip() for p in args.extras.split(",") if p.strip()}

        ok = PipSize(
            no_deps       = args.no_deps,
            all_extras    = args.all_extras,
            all_extras_deep = args.all_extras_deep,
            extras_filter = extras_filter,
            use_cache     = not args.no_cache,
            proxy         = args.proxy,
            format        = fmt or "tree",
            sort          = args.sort,
            top           = args.top,
            as_bytes      = args.bytes,
            skip          = args.skip,
            skip_installed= args.skip_installed,
            skip_files    = args.skip_file,
            installed_from= args.installed_from,
            requirements  = args.requirement,
        ).run(args.packages[0] if len(args.packages) == 1 else args.packages or None)
        if not ok:
            sys.exit(1)
    except RuntimeError as exc:
        print(f"\n❌ Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

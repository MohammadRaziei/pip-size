"""
Public API.

    import pip_size

    res = pip_size.resolve("requests")                       # sync
    res = await pip_size.resolve_async("requests")           # async
    res = pip_size.resolve("./dist/mypkg-1.0-py3-none-any.whl")

    res.total_size            # bytes to download (skipped packages not counted)
    res.skipped_size          # bytes of the skipped packages
    for pkg in res.packages:  # whole tree, root first
        print(pkg.name, pkg.version, pkg.size, pkg.skipped)

    # Skip what is already there. Skipped packages stay in the tree, marked, with their size.
    res = pip_size.resolve("fastapi", skip=["numpy", "nvidia-*"])
    res = pip_size.resolve("fastapi", skip_installed=True)
    res = pip_size.resolve("fastapi", skip_files=["frozen.txt"])         # pip freeze output
    res = pip_size.resolve("fastapi", skip_installed=True, installed_from="/opt/venv/bin/python")
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from typing import Callable, Iterable

from packaging.requirements import InvalidRequirement, Requirement

from .build import build_wheel, parse_source_spec
from .cache import Cache
from .client import PyPIClient, resolve_proxy_url
from .errors import PipSizeError, ResolutionError
from .models import Resolution
from .printer import Printer
from .requirements import parse_requirements_file
from .resolver import DependencyResolver
from .skip import SkipRules
from .wheel import parse_wheel_spec, read_wheel

log = logging.getLogger(__name__)


def _as_set(values: str | Iterable[str] | None) -> set[str] | None:
    if not values:
        return None
    items = [values] if isinstance(values, str) else list(values)
    out = {tok.strip() for item in items for tok in item.split(",") if tok.strip()}
    return out or None


async def resolve_async(
    spec:           str | os.PathLike[str] | Requirement | None = None,
    *,
    requirements:   str | os.PathLike[str] | Iterable[str | os.PathLike[str]] = (),
    no_deps:        bool                         = False,
    all_extras:     bool                         = False,
    all_extras_deep: bool                        = False,
    extras:         str | Iterable[str] | None   = None,
    skip:           str | Iterable[str]          = (),
    skip_installed: bool                         = False,
    skip_files:     Iterable[str]                = (),
    installed_from: str | None                   = None,
    skip_rules:     SkipRules | None             = None,
    use_cache:      bool                         = True,
    proxy:          str | None                   = None,
    progress:       Callable[[str], None] | None = None,
) -> Resolution:
    """
    Resolve *spec* and return a Resolution. Nothing is printed unless *progress* is given.

    spec            a requirement ("requests", "requests==2.31.0", "requests[security]"),
                    a Requirement, the path to a local .whl (optionally "x.whl[extra]"), or a
                    source to build a wheel from first: a project directory, an sdist archive,
                    or a VCS URL ("git+https://...", "name @ git+https://...")
    requirements    requirements file(s) to resolve together, like ``pip install -r`` ("-" = stdin).
                    The result is a group node holding every requested package; a package needed
                    by several of them is counted once. Can be combined with a plain *spec*.
    no_deps         only the package itself
    all_extras      activate every extra declared by the ROOT package
    all_extras_deep also activate every extra of every dependency (unbounded: can resolve thousands of packages)
    extras          glob patterns for extras of the ROOT package ("test", "dev*", "*")
    skip            names / glob patterns to keep in the tree but not count
    skip_installed  also skip packages installed in this environment (version must satisfy the requirement)
    skip_files      pip-freeze / requirements files whose packages are skipped ("-" = stdin)
    installed_from  python executable whose environment --skip_installed inspects
    skip_rules      a prebuilt SkipRules (overrides the four skip arguments above)

    Raises ResolutionError if the root package (or, with *requirements*, any requested package)
    cannot be resolved, RequirementsFileError if a requirements file is unreadable or invalid.
    """
    files = _as_paths(requirements)
    if spec is None and not files:
        raise ResolutionError("no package given")
    rules = skip_rules or SkipRules.build(
        names=skip, skip_installed=skip_installed, freeze_files=skip_files, python=installed_from,
    )
    extras_filter = _as_set(extras)

    if files:
        return await _resolve_requirements(
            spec, files, rules=rules, extras_filter=extras_filter, no_deps=no_deps,
            all_extras=all_extras, all_extras_deep=all_extras_deep, use_cache=use_cache,
            proxy=proxy, progress=progress,
        )

    wheel = None
    req   = None
    wheel_extras: set[str] = set()
    if isinstance(spec, Requirement):
        req = spec
    else:
        text   = os.fspath(spec)
        parsed = parse_wheel_spec(text)
        if parsed is not None:
            path, wheel_extras = parsed
            wheel = read_wheel(path)                # raises WheelError (a PipSizeError)
        else:
            source = parse_source_spec(text)               # raises BuildError for a bad path
            if source is not None:
                wheel = await build_wheel(source, progress=progress)
                wheel_extras = source.extras
            else:
                try:
                    req = Requirement(text)
                except InvalidRequirement as exc:
                    raise ResolutionError(f"Invalid requirement {text!r}: {exc}") from exc

    async with PyPIClient(proxy=proxy, use_cache=use_cache) as client:
        resolver = DependencyResolver(
            client        = client,
            all_extras    = all_extras,
            all_extras_deep = all_extras_deep,
            extras_filter = extras_filter,
            no_deps       = no_deps,
            skip          = rules,
            progress      = progress,
        )
        if wheel is not None:
            root = await resolver.resolve_wheel(wheel, wheel_extras)
        elif req is not None:
            root = await resolver.resolve(req)
        else:  # pragma: no cover - the branches above always set one of them
            raise ResolutionError("no package given")

    return Resolution(root=root, conflicts=resolver.conflicts, warnings=resolver.warnings)


def _as_paths(values: str | os.PathLike[str] | Iterable[str | os.PathLike[str]]) -> list[str]:
    if isinstance(values, (str, os.PathLike)):
        return [os.fspath(values)]
    return [os.fspath(v) for v in values]


async def _resolve_requirements(
    spec:  str | os.PathLike[str] | Requirement | None,
    files: list[str],
    *,
    rules:           SkipRules,
    extras_filter:   set[str] | None,
    no_deps:         bool,
    all_extras:      bool,
    all_extras_deep: bool,
    use_cache:       bool,
    proxy:           str | None,
    progress:        Callable[[str], None] | None,
) -> Resolution:
    """The ``requirements=`` branch of resolve_async: one group node for all requested packages."""
    entries: list[Requirement] = []
    warnings: list[str] = []

    if spec is not None:
        if isinstance(spec, Requirement):
            entries.append(spec)
        else:
            text = os.fspath(spec)
            if parse_wheel_spec(text) is not None or parse_source_spec(text) is not None:
                raise ResolutionError(
                    f"{text!r} is a wheel or source path and cannot be combined with a requirements file; "
                    "resolve it on its own"
                )
            try:
                entries.append(Requirement(text))
            except InvalidRequirement as exc:
                raise ResolutionError(f"Invalid requirement {text!r}: {exc}") from exc

    for path in files:
        parsed = parse_requirements_file(path)
        entries.extend(parsed.requirements)
        warnings.extend(parsed.warnings)
    if not entries:
        raise ResolutionError(f"no requirements found in {', '.join(files)}")

    label = ("stdin" if files[0] == "-" else files[0]) if spec is None and len(files) == 1 else "requirements"
    async with PyPIClient(proxy=proxy, use_cache=use_cache) as client:
        resolver = DependencyResolver(
            client          = client,
            all_extras      = all_extras,
            all_extras_deep = all_extras_deep,
            extras_filter   = extras_filter,
            no_deps         = no_deps,
            skip            = rules,
            progress        = progress,
        )
        group = await resolver.resolve_requirements(entries, label)
    return Resolution(root=group, conflicts=resolver.conflicts, warnings=warnings + resolver.warnings)


def _require_no_running_loop(name: str) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    raise RuntimeError(
        f"{name}() cannot be called from a running event loop (async code, Jupyter, ...). "
        "Use `await pip_size.resolve_async(...)` there instead."
    )


def resolve(spec: str | os.PathLike[str] | Requirement | None = None, **kwargs) -> Resolution:
    """
    Synchronous wrapper around :func:`resolve_async` (same arguments).

    Not usable from inside a running event loop (async code, Jupyter): call
    ``await resolve_async(...)`` there.
    """
    _require_no_running_loop("resolve")
    return asyncio.run(resolve_async(spec, **kwargs))


FORMATS = ("tree", "list", "json", "total")


class PipSize:
    """
    The command-line behaviour as a class: resolve, then print a tree / JSON / a bare number.

    Sync usage:
        PipSize(no_deps=True).run("requests==2.31.0")

    Async usage:
        await PipSize().run_async("requests")

    For programmatic use prefer :func:`resolve`, which returns data instead of printing.
    """

    def __init__(
        self,
        no_deps:        bool                = False,
        all_extras:     bool                = False,
        all_extras_deep: bool               = False,
        extras_filter:  set[str] | None     = None,
        use_cache:      bool                = True,
        proxy:          str | None          = None,
        format:         str | None          = None,
        quiet:          bool                = False,
        as_bytes:       bool                = False,
        as_json:        bool                = False,
        sort:           str | None          = None,
        top:            int | None          = None,
        skip:           str | Iterable[str] = (),
        skip_installed: bool                = False,
        skip_files:     Iterable[str]       = (),
        installed_from: str | None          = None,
        requirements:   Iterable[str]       = (),
    ) -> None:
        self.no_deps        = no_deps
        self.all_extras     = all_extras
        self.all_extras_deep = all_extras_deep
        self.extras_filter  = extras_filter
        self.use_cache      = use_cache
        self.proxy          = proxy
        if format is None:                                 # the older flags still choose the format
            format = ("json" if as_json else "total" if quiet
                      else "list" if (sort is not None or top is not None) else "tree")
        if format not in FORMATS:
            raise ValueError(f"format must be one of {', '.join(FORMATS)}, not {format!r}")
        self.format         = format
        self.as_bytes       = as_bytes
        self.sort           = sort
        self.top            = top
        self.skip           = skip
        self.skip_installed = skip_installed
        self.skip_files     = list(skip_files)
        self.installed_from = installed_from
        self.requirements   = _as_paths(requirements)

    def run(self, package_spec: str | None = None) -> bool:
        """Run synchronously. Returns True if everything was resolved."""
        _require_no_running_loop("PipSize.run")
        return asyncio.run(self.run_async(package_spec))

    async def run_async(self, package_spec: str | None = None) -> bool:
        machine = self.format in ("json", "total")    # stdout must stay clean
        printer = Printer(as_bytes=self.as_bytes)

        self._log_header(package_spec)
        log.debug("cache dir: %s", Cache.directory())

        try:
            res = await resolve_async(
                package_spec,
                no_deps        = self.no_deps,
                all_extras     = self.all_extras,
                all_extras_deep = self.all_extras_deep,
                extras         = self.extras_filter,
                skip           = self.skip,
                skip_installed = self.skip_installed,
                skip_files     = self.skip_files,
                installed_from = self.installed_from,
                requirements   = self.requirements,
                use_cache      = self.use_cache,
                proxy          = self.proxy,
            )
        except PipSizeError as exc:
            if not machine:
                print(f"\n❌ {exc}", file=sys.stderr)
            return False

        log.info("Done, total download size %s", Printer.format_size(res.total_size))

        if self.format == "json":
            printer.print_json(res)
        elif self.format == "total":
            printer.print_quiet(res)
        elif self.format == "list":
            printer.print_list(res, sort=self.sort, top=self.top)
        else:
            printer.print_tree(res)
        return True

    def _log_header(self, package_spec: str | None) -> None:
        """The opening lines of the ``-v`` trace."""
        if package_spec is not None:
            log.info("Resolving '%s'", package_spec)
        if self.requirements:
            log.info("Resolving requirements from %s", ", ".join(self.requirements))
        if not self.use_cache:
            log.info("Cache disabled")
        if self.all_extras_deep:
            log.info("Including all extras, deep")
        elif self.all_extras:
            log.info("Including all extras")
        if self.extras_filter:
            log.info("Extras: %s", ", ".join(sorted(self.extras_filter)))
        if self.skip:
            names = [self.skip] if isinstance(self.skip, str) else list(self.skip)
            log.info("Skipping: %s", ", ".join(names))
        if self.skip_installed or self.installed_from:
            log.info("Skipping installed packages")
        if self.skip_files:
            log.info("Skip files: %s", ", ".join(self.skip_files))
        proxy = resolve_proxy_url(self.proxy)
        if proxy:
            log.info("Using proxy %s", proxy)

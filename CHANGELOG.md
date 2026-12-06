# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions below 1.0 may change the
public API between minor releases.

## [Unreleased]

## [0.7.0] - 2026-12-06

This release adds sizing a whole requirements file and several packages side by side, and changes
the command line's output options. It removes `--json` and `--quiet`: see *Removed* for what to
use instead.

### Added

- **`-r` / `--requirement FILE` sizes a whole requirements file.** All listed packages are resolved together into one tree whose top node is the file, with a combined total in which shared dependencies are counted once. Repeatable, `-` reads stdin, and given next to packages it is one more result, sized as a whole. Every option (`--skip`, `--skip-installed`, `--no-deps`, extras, `--format`) applies to the whole file. Supports comments, `\` continuation, `-r` includes, `--hash`, and environment markers; direct URLs, local paths, `-e`, `-c` and index options are skipped and reported as warnings. If a listed package cannot be resolved, pip-size lists the failing ones and exits with status 1 instead of printing a wrong total.
- **`--format tree|list|json|total` chooses what is printed.** `tree` is the default. `list` prints one line per package, like `ls -l`: the package's own size and its path through the tree (`requests / urllib3==2.8.0`), under a `total` line. `json` and `total` are what `--json` and `--quiet` used to print.
- **`--sort tree|size|name` and `--top N` for the list.** `--top N` keeps the `N` largest packages and says how many were left out. Both imply `--format list`, and `--top` implies `--sort size`; with any other format they are an error.
- **Several packages at once, each sized on its own: `pip-size mmdr mermaidx`.** The positional argument takes any number of requirements, separated by spaces like `pip install`, and prints one result per package, side by side. The same package can be given twice, which makes it a comparison: `pip-size mermaidx==0.11.0 mermaidx==0.10.0 --format total`. `tree` prints one tree after the other, `list` one list per package under a `name==version:` heading, `total` one `size  name==version` line per package, and `json` an array of trees (a single package is still a single object). Wheels and sources can be among them. A single string with several names (`"mmdr mermaidx"`) is an error that tells you to pass them as separate arguments.
- **A `together:` line under `--format total`.** It resolves the packages as one install and says `together: compatible, 1.8 MB in total` (shared packages counted once) or `together: incompatible`, followed by the clash. It is left out for a single package, and when a wheel or source is among them. To get that install as a full tree, use a requirements file.
- **Python API.** `resolve(requirements=...)` and `PipSize(requirements=...)` take requirements files; the result's root is a group node (`PackageInfo.group`, `"group": true` in JSON) that is not counted as a package in `Resolution.packages`. `resolve_many()` / `resolve_many_async()` return one `Resolution` per spec, independently; `resolve()` with a list of specs is one install, with clashes in `Resolution.conflicts`; `PipSize(format=...)` takes the same names as `--format`; and `RequirementsFileError` is raised for an unreadable or invalid requirements file.

### Removed

- **`--json` and `--quiet`.** `--quiet` suggested that it silenced something, when it prints only the total size, so the choice of output now lives in one option. The CLI rejects the old flags with `unrecognized arguments`. To migrate: `--json` becomes `--format json`, `--quiet` becomes `--format total`, and `--quiet --bytes` becomes `--format total --bytes`. The `as_json` and `quiet` arguments of `PipSize` still work.

## [0.6.0] - 2026-12-04

### Added

- **`-v` / `--verbose` prints a `curl -v`-style trace on stderr.** One `* ...` line per step: `* Resolving 'requests'`, `* Selected idna==3.20 (idna-3.20-py3-none-any.whl), required by requests`, `* Done, total download size 647.9 KB`. `-vv` (alias `--extra-verbose`) adds the debug detail, with each HTTP request and its response as `> GET <url>` / `< 200 OK  (0.31s)`. The trace is on stderr, so it can be combined with `--json` and `--quiet`.

### Changed

- **The `🔍 Resolving ...` header and the per-package `✓ name==version → file` lines are no longer printed by default.** They are now the `-v` trace described above, on stderr instead of stdout, so a normal run prints only the tree. `PipSize` follows the command line; the `progress` callback of `resolve()` / `resolve_async()` is unchanged.

## [0.5.0] - 2026-12-04

### Changed

- **HTTP layer moved from `aiohttp` to [`httpp`](https://github.com/mohammadraziei/httpp).** The only runtime dependencies are now `httpp` and `packaging`. HTTP, SOCKS5 and SOCKS5h proxies work out of the box, so the `socks` extra (`aiohttp-socks`) is removed. Error messages (`HTTP 404: Not Found`, `Network error: ...`, `Timeout after 30s`) are unchanged.
- The pytest matrix job in `tests.yml` runs on `ubuntu-24.04` instead of `ubuntu-latest`: `ubuntu-latest` is now 26.04, which has no prebuilt Python 3.9 for `actions/setup-python`.

### Removed

- The `pip-size[socks]` extra. SOCKS4 proxies are no longer supported (httpp accepts `http://`, `socks5://` and `socks5h://`).

## [0.4.0] - 2026-11-09

### Added

- **Build from source.** A project directory, a VCS URL (`git+https://...`), an sdist archive, or a direct reference (`name @ url`) is first built into a wheel and then sized like a local wheel. The root is tagged `[built from source]`; `PackageInfo.built_from`, `LocalWheel.built_from` and a `built_from` JSON field carry the source. Directories are built from a temporary copy, so your tree is not modified. Builds use pip, or `uv` for directories and archives when pip is not installed. Failures raise the new `BuildError`.

## [0.3.1] - 2026-11-08

### Added

- A documentation site built with MkDocs Material (`docs/`, `mkdocs.yml`): getting started, a user guide, the Python API reference, how it works and limitations. It is built on every run and published to GitHub Pages from `master`.

### Changed

- The README is shorter and links to the documentation site.
- The logo moved from `assets/` to `docs/assets/`; the README links to the new location, so the logo on the PyPI page works again.
- CI is one orchestrator workflow, `ci.yml`, that calls `tests.yml`, `docs.yml` and `release.yml`, each of which can also be run on its own from the Actions tab. The `wheel.yml` workflow is gone, so the CI badge URL changed. Releases still start from a `v*` tag.
- The `--extras` and `--proxy` help texts were rewritten: their examples used to run together in `--help` output.

## [0.3.0] - 2026-11-08

### Added

- **Local wheels.** `pip-size ./pkg-1.0-py3-none-any.whl` (and `...whl[extra]`) reads the size and `METADATA` from the file and resolves its dependencies from PyPI.
- **Skipping dependencies.** `--skip`, `--skip-installed`, `--installed-from` and `--skip-file` keep packages in the tree with their size, tagged `[skipped: ...]`, but leave them out of the total.
- **Python API.** `pip_size.resolve()` and `pip_size.resolve_async()` return a `Resolution` (`PackageInfo` tree, `conflicts`, `warnings`) and print nothing. Also `SkipRules`, `read_wheel` / `LocalWheel`, and the `PipSizeError` hierarchy. The package ships `py.typed`. Reference: `docs/python-api.md`.
- `--all-extras-deep`: every extra of every dependency at every level (the previous behaviour of `-a`).
- Version conflicts between requirements in the tree are reported instead of ignored.
- `--version`.
- A 30-second timeout on PyPI requests.

### Changed

- **Breaking:** requires Python 3.9 or newer. 0.2.0 declared 3.7, but the code already used APIs that need 3.9.
- **Breaking:** `-a` / `--all-extras` now activates every extra of the **root package** only, like pip does for `pkg[extra]`. Extras of dependencies are activated only when their parent asks for them. Use `--all-extras-deep` for the old behaviour; on large trees it can resolve thousands of packages.
- **Breaking (library):** the `pip_size.core` module is gone, split into `models`, `cache`, `client`, `selector`, `resolver` and `printer`. Import from the top-level `pip_size` package instead. `PipSize.run()` now returns `True` or `False`, and `Printer` methods take a `Resolution`.
- Versions and sizes now come from the PyPI Simple API (PEP 691) instead of the deprecated `releases` key of the JSON API. Yanked files are ignored, and pre-releases are used only when requested or unavoidable. A version is chosen only if it has a file usable on the running interpreter and platform.
- Dependencies are listed sorted by name; the order used to depend on network timing.
- `--json` output gains `size_bytes` / `total_size_bytes` on every node, `skipped`, `local`, and `conflicts` / `warnings` where they apply.
- The cache is written atomically, and its file names changed, so existing cache entries are ignored.
- CI runs the tests on Python 3.9 to 3.13 and releases only for `v*` tags (it used to publish a `__beta__` pre-release on every push to `master`).

### Fixed

- `--json` printed the header and progress lines on stdout, so the output was not valid JSON.
- An unresolvable package exited with status 0; it now exits with 1.
- The CI workflow's concurrency group had invalid syntax.

## [0.2.0]

See the [release page](https://github.com/MohammadRaziei/pip-size/releases/tag/v0.2.0).

[Unreleased]: https://github.com/MohammadRaziei/pip-size/compare/v0.7.0...HEAD
[0.7.0]: https://github.com/MohammadRaziei/pip-size/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/MohammadRaziei/pip-size/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/MohammadRaziei/pip-size/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/MohammadRaziei/pip-size/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/MohammadRaziei/pip-size/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/MohammadRaziei/pip-size/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/MohammadRaziei/pip-size/releases/tag/v0.2.0

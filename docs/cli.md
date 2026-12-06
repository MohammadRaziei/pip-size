# Command line

```text
pip-size [options] package [package ...]
pip-size [options] -r requirements.txt
```

`package` is a requirement (`requests`, `requests==2.31.0`, `requests[socks]`, `httpx>=0.27,<1`)
the path to a [local wheel](guide/local-wheels.md) (`./dist/mypkg-1.0-py3-none-any.whl`, optionally
with extras: `...whl[server]`), or a source to build a wheel from first: a project directory, a VCS
URL or an sdist, see [Directories, git URLs and archives](guide/source-builds.md).

To size a whole project, give a requirements file with `-r` instead of (or next to) a package:
see [Requirements files](#requirements-files).

## Options

### Input

| Option | Meaning |
| --- | --- |
| `-r FILE`, `--requirement FILE` | Resolve every requirement of a requirements file together, like `pip install -r`. Repeatable; `-` reads stdin. The file is one more result next to any packages given. |

### Dependencies

| Option | Meaning |
| --- | --- |
| `--no-deps` | Size of the package itself only, no dependency resolution. |
| `--extras PATTERNS` | Activate extras on the **root** package. Comma-separated names or glob patterns: `test`, `test,dev`, `dev*`, `*`. Same as `pkg[extra]`, with wildcards. |
| `-a`, `--all-extras` | Activate **every** extra declared by the root package: the worst-case install of that package. |
| `--all-extras-deep` | Also activate every extra of every dependency, at every level. Unbounded, see [Extras](guide/extras.md#every-extra-everywhere). |

### Skipping

| Option | Meaning |
| --- | --- |
| `--skip NAMES` | Package names or glob patterns to skip. Comma-separated; repeatable. |
| `--skip-installed` | Skip packages installed in the environment that runs `pip-size`, when their version satisfies the requirement. |
| `--installed-from PYTHON` | Like `--skip-installed`, for the environment of another interpreter. Implies `--skip-installed`. |
| `--skip-file FILE` | Skip every package in a `pip freeze` or requirements file. Repeatable. `-` reads stdin. |

Skipped packages stay in the tree with their size but are not counted. See
[Skipping dependencies](guide/skipping.md).

### Output

| Option | Meaning |
| --- | --- |
| `--bytes` | Report sizes in bytes instead of `KB`, `MB`, and so on. |
| `--format tree\|list\|json\|total` | What to print. `tree` (default) is the dependency tree; `list` is one line per package; `json` is the full tree as one JSON document; `total` is only the total size. See [Output formats](guide/output.md). |
| `--sort tree\|size\|name` | Order of the list format: dependency-tree order (default), largest first, or by name. Implies `--format list`. |
| `--top N` | Only the `N` largest packages. Implies `--format list` and `--sort size`; a line says how many were left out. |

See [Output formats](guide/output.md).

### Network and cache

| Option | Meaning |
| --- | --- |
| `--proxy URL` | Proxy for all PyPI requests. Overrides the proxy environment variables. |
| `--no-cache` | Do not read or write the response cache for this run. |
| `--clear-cache` | Delete all cached responses and exit. |

See [Proxies and cache](guide/network.md).

### Logging and information

| Option | Meaning |
| --- | --- |
| `-v`, `--verbose` | Trace the resolution steps on stderr, in the style of `curl -v`: one `* ...` line per step (which file was selected for each package and why it is in the tree). Without it, only the result is printed. |
| `-vv`, `--extra-verbose` | Everything in `-v`, plus debug detail: HTTP requests and responses (`> GET ...` / `< 200 OK`), wheel scoring, marker evaluation, cache hits. |
| `--version` | Print the version and exit. |
| `-h`, `--help` | Show the help and exit. |

## Exit status

| Code | Meaning |
| --- | --- |
| `0` | The package was resolved and its size printed (or `--clear-cache` / `--version` / `--help` ran). |
| `1` | The package could not be resolved, a local wheel or skip file could not be read, or a similar error. |
| `2` | The command line is invalid, for example no package was given. |

A dependency that cannot be resolved does **not** change the exit status; it is reported as a
warning and the rest of the tree is still printed.

## Standard streams

| Stream | Contents |
| --- | --- |
| stdout | The result. With `--format json` or `--format total`, nothing else. |
| stderr | Errors, such as `❌ Could not resolve ...`, and the `-v` / `-vv` trace. |

The trace is on stderr, so `-v` can be combined with `--format json` or `--format total` without touching the
result on stdout:

```text
$ pip-size idna -v
* Resolving 'idna'
* Selected idna==3.20 (idna-3.20-py3-none-any.whl)
* Done, total download size 68.0 KB

  idna==3.20  68.0 KB
```

## Environment variables

| Variable | Effect |
| --- | --- |
| `HTTPS_PROXY`, `HTTP_PROXY` | Proxy for PyPI requests. |
| `ALL_PROXY`, `SOCKS_PROXY` | Proxy used if the two above are not set. |
| `XDG_CACHE_HOME` | Location of the cache on Linux and macOS. |
| `LOCALAPPDATA` | Location of the cache on Windows. |

Lowercase spellings (`https_proxy`, ...) work too.

## Several packages

Give several packages, separated by spaces, and each one is sized **on its own**, side by side. That
is a comparison: the same package can be given twice, with different versions.

```text
$ pip-size mermaidx==0.11.0 mermaidx==0.10.0 --format total
1.2 MB  mermaidx==0.11.0
1.1 MB  mermaidx==0.10.0
```

Each package gets its own tree and total, so a dependency two of them share is counted in both. With
`--format total`, a last `together:` line says whether they can be installed together and, if so,
what the download is with shared packages counted once (see [the total](guide/output.md#total)). To
get that as a full tree, put the packages in a [requirements file](#requirements-files):
`pip-size -r requirements.txt`.

How each format shows several results:

| Format | Several packages |
| --- | --- |
| `tree` | One tree after the other. |
| `list` | One list per package, each under a `name==version:` heading, like `ls -R`. `--sort` and `--top` apply to each list. |
| `total` | One `size  name==version` line per package, sizes aligned, then a `together:` line: compatible and the combined size, or incompatible and why. |
| `json` | A JSON array with one tree per package, in the order given. One package is still a single object. |

The space is the separator, as in `pip install`: each package is its own argument, so a requirement
with `<` or `>` needs quotes (`pip-size "flask>=3" mmdr`). Wheels and sources can be mixed in too.
A single quoted string with several names (`"idna certifi"`) is an error that tells you to pass them
separately. If any package cannot be resolved, nothing is printed and the exit status is 1. A
`-r` file given next to packages is one more result, sized as a whole.

## Requirements files

`-r` resolves all the listed packages in one go and prints one tree whose top node is the file:

```text
$ pip-size -r requirements.txt

  requirements.txt  (total: 1.6 MB)
  ├── flask==3.1.3  101.0 KB  (total: 625.8 KB)
  │   └── ...
  ├── idna==3.20  68.0 KB
  └── requests==2.34.2  71.4 KB  (total: 579.9 KB)
      └── ...
```

- **Shared dependencies are counted once.** A package needed by several requirements, or listed
  and also pulled in by another one, appears once in the tree and once in the total, as it would
  in one `pip install`.
- **Every option still applies.** `--skip`, `--skip-installed`, `--no-deps`, `--all-extras`,
  `--extras`, `--format json`, `--format total` and the rest work on the whole file; extras options apply to each
  listed package.
- **All packages must resolve.** If any listed package cannot be resolved, nothing is totalled:
  pip-size lists the failing ones and exits with status 1, so the number is never silently wrong.
- **Supported syntax:** one requirement per line, `#` comments, `\` line continuation,
  `-r other.txt` includes (relative to the including file), `--hash=...` options and environment
  markers (a requirement whose marker is false is left out). Direct URLs, local paths and `-e`
  entries cannot be sized from PyPI: they are skipped and reported under *Warnings*, together with
  ignored `-c` and index options.

## Examples

```bash
pip-size -r requirements.txt --format total --bytes   # one number for the whole project
pip-size mmdr mermaidx                         # several packages, side by side
pip-size mermaidx==0.11.0 mermaidx==0.10.0 --format total   # compare two versions
pip-size -r requirements.txt --top 10          # what weighs the most
pip-size torch --format list                   # the whole closure, one line per package
pip-size -r requirements.txt --skip-installed  # only what is still missing
pip-size flask -r requirements.txt             # flask, and the file as a whole, side by side
pip freeze | pip-size -r -                     # a requirements file from stdin
pip-size "requests[socks]" --skip idna        # extras and skipping together
pip-size mypkg --extras "test,dev*" --no-deps  # the package alone, with extras named
pip-size ./dist/mypkg-*.whl --skip-installed   # the glob must match exactly one file
pip-size ./my-project                          # builds a wheel from the directory first
pip-size "git+https://github.com/owner/repo"   # ... or from a git URL
pip freeze | pip-size fastapi --skip-file -    # size against a freeze from stdin
pip-size fastapi --format json | python -m json.tool  # pretty-print the JSON
```

<details>
<summary>Full <code>--help</code> output</summary>

```text
usage: pip-size [-h] [-r FILE] [--version] [--no-deps] [-a] [--all-extras-deep] [--extras PATTERNS]
                [--skip NAMES] [--skip-installed] [--installed-from PYTHON] [--skip-file FILE]
                [--proxy URL] [--no-cache] [--clear-cache] [--bytes]
                [--format {tree,list,json,total}] [--sort {tree,size,name}] [--top N] [-v]
                [--extra-verbose]
                [package ...]

Calculate real download size of a PyPI package. Zero downloads.

positional arguments:
  package               a requirement ("requests", "requests==2.31.0", "requests[security]")
                        or the path to a local .whl file (optionally "x.whl[extra]"), or a
                        source to build a wheel from first: a project directory, an sdist
                        archive, or a VCS URL ("git+https://..."). Give several, separated by
                        spaces, to size each one on its own, side by side ("mmdr mermaidx", or
                        two versions: "mermaidx==0.11.0 mermaidx==0.10.0"); quote one that
                        contains < or > ("flask>=3")

options:
  -h, --help            show this help message and exit
  -r FILE, --requirement FILE
                        Size a whole requirements file, like pip install -r (repeatable; '-' reads
                        stdin). Shared dependencies are counted once. Shown as one more result next to any packages given.
  --version             show program's version number and exit
  --no-deps             Show size of the package itself only, without resolving dependencies.
  -a, --all-extras      Activate EVERY extra declared by the root package (worst-case install
                        of this package). Extras of dependencies are activated only when their
                        parent requests them, like pip. Each extra-gated package is labelled
                        [extra: <name>].
  --all-extras-deep     Like --all-extras, but also activate every extra of every dependency
                        at every level. Unbounded: test/dev extras are included, so the tree
                        can reach thousands of packages.
  --extras PATTERNS     Comma-separated names or glob patterns of extras to activate on the
                        ROOT package only, like pkg[extra1,extra2] but with wildcards.
                        Examples: 'test', 'test,dev', 'dev*', '*' (every extra). Can be
                        combined with --all-extras.
  --proxy URL           Proxy URL for all PyPI requests; overrides the HTTPS_PROXY /
                        HTTP_PROXY / ALL_PROXY environment variables. Examples:
                        http://user:pass@host:8080, socks5://host:1080 (SOCKS4 is not
                        supported).
  --no-cache            Bypass cache and always fetch fresh data from PyPI.
  --clear-cache         Delete all cached PyPI responses and exit.
  --bytes               Report all sizes in raw bytes instead of human-readable units.
  --format {tree,list,json,total}
                        What to print: tree (default), list (one line per package, like ls -l: own
                        size, then the path 'requests / urllib3==2.8.0'), json (the full tree) or
                        total (only the total size).
  --sort {tree,size,name}
                        Order of the list format: tree (default), size (largest first) or name.
                        Implies --format list.
  --top N               Show only the N largest packages of the list format (implies
                        --format list and --sort size).
  -v, --verbose         Trace the resolution steps on stderr, in the style of curl -v ('* ...'
                        lines). Repeat (-vv) to add HTTP requests, wheel scoring, marker
                        evaluation and cache hits.
  --extra-verbose       Same as -vv.

skipping:
  Skipped dependencies stay in the tree with their size and are tagged [skipped: ...], but
  are not added to the total and their own dependencies are not expanded.

  --skip NAMES          Comma-separated package names or glob patterns to skip (repeatable),
                        e.g. numpy,'nvidia-*'.
  --skip-installed      Skip packages already installed in this environment, when the
                        installed version satisfies the requirement.
  --installed-from PYTHON
                        Like --skip-installed, but inspect the environment of this python
                        executable (e.g. /opt/venv/bin/python). Implies --skip-installed.
  --skip-file FILE      Skip every package listed in a pip-freeze / requirements file
                        (repeatable). Use '-' to read the list from stdin.
```

</details>

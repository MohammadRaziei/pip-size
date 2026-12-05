# Quick start

## Your first size

```bash
pip-size requests
```

`pip-size` prints the dependency tree:

```text
  requests==2.34.2  71.4 KB  (total: 647.9 KB)
  ├── certifi==2026.11.20  124.9 KB
  ├── charset_normalizer==3.5.3  251.1 KB
  ├── idna==3.20  68.0 KB
  └── urllib3==2.8.0  132.5 KB
```

Nothing is downloaded; names and sizes come from PyPI metadata. To see which file was chosen for
each package, the wheel that matches your Python version and platform as pip would pick it, add
`-v`. The trace goes to stderr in the style of `curl -v`:

```text
$ pip-size requests -v
* Resolving 'requests'
* Selected requests==2.34.2 (requests-2.34.2-py3-none-any.whl)
* Selected urllib3==2.8.0 (urllib3-2.8.0-py3-none-any.whl), required by requests
* Selected idna==3.20 (idna-3.20-py3-none-any.whl), required by requests
* Selected certifi==2026.11.20 (certifi-2026.11.20-py3-none-any.whl), required by requests
* Selected charset_normalizer==3.5.3 (charset_normalizer-3.5.3-cp312-cp312-manylinux1_x86_64.manylinux_2_28_x86_64.manylinux_2_5_x86_64.whl), required by requests
* Done, total download size 647.9 KB
...
```

### Reading the tree

| Part | Meaning |
| --- | --- |
| `71.4 KB` | The size of that package's own file. |
| `(total: 655.3 KB)` | Shown on nodes that have dependencies: the node plus everything below it. The root's total is what a user downloads. |
| `[extra: socks]` | The package is there because of an [extra](guide/extras.md). |
| `[skipped: ...]` | The package is shown but not counted, see [Skipping dependencies](guide/skipping.md). |
| `[local wheel]` | The root is a `.whl` read from disk, see [Local wheels](guide/local-wheels.md). |
| `[built from source]` | The root is a wheel built from a directory, git URL or archive, see [Directories, git URLs and archives](guide/source-builds.md). |

## Common tasks

```bash
# The package alone, no dependencies
pip-size requests --no-deps

# A specific version, or extras, written like pip does
pip-size "requests==2.31.0"
pip-size "requests[socks]"

# A wheel you just built, or a project directory or git URL (built into a wheel first)
pip-size ./dist/mypkg-1.0-py3-none-any.whl
pip-size ./my-project
pip-size "git+https://github.com/owner/repo"

# Do not count what the target machine already has
pip-size fastapi --skip-installed
pip-size fastapi --skip numpy,pandas

# Only a number, for scripts
pip-size requests --format total            # 655.3 KB
pip-size requests --format total --bytes    # 671058

# The tree as JSON
pip-size requests --format json
```

!!! tip "Quote brackets and globs"
    In zsh and some other shells, `requests[socks]` and `'nvidia-*'` are expanded by the shell
    before `pip-size` sees them. Put them in quotes.

## From Python

```python
import pip_size

res = pip_size.resolve("requests")
res.total_size            # 671058
```

See the [Python API](python-api/index.md).

## Where next

- [Command line](cli.md): every option and the exit codes.
- [Skipping dependencies](guide/skipping.md): size a package against what is already installed.
- [Use in CI](guide/ci.md): fail a build when an install gets too big.
- [Limitations](concepts/limitations.md): what the numbers are, and are not.

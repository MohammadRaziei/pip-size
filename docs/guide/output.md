# Output formats

`--format` chooses what is printed:

| `--format` | Output on stdout |
| --- | --- |
| `tree` (default) | The tree. Meant for people. |
| `list` | A list, one line per package, like `ls -l`. |
| `total` | The total size, one line. With `--bytes`, in bytes. |
| `json` | One JSON document. Nothing else. |

stdout only ever holds the result, so it can be piped straight into another program. Errors and the
`-v` trace (`* Selected ...` lines, like `curl -v`) go to stderr.

## The tree

```text
  requests==2.34.2  71.4 KB  (total: 655.3 KB)
  ├── certifi==2026.10.23  131.9 KB
  ├── charset_normalizer==3.5.2  251.6 KB
  ├── idna==3.20  68.0 KB
  └── urllib3==2.8.0  132.5 KB
```

Dependencies are sorted by name. A package that several packages depend on appears once, under
the first. Tags after a size: `[extra: ...]`, `[skipped: ...]`, `[local wheel]`, `[built from source]`.

When something was skipped, a summary follows the tree:

```text
  Total to download : 455.5 KB
  Skipped           : 199.9 KB  (2 package(s), not counted)
```

### Conflicts and warnings

If a package in the tree is selected at a version that another requirement rejects, the tree is
followed by a conflict notice (illustrative names):

```text
  app==1.0  11.7 KB  (total: 959.0 KB)
  ├── lib-a==1.0  29.3 KB  (total: 908.2 KB)
  │   └── shared==2.0  878.9 KB
  └── lib-b==1.0  39.1 KB

  ⚠ Version conflicts (each package is resolved once, against the first requirement seen):
    - shared==2.0 selected, but lib-b requires shared<2
```

A dependency that could not be resolved is listed under `⚠ Warnings`. Neither case changes the
exit status. See [Limitations](../concepts/limitations.md).

## The list (`--format list`) {#list}

The tree answers "what depends on what"; the list answers "what is big". `--format list` prints one line per
package: its own size, then the path from the package you asked for down to it.

```text
$ pip-size flask --format list
total 625.8 KB
  101.0 KB  flask==3.1.3
    8.3 KB  flask / blinker==1.9.0
  123.2 KB  flask / click==8.5.1
  131.7 KB  flask / jinja2==3.1.6
   22.4 KB  flask / markupsafe==3.0.4
  223.3 KB  flask / werkzeug==3.1.9
```

`total` is the download total, as in `ls -l`. With `-r`, the file itself is not a row: the listed
packages start the paths. The same tags as in the tree follow a row, and the conflicts and warnings
summary follows the list.

`--sort size` puts the largest first, `--sort name` sorts by package name, and `--sort tree` (the
default) keeps dependency-tree order. `--top N` keeps the `N` largest and says how many were left
out; it implies `--format list --sort size`, so `pip-size -r requirements.txt --top 10` shows what weighs the
most. `--sort` and `--top` also imply `--format list`. They only apply to the list: with `--format json` or
`--format total`, which always print the whole result, they are an error.

### Several packages

With several packages, each gets its own list under a `name==version:` heading, like `ls -R`:

```text
$ pip-size idna certifi --format list
idna==3.21:
total 68.1 KB
  68.1 KB  idna==3.21

certifi==2026.11.20:
total 124.9 KB
  124.9 KB  certifi==2026.11.20
```

## `--format total` and `--bytes` {#total}

```bash
pip-size requests --format total            # 655.3 KB
pip-size requests --format total --bytes    # 671058
```

The total never includes [skipped](skipping.md) packages. With several packages there is one
line per package, sizes aligned, which makes versions easy to compare:

```text
$ pip-size idna==3.20 idna==3.21 --format total
68.0 KB  idna==3.20
68.1 KB  idna==3.21
```

A last `together:` line resolves all the packages as one install and says whether that works. When
it does, it gives the download with every shared dependency counted once:

```text
$ pip-size mmdr mermaidx --format total
1.2 MB  mmdr==0.4.1
1.4 MB  mermaidx==0.11.0
together: compatible, 1.8 MB in total
```

The combined size is smaller than the sum of the lines by exactly what the packages share, and
skipped packages are not counted in it. When the packages need different versions of something, the
line says so and names the clash:

```text
$ pip-size idna==3.20 idna==3.21 --format total
68.0 KB  idna==3.20
68.1 KB  idna==3.21
together: incompatible
  idna==3.20 selected, but the request requires idna==3.21
```

Compatibility is decided by the same rule as the *Version conflicts* warning: each package is
resolved once, against the first requirement seen, so a conflict can be reported where pip's
backtracking would find a way out. There is no `together:` line for a single package, or when a wheel
or source is among them, since those are sized on their own.

## JSON (`--format json`) {#json}

```bash
pip-size idna --format json
```

```json
{
  "name": "idna",
  "version": "3.20",
  "size": "68.0 KB",
  "size_bytes": 69583,
  "total_size": "68.0 KB",
  "total_size_bytes": 69583,
  "filename": "idna-3.20-py3-none-any.whl"
}
```

### Several packages

With several packages the output is a JSON **array**, one tree per package in the order given, each
exactly like the object above. One package is still a single object, not an array.

```bash
pip-size mermaidx==0.11.0 mermaidx==0.10.0 --format json \
  | python -c "import sys, json; [print(d['version'], d['total_size_bytes']) for d in json.load(sys.stdin)]"
```

A requirements file (`-r`) is a result whose root is a **group**: `"group": true`, the file's name as
`name`, and an empty `version` and `filename`. Its packages are under `dependencies`.

### Fields of every node

| Field | Type | Meaning |
| --- | --- | --- |
| `name`, `version` | string | Package and selected version. |
| `size`, `size_bytes` | string, integer | The package's own file. `size` is formatted (or raw bytes with `--bytes`). |
| `total_size`, `total_size_bytes` | string, integer | The node and everything below it, skipped packages not counted. |
| `filename` | string | The distribution file chosen. `"N/A"` if no file fits this platform. |
| `dependencies` | array | Child nodes. Absent for leaves. |
| `group` | boolean | `true` on the root of a requirements file, which is not a package itself. Only if applicable. |
| `via_extra` | string | The extra that pulled the package in. Only if applicable. |
| `skipped` | string | The reason it is skipped. Only if applicable. |
| `local` | boolean | `true` for a local wheel or one built from source. Only if applicable. |
| `built_from` | string | The directory, URL or archive the wheel was built from. Only if applicable. |

### Extra fields on the root node

| Field | When present |
| --- | --- |
| `skipped_size`, `skipped_size_bytes`, `skipped_count` | Something was skipped. |
| `conflicts` | There are version conflicts: a list of `{name, version, requirement, required_by}`. |
| `warnings` | Some dependency could not be resolved: a list of strings. |

!!! tip "Integers for programs"
    Use `size_bytes` and `total_size_bytes` in scripts; the formatted strings are for humans. The
    Python API's `to_dict()` uses integers throughout, see [Result objects](../python-api/results.md).

### Using it from a shell

```bash
pip-size requests --format json | python -c "import sys, json; print(json.load(sys.stdin)['total_size_bytes'])"
pip-size requests --format json | jq '.total_size_bytes'          # if you have jq
```

"""Human and machine output for a Resolution."""

from __future__ import annotations

import json

from .models import PackageInfo, Resolution


# ─────────────────────────────────────────────────────────────────────
# Printer
# ─────────────────────────────────────────────────────────────────────

class Printer:
    """Formats and prints a Resolution."""

    def __init__(self, as_bytes: bool = False) -> None:
        self._fmt = (lambda b: str(b)) if as_bytes else self.format_size

    def print_tree(self, res: Resolution) -> None:
        root = res.root
        print(f"\n  {self.label(res)}  {self._size_str(root)}{self._tags(root)}")
        for i, dep in enumerate(root.dependencies):
            self._print_node(dep, prefix="  ", is_last=(i == len(root.dependencies) - 1))
        self._print_summary(res)
        print()

    def print_list(self, res: Resolution, sort: str | None = None, top: int | None = None) -> None:
        """
        One line per package, like ``ls -l``: own size, then the path through the tree
        (``requests / urllib3==2.8.0``). *sort* is ``tree`` (default), ``size`` (largest first) or
        ``name``; *top* keeps only the N first rows, and implies ``size`` unless *sort* is given.
        """
        sort = sort or ("size" if top is not None else "tree")
        rows = list(self._rows(res.root, ()))
        if sort == "size":
            rows.sort(key=lambda row: -row[0].size)                 # stable: ties keep tree order
        elif sort == "name":
            rows.sort(key=lambda row: row[0].name.lower())
        shown = rows if top is None else rows[:top]

        width = max((len(self._fmt(pkg.size)) for pkg, _ in shown), default=0)
        print(f"total {self._fmt(res.total_size)}")
        for pkg, ancestors in shown:
            path = " / ".join((*ancestors, f"{pkg.name}=={pkg.version}"))
            print(f"  {self._fmt(pkg.size):>{width}}  {path}{self._tags(pkg)}")
        if len(shown) < len(rows):
            print(f"  ... {len(rows) - len(shown)} more package(s) not shown")
        self._print_summary(res)

    def _rows(self, pkg: PackageInfo, ancestors: tuple[str, ...]):
        """Depth-first (package, names of the packages above it); a requirements-file group is not a row."""
        if not pkg.group:
            yield pkg, ancestors
            ancestors = (*ancestors, pkg.name)
        for dep in pkg.dependencies:
            yield from self._rows(dep, ancestors)

    def print_quiet(self, res: Resolution) -> None:
        print(self._fmt(res.total_size))

    @staticmethod
    def label(res: Resolution) -> str:
        """``name==version`` for a package, the name alone for a requirements-file group."""
        root = res.root
        return root.name if root.group else f"{root.name}=={root.version}"

    def print_totals(self, results: list[Resolution], together: Resolution | None = None) -> None:
        """
        One ``size  package`` line per result, sizes aligned (for several packages side by side).
        *together* is the same packages resolved as one install: a last line says whether they are
        compatible and, if so, what the download is with shared packages counted once; if not, what
        conflicts.
        """
        rows = [(self._fmt(res.total_size), self.label(res)) for res in results]
        width = max(len(size) for size, _ in rows)
        for size, name in rows:
            print(f"{size:>{width}}  {name}")
        if together is None:
            return
        if not together.conflicts:
            print(f"together: compatible, {self._fmt(together.total_size)} in total")
            return
        print("together: incompatible")
        for c in together.conflicts[:3]:
            who = c.required_by or "the request"
            print(f"  {c.name}=={c.version} selected, but {who} requires {c.name}{c.requirement}")
        if len(together.conflicts) > 3:
            print(f"  ... and {len(together.conflicts) - 3} more")

    def print_json_many(self, results: list[Resolution]) -> None:
        """A JSON array with one tree per result, in the order given."""
        print(json.dumps([self._result_dict(res) for res in results], indent=2))

    def print_json(self, res: Resolution) -> None:
        print(json.dumps(self._result_dict(res), indent=2))

    def _result_dict(self, res: Resolution) -> dict:
        out = self._to_dict(res.root)
        if res.skipped:
            out["skipped_size"]       = self._fmt(res.skipped_size)
            out["skipped_size_bytes"] = res.skipped_size
            out["skipped_count"]      = len(res.skipped)
        if res.conflicts:
            out["conflicts"] = [vars(c) for c in res.conflicts]
        if res.warnings:
            out["warnings"] = list(res.warnings)
        return out

    def _print_summary(self, res: Resolution) -> None:
        if res.skipped:
            print(f"\n  Total to download : {self._fmt(res.total_size)}")
            print(f"  Skipped           : {self._fmt(res.skipped_size)}  "
                  f"({len(res.skipped)} package(s), not counted)")
        if res.conflicts:
            print("\n  ⚠ Version conflicts (each package is resolved once, against the first requirement seen):")
            for c in res.conflicts:
                who = c.required_by or "the request"
                print(f"    - {c.name}=={c.version} selected, but {who} requires {c.name}{c.requirement}")
        if res.warnings:
            print("\n  ⚠ Warnings:")
            for w in res.warnings:
                print(f"    - {w}")

    def _print_node(self, pkg: PackageInfo, prefix: str, is_last: bool) -> None:
        connector    = "└── " if is_last else "├── "
        child_prefix = prefix + ("    " if is_last else "│   ")
        print(f"{prefix}{connector}{pkg.name}=={pkg.version}  {self._size_str(pkg)}{self._tags(pkg)}")
        for i, dep in enumerate(pkg.dependencies):
            self._print_node(dep, child_prefix, is_last=(i == len(pkg.dependencies) - 1))

    @staticmethod
    def _tags(pkg: PackageInfo) -> str:
        tags = []
        if pkg.via_extra:
            tags.append(f"[extra: {pkg.via_extra}]")
        if pkg.skipped:
            tags.append(f"[skipped: {pkg.skipped}]")
        if pkg.built_from:
            tags.append("[built from source]")
        elif pkg.local:
            tags.append("[local wheel]")
        return ("  " + "  ".join(tags)) if tags else ""

    def _size_str(self, pkg: PackageInfo) -> str:
        """Own size, plus total in parentheses for non-leaf nodes (skipped packages excluded)."""
        if pkg.group:
            return f"(total: {self._fmt(pkg.total_size())})"
        own = self._fmt(pkg.size)
        if not pkg.dependencies:
            return own
        return f"{own}  (total: {self._fmt(pkg.total_size())})"

    def _to_dict(self, pkg: PackageInfo) -> dict:
        total  = pkg.total_size()
        result: dict = {
            "name":             pkg.name,
            "version":          pkg.version,
            "size":             self._fmt(pkg.size),
            "size_bytes":       pkg.size,
            "total_size":       self._fmt(total),
            "total_size_bytes": total,
            "filename":         pkg.filename,
        }
        if pkg.via_extra:
            result["via_extra"] = pkg.via_extra
        if pkg.skipped:
            result["skipped"] = pkg.skipped
        if pkg.local:
            result["local"] = True
        if pkg.built_from:
            result["built_from"] = pkg.built_from
        if pkg.group:
            result["group"] = True
        if pkg.dependencies:
            result["dependencies"] = [self._to_dict(d) for d in pkg.dependencies]
        return result

    @staticmethod
    def format_size(size_bytes: int) -> str:
        size: float = size_bytes
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} PB"

import json
import sys

import pytest

from pip_size import PipSize, resolve, resolve_many
from pip_size.errors import RequirementsFileError, ResolutionError
from pip_size.requirements import parse_requirements_file


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


# ---- the file parser ------------------------------------------------------------------------

def test_parser_comments_continuations_and_hashes(tmp_path):
    path = write(tmp_path, "r.txt", (
        "# a comment\n"
        "\n"
        "requests>=2 \\\n"
        "    ,<3 --hash=sha256:abc --hash=sha256:def\n"
        "idna  # trailing comment\n"
        "flask; python_version > '3'\n"
    ))
    parsed = parse_requirements_file(path)
    assert [r.name for r in parsed.requirements] == ["requests", "idna", "flask"]
    assert str(parsed.requirements[0].specifier) == "<3,>=2"
    assert parsed.warnings == []


def test_parser_follows_includes_relative_to_the_including_file(tmp_path):
    (tmp_path / "sub").mkdir()
    write(tmp_path / "sub", "inner.txt", "leaf\n")
    write(tmp_path / "sub", "mid.txt", "-r inner.txt\nchild\n")
    path = write(tmp_path, "top.txt", "root\n-r sub/mid.txt\n")
    assert [r.name for r in parse_requirements_file(path).requirements] == ["root", "leaf", "child"]


def test_parser_rejects_recursive_includes(tmp_path):
    write(tmp_path, "a.txt", "-r b.txt\n")
    path = write(tmp_path, "b.txt", "-r a.txt\n")
    with pytest.raises(RequirementsFileError, match="recursive"):
        parse_requirements_file(path)


def test_parser_reports_file_and_line_of_an_invalid_requirement(tmp_path):
    path = write(tmp_path, "r.txt", "root\n\nthis is not valid ===\n")
    with pytest.raises(RequirementsFileError, match=r"r\.txt:3: invalid requirement"):
        parse_requirements_file(path)


def test_parser_skips_what_cannot_be_sized_with_a_warning(tmp_path):
    path = write(tmp_path, "r.txt", (
        "root\n"
        "-e .\n"
        "./local-pkg\n"
        "foo @ https://example.com/foo.whl\n"
        "-c constraints.txt\n"
        "--index-url https://example.com/simple\n"
        "--pre\n"
    ))
    parsed = parse_requirements_file(path)
    assert [r.name for r in parsed.requirements] == ["root"]
    text = "\n".join(parsed.warnings)
    assert "r.txt:2: editable install ignored" in text
    assert "r.txt:3:" in text and "r.txt:4:" in text
    assert "constraints file ignored" in text and "--index-url ignored" in text
    assert "--pre" not in text                                   # harmless flags stay silent


def test_parser_reads_stdin(monkeypatch):
    import io
    monkeypatch.setattr(sys, "stdin", io.StringIO("root\nleaf\n"))
    assert [r.name for r in parse_requirements_file("-").requirements] == ["root", "leaf"]


def test_parser_missing_file(tmp_path):
    with pytest.raises(RequirementsFileError, match="cannot read requirements file"):
        parse_requirements_file(str(tmp_path / "nope.txt"))


# ---- resolving a file -----------------------------------------------------------------------

@pytest.mark.usefixtures("fake_pypi")
class TestResolveRequirements:
    def test_group_node_and_shared_dependencies_counted_once(self, tmp_path):
        path = write(tmp_path, "reqs.txt", "root==2.0\nchild\nleaf\n")      # child and leaf are also deps of root
        res = resolve(requirements=path)
        assert res.root.group and res.root.name == path
        assert [d.name for d in res.root.dependencies] == ["child", "leaf", "root"]
        assert res.total_size == 1000 + 200 + 50
        assert "reqs.txt" not in [p.name for p in res.packages]       # the group is not a package

    def test_marker_that_is_false_drops_the_entry(self, tmp_path):
        path = write(tmp_path, "r.txt", "leaf\nwinonly; sys_platform == 'nonexistent-os'\n")
        assert [d.name for d in resolve(requirements=path).root.dependencies] == ["leaf"]

    def test_unresolvable_entry_is_an_error_listing_it(self, tmp_path):
        path = write(tmp_path, "r.txt", "leaf\nno-such-package\nalso-missing\n")
        with pytest.raises(ResolutionError, match=r"2 requested package.*\n.*no-such-package.*\n.*also-missing"):
            resolve(requirements=path)

    def test_empty_file_is_an_error(self, tmp_path):
        with pytest.raises(ResolutionError, match="no requirements found"):
            resolve(requirements=write(tmp_path, "r.txt", "# nothing here\n"))

    def test_no_deps_counts_only_the_listed_packages(self, tmp_path):
        path = write(tmp_path, "r.txt", "root==2.0\nleaf\n")
        assert resolve(requirements=path, no_deps=True).total_size == 1000 + 50

    def test_skip_rules_apply_to_listed_packages(self, tmp_path):
        path = write(tmp_path, "r.txt", "root==2.0\nleaf\n")
        res = resolve(requirements=path, skip="leaf")
        assert [p.name for p in res.skipped] == ["leaf"]
        assert res.total_size == 1000 + 200

    def test_all_extras_applies_to_every_listed_package(self, tmp_path):
        path = write(tmp_path, "r.txt", "root==2.0\n")
        names = {p.name for p in resolve(requirements=path, all_extras=True).packages}
        assert "extra-dep" in names and "extra-dep" not in {
            p.name for p in resolve(requirements=path).packages}

    def test_extras_in_the_file_are_honoured(self, tmp_path):
        path = write(tmp_path, "r.txt", "root[fancy]==2.0\n")
        assert "extra-dep" in {p.name for p in resolve(requirements=path).packages}

    def test_combined_with_a_plain_package(self, tmp_path):
        path = write(tmp_path, "r.txt", "child\n")
        res = resolve("shared==1.0", requirements=path)
        assert res.root.name == "requirements"
        assert sorted(d.name for d in res.root.dependencies) == ["child", "shared"]

    def test_several_files(self, tmp_path):
        a, b = write(tmp_path, "a.txt", "leaf\n"), write(tmp_path, "b.txt", "shared==1.0\n")
        res = resolve(requirements=[a, b])
        assert res.root.name == "requirements" and res.total_size == 50 + 40

    def test_a_wheel_path_cannot_be_combined(self, tmp_path):
        with pytest.raises(ResolutionError, match="cannot be combined"):
            resolve("x-1.0-py3-none-any.whl", requirements=write(tmp_path, "r.txt", "leaf\n"))

    def test_parser_warnings_reach_the_result(self, tmp_path):
        res = resolve(requirements=write(tmp_path, "r.txt", "leaf\n./local\n"))
        assert any("r.txt:2" in w for w in res.warnings)

    def test_json_marks_the_group(self, tmp_path, capsys):
        path = write(tmp_path, "r.txt", "root==2.0\n")
        assert PipSize(as_json=True, requirements=[path]).run() is True
        out = json.loads(capsys.readouterr().out)
        assert out["group"] is True and out["total_size_bytes"] == 1250
        assert [d["name"] for d in out["dependencies"]] == ["root"]

    def test_tree_title_is_the_file_without_a_version(self, tmp_path, capsys):
        path = write(tmp_path, "r.txt", "root==2.0\n")
        PipSize(requirements=[path]).run()
        first = capsys.readouterr().out.strip().splitlines()[0]
        assert first.startswith(path) and "==" not in first and "(total: 1.2 KB)" in first


# ---- resolve_many: independent results ------------------------------------------------------

@pytest.mark.usefixtures("fake_pypi")
class TestResolveMany:
    def test_one_result_per_spec_in_order_each_with_its_own_total(self):
        results = resolve_many(["root==2.0", "child"])
        assert [r.root.name for r in results] == ["root", "child"]
        assert [r.total_size for r in results] == [1250, 250]        # child is counted in both

    def test_the_same_package_can_be_given_twice(self):
        a, b = resolve_many(["child", "child"])
        assert a.total_size == b.total_size == 250 and not a.root.group

    def test_options_apply_to_every_package(self):
        assert [r.total_size for r in resolve_many(["root==2.0", "child"], no_deps=True)] == [1000, 200]

    def test_a_failing_package_raises(self):
        with pytest.raises(ResolutionError, match="no-such-package"):
            resolve_many(["child", "no-such-package"])

    def test_requirements_files_are_not_accepted(self, tmp_path):
        with pytest.raises(TypeError, match="requirements"):
            resolve_many(["child"], requirements=write(tmp_path, "r.txt", "leaf\n"))


# ---- a list of specs is one install ------------------------------------------------------------

@pytest.mark.usefixtures("fake_pypi")
class TestListOfSpecsIsOneInstall:
    def test_group_node_named_after_the_packages(self):
        res = resolve(["child", "shared==1.0"])
        assert res.root.group and res.root.name == "child, shared==1.0"
        assert [d.name for d in res.root.dependencies] == ["child", "shared"]
        assert res.total_size == 200 + 50 + 40

    def test_shared_dependencies_are_counted_once(self):
        results = resolve_many(["root==2.0", "child"])
        assert sum(r.total_size for r in results) == 1500
        assert resolve(["root==2.0", "child"]).total_size == 1250

    def test_version_clash_is_reported_as_a_conflict(self):
        res = resolve(["root==1.0", "root==2.0"])
        assert [(c.name, c.version, c.requirement, c.required_by) for c in res.conflicts] == [
            ("root", "1.0", "==2.0", None)]

    def test_skip_applies(self):
        assert resolve(["root==2.0", "child"], skip="leaf").total_size == 1200

    def test_a_list_of_one_is_just_that_package(self):
        res = resolve(["child"])
        assert not res.root.group and res.root.name == "child"

    def test_long_lists_get_a_short_label(self):
        assert resolve(["child", "shared==1.0", "leaf", "root==2.0"]).root.name == "4 packages"

    def test_requirement_objects_are_accepted(self):
        from packaging.requirements import Requirement
        res = resolve([Requirement("child"), "leaf"])
        assert [d.name for d in res.root.dependencies] == ["child", "leaf"]

    def test_a_wheel_path_cannot_be_one_of_several(self):
        with pytest.raises(ResolutionError, match="cannot be combined with other packages"):
            resolve(["child", "x-1.0-py3-none-any.whl"])

    def test_several_packages_in_one_string_get_a_hint(self):
        with pytest.raises(ResolutionError, match="pass them as separate arguments: pip-size child shared==1.0"):
            resolve("child shared==1.0")

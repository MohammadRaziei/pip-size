import io
import json
import re
import sys

import pytest

from pip_size.__main__ import main

pytestmark = pytest.mark.usefixtures("fake_pypi")


def run_cli(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["pip-size", *argv])
    with pytest.raises(SystemExit) as exc:
        main()
    return exc.value.code


def ok_cli(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["pip-size", *argv])
    main()


def test_clear_cache_exits_zero(monkeypatch):
    assert run_cli(monkeypatch, "--clear-cache") == 0


def test_missing_package_is_usage_error(monkeypatch):
    assert run_cli(monkeypatch) == 2


def test_unknown_package_exits_nonzero(monkeypatch):
    assert run_cli(monkeypatch, "does-not-exist", "--format", "total") == 1


def test_success_does_not_exit(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--format", "json")
    assert json.loads(capsys.readouterr().out)["name"] == "root"


def test_skip_option_repeatable_and_comma_separated(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--skip", "child", "--skip", "leaf", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1000"


def test_skip_json_reports_skipped(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--skip", "child", "--format", "json")
    data = json.loads(capsys.readouterr().out)
    assert data["skipped_size_bytes"] == 200 and data["skipped_count"] == 1
    assert data["total_size_bytes"] == 1000
    assert data["dependencies"][0]["skipped"] == "skip list"


def test_skip_file_from_stdin(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("child==1.5\nleaf==0.1\n"))
    ok_cli(monkeypatch, "root", "--skip-file", "-", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1000"


def test_skip_installed_flag(monkeypatch, capsys):
    monkeypatch.setattr("pip_size.skip.installed_packages", lambda python=None: {"child": "1.5"})
    ok_cli(monkeypatch, "root", "--skip-installed", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1000"


def test_installed_from_implies_skip_installed(monkeypatch, capsys):
    seen = []

    def fake(python=None):
        seen.append(python)
        return {"child": "1.5"}

    monkeypatch.setattr("pip_size.skip.installed_packages", fake)
    ok_cli(monkeypatch, "root", "--installed-from", "/opt/venv/bin/python", "--format", "total", "--bytes")
    assert seen == ["/opt/venv/bin/python"] and capsys.readouterr().out.strip() == "1000"


def test_bad_skip_file_is_a_clean_error(monkeypatch, capsys, tmp_path):
    assert run_cli(monkeypatch, "root", "--skip-file", str(tmp_path / "nope.txt")) == 1
    assert "cannot read skip file" in capsys.readouterr().err


def test_local_wheel_via_cli(monkeypatch, capsys, make_wheel):
    path = make_wheel(requires=["child>=1"])
    ok_cli(monkeypatch, str(path), "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == str(path.stat().st_size + 250)


def test_bad_wheel_is_a_clean_error(monkeypatch, capsys, tmp_path):
    bad = tmp_path / "bad-1.0-py3-none-any.whl"
    bad.write_text("nope")
    assert run_cli(monkeypatch, str(bad)) == 1
    assert "not a valid wheel" in capsys.readouterr().err


def test_all_extras_flags(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "-a", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1260"
    ok_cli(monkeypatch, "root", "--all-extras-deep", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1267"


def test_version_flag(monkeypatch, capsys):
    from pip_size import __version__

    assert run_cli(monkeypatch, "--version") == 0
    assert capsys.readouterr().out.strip() == f"pip-size {__version__}"


# ---- -v: curl-style trace on stderr --------------------------------------------------------

@pytest.fixture
def clean_trace_logger():
    import logging
    logger = logging.getLogger("pip_size")
    handlers, level, propagate = list(logger.handlers), logger.level, logger.propagate
    yield
    logger.handlers[:] = handlers
    logger.setLevel(level)
    logger.propagate = propagate


def test_default_run_prints_only_the_tree(monkeypatch, capsys, clean_trace_logger):
    ok_cli(monkeypatch, "root")
    out, err = capsys.readouterr()
    assert err == ""
    assert "Resolving" not in out and "✓" not in out
    assert out.lstrip().startswith("root==2.0")


def test_verbose_traces_on_stderr_in_curl_style(monkeypatch, capsys, clean_trace_logger):
    ok_cli(monkeypatch, "root", "-v")
    out, err = capsys.readouterr()
    lines = err.splitlines()
    assert lines[0] == "* Resolving 'root'"
    assert "* Selected root==2.0 (root-2.0-py3-none-any.whl)" in lines
    assert "* Selected child==1.5 (child-1.5-py3-none-any.whl), required by root" in lines
    assert lines[-1].startswith("* Done, total download size")
    assert all(line.startswith("* ") for line in lines)
    assert "Resolving" not in out and "*" not in out      # stdout is only the result


def test_verbose_keeps_machine_output_clean(monkeypatch, capsys, clean_trace_logger):
    ok_cli(monkeypatch, "root", "-v", "--format", "total", "--bytes")
    out, err = capsys.readouterr()
    assert out.strip() == "1250"
    assert err.startswith("* Resolving 'root'")


def test_double_verbose_adds_debug_lines(monkeypatch, capsys, clean_trace_logger):
    ok_cli(monkeypatch, "root", "-v", "--format", "total")
    single = capsys.readouterr().err.splitlines()
    ok_cli(monkeypatch, "root", "-vv", "--format", "total")
    double = capsys.readouterr().err.splitlines()
    assert len(double) > len(single)
    assert all(line.startswith("* ") for line in double)


def test_extra_verbose_is_an_alias_of_vv(monkeypatch, capsys, clean_trace_logger):
    ok_cli(monkeypatch, "root", "-vv", "--format", "total")
    double = capsys.readouterr().err
    ok_cli(monkeypatch, "root", "--extra-verbose", "--format", "total")
    assert capsys.readouterr().err == double


def test_curl_formatter_styles():
    import logging
    from pip_size import trace
    from pip_size.trace import CurlFormatter

    def fmt(level, msg, **extra):
        record = logging.LogRecord("pip_size", level, __file__, 1, msg, None, None)
        record.__dict__.update(extra)
        return CurlFormatter().format(record)

    assert fmt(logging.INFO, "Resolving 'x'") == "* Resolving 'x'"
    assert fmt(logging.DEBUG, "GET https://pypi.org/simple/x/", **trace.SENT) == "> GET https://pypi.org/simple/x/"
    assert fmt(logging.DEBUG, "200 OK  (0.31s)", **trace.RECEIVED) == "< 200 OK  (0.31s)"
    assert fmt(logging.DEBUG, "GET is just text here") == "* GET is just text here"
    assert fmt(logging.WARNING, "careful") == "Warning: careful"


# ---- -r / --requirement ---------------------------------------------------------------------

def test_requirement_file_option(monkeypatch, capsys, tmp_path):
    reqs = tmp_path / "requirements.txt"
    reqs.write_text("root==2.0\nleaf\n")
    ok_cli(monkeypatch, "-r", str(reqs), "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1250"


def test_requirement_file_next_to_a_package_is_a_separate_result(monkeypatch, capsys, tmp_path):
    reqs = tmp_path / "requirements.txt"
    reqs.write_text("child\n")
    ok_cli(monkeypatch, "shared==1.0", "--requirement", str(reqs), "--format", "total", "--bytes")
    lines = capsys.readouterr().out.splitlines()
    assert [line.split("  ", 1) for line in lines[:2]] == [[" 40", "shared==1.0"], ["250", str(reqs)]]
    assert lines[2] == "together: compatible, 290 in total"


def test_requirement_file_errors_exit_nonzero(monkeypatch, capsys, tmp_path):
    assert run_cli(monkeypatch, "-r", str(tmp_path / "missing.txt")) == 1
    assert "cannot read requirements file" in capsys.readouterr().err
    bad = tmp_path / "bad.txt"
    bad.write_text("leaf\nno-such-package\n")
    assert run_cli(monkeypatch, "-r", str(bad)) == 1
    assert "no-such-package" in capsys.readouterr().err


# ---- --format list, --sort, --top: one line per package -----------------------------------

def _list_rows(out):
    lines = out.splitlines()
    return lines[0], [line.split(None, 1) for line in lines[1:] if line.strip()]


def test_list_has_a_total_and_one_row_per_package_with_its_path(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--format", "list", "--bytes")
    total, rows = _list_rows(capsys.readouterr().out)
    assert total == "total 1250"
    paths = [path for _, path in rows]
    assert paths[0] == "root==2.0"
    assert paths[1] == "root / child==1.5"
    assert re.fullmatch(r"root / child / leaf==\S+", paths[2])
    assert [size for size, _ in rows] == ["1000", "200", "50"]


def test_list_aligns_the_size_column(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--format", "list")
    rows = capsys.readouterr().out.splitlines()[1:]
    starts = {re.match(r"\s*[\d.]+ \w+  ", line).end() for line in rows}
    assert len(starts) == 1                                            # the path starts in one column
    assert rows[0].startswith("  1000.0 B  ") and rows[1].startswith("   200.0 B  ")


def test_list_leaves_out_the_requirements_file_group(monkeypatch, capsys, tmp_path):
    reqs = tmp_path / "requirements.txt"
    reqs.write_text("root==2.0\nleaf\n")
    ok_cli(monkeypatch, "-r", str(reqs), "--format", "list", "--bytes")
    out = capsys.readouterr().out
    assert "requirements.txt" not in out
    assert out.splitlines()[0] == "total 1250"


def test_sort_size_puts_the_largest_first_and_keeps_the_path(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--sort", "size", "--bytes")           # --sort implies --format list
    _, rows = _list_rows(capsys.readouterr().out)
    assert [size for size, _ in rows] == ["1000", "200", "50"]
    ok_cli(monkeypatch, "root", "--sort", "name", "--bytes")
    _, rows = _list_rows(capsys.readouterr().out)
    assert [path.split("==")[0].split(" / ")[-1] for _, path in rows] == ["child", "leaf", "root"]


def test_top_keeps_the_n_largest_and_says_what_is_hidden(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--top", "2", "--bytes")               # --top implies the list and --sort size
    out = capsys.readouterr().out
    _, rows = _list_rows(out.split("  ... ")[0])
    assert [size for size, _ in rows] == ["1000", "200"]
    assert "  ... 1 more package(s) not shown" in out


def test_sort_and_top_only_apply_to_the_list(monkeypatch, capsys):
    for fmt in ("tree", "json", "total"):
        assert run_cli(monkeypatch, "root", "--format", fmt, "--top", "3") == 2
        assert f"only apply to the list format, not {fmt}" in capsys.readouterr().err
    assert run_cli(monkeypatch, "root", "--top", "0") == 2


# ---- --format ---------------------------------------------------------------------------------

def test_format_tree_is_the_default(monkeypatch, capsys):
    ok_cli(monkeypatch, "root")
    default = capsys.readouterr().out
    ok_cli(monkeypatch, "root", "--format", "tree")
    assert capsys.readouterr().out == default
    assert default.lstrip().startswith("root==2.0")


def test_format_total_prints_only_the_number(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "1250"


def test_format_json_prints_only_json(monkeypatch, capsys):
    ok_cli(monkeypatch, "root", "--format", "json")
    assert json.loads(capsys.readouterr().out)["name"] == "root"


def test_format_rejects_unknown_names(monkeypatch, capsys):
    assert run_cli(monkeypatch, "root", "--format", "xml") == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("old", ["--json", "--quiet", "--list", "-l", "-R"])
def test_the_pre_format_flags_are_gone(monkeypatch, capsys, old):
    assert run_cli(monkeypatch, "root", old) == 2
    assert "unrecognized arguments" in capsys.readouterr().err


def test_python_api_format_argument(capsys):
    from pip_size import PipSize
    with pytest.raises(ValueError, match="format must be one of"):
        PipSize(format="xml")
    assert PipSize(format="total", as_bytes=True).run("root") is True
    assert capsys.readouterr().out.strip() == "1250"


# ---- several packages: each sized on its own ------------------------------------------------

def test_several_packages_are_sized_side_by_side(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "root==2.0", "--format", "total", "--bytes")
    assert capsys.readouterr().out.splitlines() == [
        " 250  child==1.5", "1250  root==2.0", "together: compatible, 1250 in total"]


def test_the_same_package_twice_is_a_comparison(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "child", "--format", "total", "--bytes")
    assert capsys.readouterr().out.splitlines() == [
        "250  child==1.5", "250  child==1.5", "together: compatible, 250 in total"]


def test_several_packages_tree_has_one_tree_each(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "root==2.0")
    out = capsys.readouterr().out
    assert "child==1.5  200.0 B  (total: 250.0 B)" in out
    assert "root==2.0  1000.0 B  (total: 1.2 KB)" in out
    assert out.index("child==1.5") < out.index("root==2.0")


def test_several_packages_json_is_an_array(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "root==2.0", "--format", "json")
    data = json.loads(capsys.readouterr().out)
    assert [(d["name"], d["total_size_bytes"]) for d in data] == [("child", 250), ("root", 1250)]
    ok_cli(monkeypatch, "child", "--format", "json")
    assert isinstance(json.loads(capsys.readouterr().out), dict)          # one package: still an object


def test_several_packages_list_has_a_header_per_package(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "root==2.0", "--format", "list", "--bytes")
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "child==1.5:" and lines[1] == "total 250"
    assert "root==2.0:" in lines and lines[lines.index("root==2.0:") - 1] == ""


def test_several_packages_trace(monkeypatch, capsys, clean_trace_logger):
    ok_cli(monkeypatch, "child", "root==2.0", "-v", "--format", "total")
    lines = capsys.readouterr().err.splitlines()
    assert lines[0] == "* Resolving 'child', 'root==2.0'"
    assert "* Done, child==1.5: total download size 250.0 B" in lines


def test_one_failing_package_fails_the_run(monkeypatch, capsys):
    assert run_cli(monkeypatch, "child", "no-such-package") == 1
    assert "no-such-package" in capsys.readouterr().err
    assert capsys.readouterr().out == ""


def test_several_names_in_one_string_get_a_hint(monkeypatch, capsys):
    assert run_cli(monkeypatch, "child shared==1.0") == 1
    assert "pass them as separate arguments: pip-size child shared==1.0" in capsys.readouterr().err


def test_together_counts_shared_packages_once_and_honours_skip(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "root==2.0", "--skip", "leaf", "--format", "total", "--bytes")
    assert capsys.readouterr().out.splitlines() == [
        " 200  child==1.5", "1200  root==2.0", "together: compatible, 1200 in total"]


def test_together_says_incompatible_and_why_when_the_versions_clash(monkeypatch, capsys):
    ok_cli(monkeypatch, "root==1.0", "root==2.0", "--format", "total", "--bytes")      # same package, two versions
    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == "together: incompatible"
    assert lines[3] == "  root==1.0 selected, but the request requires root==2.0"


def test_no_together_line_for_one_package(monkeypatch, capsys):
    ok_cli(monkeypatch, "child", "--format", "total", "--bytes")
    assert capsys.readouterr().out.strip() == "250"

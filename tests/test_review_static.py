"""Stage 1: the goreview helper on hand-made weak and good test files."""

import shutil
import subprocess
from pathlib import Path

import pytest

from testgen.review import StaticReviewer, find_test_files, helper_binary

pytestmark = pytest.mark.skipif(shutil.which("go") is None, reason="needs a Go toolchain")

ROOT = Path(__file__).parent.parent
TOY = ROOT / "targets" / "toy" / "strutil"
FIXTURES = Path(__file__).parent / "fixtures" / "review"

# Fixture file -> rules the static stage must report. Empty: it must pass the static stage.
# reimplemented and trivial are weak too, but only the model stage can see that.
EXPECTED = {
    "skip_test.go": ["skip"],
    "log_only_test.go": ["no-assertion"],
    "err_nil_only_test.go": ["err-nil-only"],
    "empty_test.go": ["no-assertion"],
    "fmt_errorf_test.go": ["no-assertion"],
    "good_table_test.go": [],
    "good_helper_test.go": [],
    "reimplemented_test.go": [],
    "trivial_test.go": [],
}


@pytest.fixture(scope="session")
def cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("bin")


@pytest.fixture
def pkg(tmp_path: Path) -> Path:
    dest = tmp_path / "strutil"
    dest.mkdir()
    for name in ("strutil.go", "go.mod"):
        shutil.copy(TOY / name, dest / name)
    return dest


async def rules(pkg: Path, cache: Path) -> list[str]:
    return sorted(f.rule for f in await StaticReviewer(pkg, cache_dir=cache).check())


def test_every_fixture_has_an_expectation() -> None:
    assert sorted(p.name for p in FIXTURES.glob("*_test.go")) == sorted(EXPECTED)


@pytest.mark.parametrize("fixture", sorted(EXPECTED))
def test_fixture_compiles_and_passes(pkg: Path, fixture: str) -> None:
    shutil.copy(FIXTURES / fixture, pkg / fixture)
    result = subprocess.run(["go", "test", "./..."], cwd=pkg, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(("fixture", "expected"), sorted(EXPECTED.items()))
async def test_static_review_of_fixture(pkg: Path, cache: Path, fixture: str, expected: list[str]) -> None:
    shutil.copy(FIXTURES / fixture, pkg / fixture)
    assert await rules(pkg, cache) == expected


async def test_findings_name_file_line_and_test(pkg: Path, cache: Path) -> None:
    shutil.copy(FIXTURES / "skip_test.go", pkg / "strutil_test.go")

    [finding] = await StaticReviewer(pkg, cache_dir=cache).check()

    assert finding.file == "strutil_test.go"
    assert finding.line == 6
    assert finding.test == "TestReverse"
    assert "strutil_test.go:6 TestReverse" in finding.describe()


async def test_no_test_files(pkg: Path, cache: Path) -> None:
    assert await rules(pkg, cache) == ["no-tests"]


async def test_test_file_without_test_functions(pkg: Path, cache: Path) -> None:
    (pkg / "helpers_test.go").write_text("package strutil\n\nfunc helper() int { return 1 }\n")
    assert await rules(pkg, cache) == ["no-tests"]


async def test_unparsable_file(pkg: Path, cache: Path) -> None:
    (pkg / "broken_test.go").write_text("package strutil\n\nfunc TestX(t *testing.T) {\n")
    assert await rules(pkg, cache) == ["parse-error"]


CASES = {
    "value checked after err check": (
        """
        func TestT(t *testing.T) {
            got, err := Truncate("hello", 3)
            if err != nil {
                t.Fatal(err)
            }
            if got != "he…" {
                t.Errorf("got %q", got)
            }
        }""",
        [],
    ),
    "err-only inside subtest closure": (
        """
        func TestT(t *testing.T) {
            t.Run("x", func(t *testing.T) {
                if _, err := Truncate("a", 1); err != nil {
                    t.Errorf("unexpected error %v", err)
                }
            })
        }""",
        ["err-nil-only"],
    ),
    "err == nil check is also err-only": (
        """
        func TestT(t *testing.T) {
            if _, err := Truncate("a", -1); err == nil {
                t.Fatal("want error")
            }
        }""",
        ["err-nil-only"],
    ),
    "helper calling helper counts as assertion": (
        """
        func fail(tb testing.TB, msg string) { tb.Helper(); tb.Fatal(msg) }
        func check(t *testing.T, ok bool) { if !ok { fail(t, "check failed") } }
        func TestT(t *testing.T) { check(t, Reverse("ab") == "ba") }""",
        [],
    ),
    "subtest receiver with another name": (
        """
        func TestT(t *testing.T) {
            t.Run("x", func(st *testing.T) {
                if Reverse("ab") != "ba" {
                    st.Error("wrong")
                }
            })
        }""",
        [],
    ),
    "assertion only in condition is not counted": (
        """
        func TestT(t *testing.T) {
            if Reverse("ab") != "ba" {
                _ = t.Name()
            }
        }""",
        ["no-assertion"],
    ),
    "non-test functions are ignored": (
        """
        func TestMain(m *testing.M) { m.Run() }
        func Testhelper(t *testing.T) {}
        func BenchmarkX(b *testing.B) {}
        func TestReal(t *testing.T) { if WordCount("a") != 1 { t.Error("wrong") } }""",
        [],
    ),
    "skip and no assertion both reported": (
        """
        func TestT(t *testing.T) { t.SkipNow() }""",
        ["no-assertion", "skip"],
    ),
}


@pytest.mark.parametrize(("source", "expected"), CASES.values(), ids=list(CASES))
async def test_rule_details(pkg: Path, cache: Path, source: str, expected: list[str]) -> None:
    (pkg / "x_test.go").write_text(f'package strutil\n\nimport "testing"\n{source}\n')
    assert await rules(pkg, cache) == expected


def test_find_test_files_skips_vendor_testdata_and_hidden(tmp_path: Path) -> None:
    for rel in ["a_test.go", "sub/b_test.go", "vendor/c_test.go", "testdata/d_test.go", ".git/e_test.go"]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("package x\n")
    found = [str(p.relative_to(tmp_path)) for p in find_test_files(tmp_path)]
    assert found == ["a_test.go", "sub/b_test.go"]


async def test_helper_is_built_once(cache: Path) -> None:
    first = await helper_binary(cache)
    mtime = first.stat().st_mtime_ns
    second = await helper_binary(cache)
    assert first == second
    assert second.stat().st_mtime_ns == mtime

import testgen
from testgen.cli import main


def test_package_imports() -> None:
    assert testgen.__version__


def test_cli_accepts_target(capsys) -> None:
    assert main(["targets/toy/strutil"]) == 0
    assert "targets/toy/strutil" in capsys.readouterr().out

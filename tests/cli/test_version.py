"""The distribution and the marketplace installer have separate versions."""

import re
from importlib.metadata import version

import pytest

from secops.cli.cli_client import build_parser


def test_fork_version(capsys):
    parser = build_parser()
    with pytest.raises(SystemExit) as result:
        parser.parse_args(["--version"])
    assert result.value.code == 0
    installed = version("secops")
    assert re.fullmatch(r"\d+\.\d+\.\d+\+5ur\.\d+", installed)
    assert capsys.readouterr().out.strip() == f"secops {installed}"

    args = parser.parse_args(
        "integration marketplace install --integration-name test --version 2".split()
    )
    assert args.version == "2"

"""Lossless statistics cell handling across the SDK and CLI."""

import json
import sys
import unittest
from unittest.mock import patch

import pytest

from secops.chronicle.client import ChronicleClient
from secops.chronicle.stats import process_stats_results
from secops.cli import main
from secops.exceptions import APIError


class TestStatsValues(unittest.TestCase):
    """Check typed cells and safe failures without live requests."""

    def test_boolean_and_uint64_cells(self) -> None:
        """Keep exact types, repeated entries, null positions and padding."""
        high, maximum = "9007199254740993", "18446744073709551615"
        cells = [
            {"boolVal": False},
            {"uint64Val": "0"},
            {"boolVal": True},
            {"uint64Val": high},
            {"nullVal": True},
            {"uint64Val": maximum},
            {"boolVal": False},
            {"int64Val": "-1"},
            {"bytesVal": "/w=="},
        ]
        stats = {
            "results": [
                {"column": "single", "values": [{"value": v} for v in cells]},
                {"column": "many", "values": [{"list": {"values": cells}}]},
            ]
        }
        result = process_stats_results(stats)
        rows = result["rows"]
        expected = [False, "0", True, high, None, maximum, False, -1, "/w=="]
        self.assertEqual([row["single"] for row in rows], expected)
        self.assertEqual(rows[0]["many"], expected)
        self.assertIs(rows[0]["single"], False)
        self.assertIs(rows[0]["many"][2], True)
        self.assertIsNone(rows[-1]["many"])
        empty = {"column": "empty", "values": [{"list": {}}]}
        self.assertEqual(
            process_stats_results({"results": [empty]})["rows"], [{"empty": []}]
        )
        self.assertEqual(
            object.__new__(ChronicleClient)._process_stats_results(
                {"stats": stats}
            ),
            result,
        )

    def test_reject_invalid_values_without_echoing_them(self) -> None:
        """Malformed cells must not turn into plausible data or leak input."""
        invalid = (
            [{"boolVal": v} for v in ("false", 0, 1, None)]
            + [
                {"uint64Val": v}
                for v in (
                    None,
                    False,
                    0,
                    1.5,
                    "",
                    "00",
                    "-1",
                    "+1",
                    "1.0",
                    "1e2",
                    "１",
                    " 1",
                    "1\n",
                    "18446744073709551616",
                    "9" * 5000,
                )
            ]
            + [{"boolVal": False, "uint64Val": "1"}]
        )
        for bad in invalid:
            for cell in ({"value": bad}, {"list": {"values": [bad]}}):
                with self.subTest(field=next(iter(bad)), kind=next(iter(cell))):
                    with self.assertRaisesRegex(
                        APIError, "^Invalid statistics"
                    ):
                        process_stats_results({"results": [{"values": [cell]}]})

    def test_invalid_cell_shapes_and_conversion_errors(self) -> None:
        """Reject conflicting cell types and keep raw values out of errors."""
        for cell in (
            {"value": {"boolVal": True}, "list": {}},
            {"list": {"values": "private-fixture"}},
            {"list": {"values": [None]}},
            {"value": {"int64Val": "private-fixture"}},
            {"value": {"timestampVal": "private-fixture"}},
        ):
            with self.subTest(cell=cell):
                with self.assertRaises(APIError) as caught:
                    process_stats_results({"results": [{"values": [cell]}]})
                self.assertNotIn("private-fixture", str(caught.exception))


@patch("secops.chronicle.stats.chronicle_request")
@patch("secops.cli.cli_client.setup_client")
def test_stats_json_preserves_types_and_rejects_bad_cells(
    setup, request, capsys
):
    """Run the stats command without credentials or network access."""
    setup.return_value = (None, object.__new__(ChronicleClient))
    maximum = "18446744073709551615"
    values = [
        {"value": {"boolVal": False}},
        {"list": {"values": [{"uint64Val": maximum}, {"boolVal": True}]}},
    ]
    request.return_value = {
        "stats": {"results": [{"column": "result", "values": values}]}
    }
    with patch.object(sys, "argv", ["secops", "stats", "--query", "test"]):
        main()
        rows = json.loads(capsys.readouterr().out)["rows"]
        assert rows[0]["result"] is False
        assert rows[1]["result"][0] == maximum
        assert rows[1]["result"][1] is True

        values.append({"value": {"uint64Val": "private-fixture"}})
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 1
        captured = capsys.readouterr()
        assert not captured.out
        assert "uint64Val" in captured.err
        assert "private-fixture" not in captured.err

# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
"""Statistics functionality for Chronicle searches."""

import re
from datetime import datetime
from typing import Any, TYPE_CHECKING

from secops.chronicle.models import APIVersion
from secops.chronicle.utils.request_utils import (
    chronicle_request,
)
from secops.exceptions import APIError

if TYPE_CHECKING:
    from secops.chronicle.client import ChronicleClient


def get_stats(
    client: "ChronicleClient",
    query: str,
    start_time: datetime,
    end_time: datetime,
    max_values: int = 60,
    timeout: int = 120,
    max_events: int = 10000,
    case_insensitive: bool = True,
    max_attempts: int = 30,
    query_dialect: str | None = None,
) -> dict[str, Any]:
    """
    Get statistics from a Chronicle search query using
    the Chronicle V1alpha API.

    Args:
        client: ChronicleClient instance
        query: Chronicle search query in stats format
        start_time: Search start time
        end_time: Search end time
        max_values: Maximum number of values to return per field
        timeout: Timeout in seconds for API request (default: 120)
        max_events: Maximum number of events to process
        case_insensitive: Whether to perform case-insensitive search
                (legacy parameter, not used by new API)
        max_attempts: Legacy parameter kept for backwards compatibility
        query_dialect: Optional YL2 or SQL dialect. Uses the API default
            when omitted.

    Returns:
        Dictionary with search statistics including columns, rows,
        and total_rows

    Raises:
        APIError: If the API request fails
    """
    # Unused parameters, kept for backward compatibility
    _ = (max_events, case_insensitive, max_attempts)

    # Query parameters for the API call
    params = {
        "query": query,
        "timeRange.start_time": start_time.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "timeRange.end_time": end_time.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "limit": max_values,  # Limit to specified number of results
    }
    if query_dialect is not None:
        if query_dialect not in {"YL2", "SQL"}:
            raise ValueError("query_dialect must be YL2 or SQL")
        params["queryDialect"] = query_dialect

    results = chronicle_request(
        client,
        method="GET",
        endpoint_path=":udmSearch",
        api_version=APIVersion.V1ALPHA,
        params=params,
        timeout=timeout,
        error_message="Failed to get stats",
    )

    if "stats" not in results:
        raise APIError("No stats found in response")

    # Process the stats results
    return process_stats_results(results["stats"])


def _stats_value(value: dict[str, Any]) -> Any:
    """Decode a StatsColumnValue identically in scalar and list cells."""
    if not isinstance(value, dict) or len(value) > 1:
        raise APIError("Invalid statistics value")
    if "boolVal" in value:
        flag = value["boolVal"]
        if not isinstance(flag, bool):
            raise APIError("Invalid statistics boolVal")
        return flag
    if "uint64Val" in value:
        number = value["uint64Val"]
        if (
            not isinstance(number, str)
            or not re.fullmatch(r"0|[1-9][0-9]{0,19}", number)
            or int(number) >= 2**64
        ):
            raise APIError("Invalid statistics uint64Val")
        # Preserve the API string even for small values. JSON numbers can round.
        return number
    if "stringVal" in value:
        return value["stringVal"]
    if "bytesVal" in value:
        return value["bytesVal"]
    try:
        if "int64Val" in value:
            return int(value["int64Val"])
        if "doubleVal" in value:
            return float(value["doubleVal"])
        if "timestampVal" in value:
            timestamp = value["timestampVal"].replace("Z", "+00:00")
            return datetime.fromisoformat(timestamp)
    except (AttributeError, TypeError, ValueError, OverflowError):
        # The CLI prints exceptions. Conversion errors can include the input.
        raise APIError("Invalid statistics value") from None
    return None


def _stats_cell(cell: dict[str, Any]) -> Any:
    """Keep list ordering, including null slots and repeated values."""
    if not isinstance(cell, dict) or len(cell) > 1:
        raise APIError("Invalid statistics cell")
    if "value" in cell:
        return _stats_value(cell["value"])
    if "list" in cell:
        items = cell["list"]
        entries = items.get("values", []) if isinstance(items, dict) else None
        if not isinstance(entries, list):
            raise APIError("Invalid statistics list")
        return [_stats_value(item) for item in entries]
    return None


def process_stats_results(stats: dict[str, Any]) -> dict[str, Any]:
    """Process stats search results.

    Args:
        stats: Stats search results from API

    Returns:
        Processed statistics with columns, rows, and total_rows.
        Booleans stay bool and uint64 values stay exact decimal strings.
    """
    processed_results = {"total_rows": 0, "columns": [], "rows": []}

    # Return early if no results
    if not stats or "results" not in stats:
        return processed_results

    # Extract columns
    columns = []
    column_data = {}

    for col_data in stats["results"]:
        col_name = col_data.get("column", "")
        columns.append(col_name)

        column_data[col_name] = [
            _stats_cell(cell) for cell in col_data.get("values", [])
        ]

    # Build result rows
    rows = []
    if columns and all(col in column_data for col in columns):
        max_rows = (
            max(len(column_data[col]) for col in columns) if column_data else 0
        )
        processed_results["total_rows"] = max_rows

        for i in range(max_rows):
            row = {}
            for col in columns:
                col_values = column_data[col]
                row[col] = col_values[i] if i < len(col_values) else None
            rows.append(row)

    processed_results["columns"] = columns
    processed_results["rows"] = rows

    return processed_results

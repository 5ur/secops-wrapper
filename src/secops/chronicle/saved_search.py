# Copyright 2026 Google LLC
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
"""Stable-v1 user saved searches and column sets.

Lists return exactly one page, retaining nextPageToken for caller-bounded paging.
Each helper issues one session request; the existing session retry policy applies.
"""

import re
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from secops.chronicle.models import APIVersion
from secops.chronicle.utils.request_utils import chronicle_request

if TYPE_CHECKING:
    from secops.chronicle.client import ChronicleClient

_SEARCH_FIELDS = {
    "metadata",
    "displayName",
    "query",
    "queryId",
    "userId",
    "description",
    "placeholderNames",
    "placeholderDescriptions",
    "queryType",
    "naturalLanguageQuery",
    "caseInsensitive",
    "columnSetLabel",
    "queryLanguage",
}
_COLUMN_FIELDS = {"metadata", "displayName", "columnIds", "description", "owner"}


def _segment(value: str, field: str) -> str:
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[A-Za-z0-9_.@+~=-]+", value)
        or value == "."
        or ".." in value
    ):
        raise ValueError(f"{field} must be a single resource path segment")
    return quote(value, safe="")


def _collection(user: str, resource: str) -> str:
    return f"users/{_segment(user, 'user')}/{resource}"


def _page_params(page_size: int, page_token: str | None) -> dict[str, Any]:
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or not 1 <= page_size <= 1000
    ):
        raise ValueError("page_size must be 1..1000")
    if page_token is not None and not isinstance(page_token, str):
        raise ValueError("page_token must be a string")
    params: dict[str, Any] = {"pageSize": page_size}
    if page_token:
        params["pageToken"] = page_token
    return params


def _validate_body(body: dict[str, Any], fields: set[str], *, full_body: bool) -> None:
    if not isinstance(body, dict) or not body or set(body) - fields:
        raise ValueError("body must contain supported writable resource fields")
    for field, value in body.items():
        if field == "metadata":
            if not isinstance(value, dict) or set(value) - {"sharingMode"}:
                raise ValueError("metadata supports only sharingMode")
            if "sharingMode" in value and value["sharingMode"] not in (
                "MODE_PRIVATE",
                "MODE_SHARED_WITH_CUSTOMER",
            ):
                raise ValueError("invalid metadata.sharingMode")
        elif field in {"caseInsensitive", "owner"}:
            if not isinstance(value, bool):
                raise ValueError(f"{field} must be a boolean")
        elif field in {"placeholderNames", "placeholderDescriptions", "columnIds"}:
            if not isinstance(value, list) or not all(
                isinstance(item, str) for item in value
            ):
                raise ValueError(f"{field} must be a list of strings")
            if field == "columnIds" and (
                not value or any(not item.strip() for item in value)
            ):
                raise ValueError("columnIds must contain nonempty column identifiers")
        elif not isinstance(value, str):
            raise ValueError(f"{field} must be a string")
    if "query" in body and not body["query"].strip():
        raise ValueError("query must not be empty")
    if (
        "displayName" in body
        and fields is _COLUMN_FIELDS
        and not body["displayName"].strip()
    ):
        raise ValueError("displayName must not be empty")
    if (
        "placeholderNames" in body
        and "placeholderDescriptions" in body
        and len(body["placeholderNames"]) != len(body["placeholderDescriptions"])
    ):
        raise ValueError(
            "placeholderNames and placeholderDescriptions must have equal lengths"
        )
    if full_body:
        required = (
            {"query"} if fields is _SEARCH_FIELDS else {"displayName", "columnIds"}
        )
        if not required <= body.keys():
            raise ValueError(
                f"missing required fields: {', '.join(sorted(required - body.keys()))}"
            )


def _update_mask(mask: str, body: dict[str, Any]) -> str:
    if not isinstance(mask, str) or not mask:
        raise ValueError("an explicit update_mask is required")
    paths = mask.split(",")
    for path in paths:
        if path == "metadata.sharingMode":
            if "sharingMode" not in body.get("metadata", {}):
                raise ValueError("update_mask must refer to supplied fields")
        elif path not in body or path == "metadata":
            raise ValueError("update_mask must name supplied writable fields")
    return mask


def list_saved_searches(
    client: "ChronicleClient",
    *,
    user: str = "me",
    page_size: int = 100,
    page_token: str | None = None,
) -> dict[str, Any]:
    """Return one page of saved searches and its optional nextPageToken."""
    return chronicle_request(
        client,
        "GET",
        _collection(user, "searchQueries"),
        api_version=APIVersion.V1,
        params=_page_params(page_size, page_token),
        error_message="Failed to list saved searches",
    )


def get_saved_search(
    client: "ChronicleClient",
    search_query_id: str,
    *,
    user: str = "me",
) -> dict[str, Any]:
    """Get a saved search by its resource ID (not a full resource name)."""
    return chronicle_request(
        client,
        "GET",
        f"{_collection(user, 'searchQueries')}/{_segment(search_query_id, 'search_query_id')}",
        api_version=APIVersion.V1,
        error_message="Failed to get saved search",
    )


def create_saved_search(
    client: "ChronicleClient",
    search_query_id: str,
    body: dict[str, Any],
    *,
    user: str = "me",
) -> dict[str, Any]:
    """Create a saved search with an explicit ID and native SearchQuery fields."""
    query_id = _segment(search_query_id, "search_query_id")
    _validate_body(body, _SEARCH_FIELDS, full_body=True)
    return chronicle_request(
        client,
        "POST",
        _collection(user, "searchQueries"),
        api_version=APIVersion.V1,
        params={"searchQueryId": search_query_id},
        json=body,
        error_message=f"Failed to create saved search {query_id}",
    )


def update_saved_search(
    client: "ChronicleClient",
    search_query_id: str,
    body: dict[str, Any],
    *,
    update_mask: str,
    user: str = "me",
) -> dict[str, Any]:
    """Patch only explicitly masked fields; use empty strings to clear text."""
    _validate_body(body, _SEARCH_FIELDS, full_body=False)
    return _patch_saved_search(
        client,
        search_query_id,
        body,
        user=user,
        params={"updateMask": _update_mask(update_mask, body)},
    )


def replace_saved_search(
    client: "ChronicleClient",
    search_query_id: str,
    body: dict[str, Any],
    *,
    user: str = "me",
) -> dict[str, Any]:
    """Patch a complete writable SearchQuery without a field mask.

    Supply all writable fields to retain, including the query and sharing mode.
    Omitted fields can reset, and this operation does not check for stale data.
    """
    _validate_body(body, _SEARCH_FIELDS, full_body=True)
    if "sharingMode" not in body.get("metadata", {}):
        raise ValueError("replacement requires metadata.sharingMode")
    if bool(body.get("placeholderNames")) != bool(body.get("placeholderDescriptions")):
        raise ValueError("replacement requires both populated placeholder lists")
    return _patch_saved_search(client, search_query_id, body, user=user, params=None)


def _patch_saved_search(
    client: "ChronicleClient",
    search_query_id: str,
    body: dict[str, Any],
    *,
    user: str,
    params: dict[str, Any] | None,
) -> dict[str, Any]:
    """Send a saved-search update through the stable API."""
    query_id = _segment(search_query_id, "search_query_id")
    return chronicle_request(
        client,
        "PATCH",
        f"{_collection(user, 'searchQueries')}/{query_id}",
        api_version=APIVersion.V1,
        params=params,
        json=body,
        error_message="Failed to update saved search",
    )


def list_saved_column_sets(
    client: "ChronicleClient",
    *,
    user: str = "me",
    page_size: int = 100,
    page_token: str | None = None,
) -> dict[str, Any]:
    """Return one page of saved column sets and its optional nextPageToken."""
    return chronicle_request(
        client,
        "GET",
        _collection(user, "savedColumnSets"),
        api_version=APIVersion.V1,
        params=_page_params(page_size, page_token),
        error_message="Failed to list saved column sets",
    )


def get_saved_column_set(
    client: "ChronicleClient",
    column_set_id: str,
    *,
    user: str = "me",
) -> dict[str, Any]:
    """Get a saved column set by its server-assigned resource ID."""
    return chronicle_request(
        client,
        "GET",
        f"{_collection(user, 'savedColumnSets')}/{_segment(column_set_id, 'column_set_id')}",
        api_version=APIVersion.V1,
        error_message="Failed to get saved column set",
    )


def create_saved_column_set(
    client: "ChronicleClient",
    body: dict[str, Any],
    *,
    user: str = "me",
) -> dict[str, Any]:
    """Create a column set; the service assigns its resource ID."""
    _validate_body(body, _COLUMN_FIELDS, full_body=True)
    return chronicle_request(
        client,
        "POST",
        _collection(user, "savedColumnSets"),
        api_version=APIVersion.V1,
        json=body,
        error_message="Failed to create saved column set",
    )


def update_saved_column_set(
    client: "ChronicleClient",
    column_set_id: str,
    body: dict[str, Any],
    *,
    update_mask: str,
    user: str = "me",
) -> dict[str, Any]:
    """Patch only explicitly masked column-set fields."""
    column_id = _segment(column_set_id, "column_set_id")
    _validate_body(body, _COLUMN_FIELDS, full_body=False)
    return chronicle_request(
        client,
        "PATCH",
        f"{_collection(user, 'savedColumnSets')}/{column_id}",
        api_version=APIVersion.V1,
        params={"updateMask": _update_mask(update_mask, body)},
        json=body,
        error_message="Failed to update saved column set",
    )

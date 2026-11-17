"""Read parsed events and enriched fields through the stable API."""

import re
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from secops.chronicle.models import APIVersion
from secops.chronicle.utils.request_utils import chronicle_request

if TYPE_CHECKING:
    from secops.chronicle.client import ChronicleClient


def _event_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9+/_=-]+", value):
        raise ValueError("event_id must be a raw Base64 event ID, not a URL")
    return quote(value, safe="")


def get_event(client: "ChronicleClient", event_id: str) -> dict[str, Any]:
    """Get an Event by raw metadata.id, without decoding or merging fields."""
    return chronicle_request(
        client,
        "GET",
        f"events/{_event_id(event_id)}",
        api_version=APIVersion.V1,
        error_message="Failed to get event",
    )


def fetch_enriched_event(client: "ChronicleClient", event_id: str) -> dict[str, Any]:
    """Get enriched UDM and native enrichment provenance for a standalone event."""
    return chronicle_request(
        client,
        "GET",
        f"events/{_event_id(event_id)}:fetchEnrichedEvent",
        api_version=APIVersion.V1,
        error_message="Failed to fetch enriched event",
    )

"""Saved-search requests stay on the stable API and preserve native resources."""

import unittest
from datetime import datetime, timezone
from unittest import mock

import requests

import secops.chronicle as public_api
from secops.chronicle import saved_search
from secops.chronicle.client import ChronicleClient
from secops.chronicle.models import APIVersion
from secops.chronicle.stats import get_stats
from secops.exceptions import APIError

REPLACEMENT = {
    "query": "principal.hostname = ${HOSTNAME}",
    "displayName": "Test",
    "description": "",
    "metadata": {"sharingMode": "MODE_SHARED_WITH_CUSTOMER"},
    "placeholderNames": ["HOSTNAME"],
    "placeholderDescriptions": ["Host name"],
    "queryId": "AQIDBAUGBwgJCgsMDQ4PEA==",
    "queryLanguage": "QUERY_LANGUAGE_YL2",
    "queryType": "QUERY_TYPE_UDM_QUERY",
    "userId": "user-1",
}


class SavedSearchTests(unittest.TestCase):
    def setUp(self):
        self.client = mock.MagicMock()
        self.client.base_url.return_value = "https://eu-chronicle.googleapis.com/v1"
        self.client.instance_id = "projects/test/locations/eu/instances/test"
        self.base = (
            f"{self.client.base_url.return_value}/{self.client.instance_id}/users/me"
        )
        self.response = self.client.session.request.return_value
        self.response.status_code = 200
        self.response.json.return_value = {
            "name": "native-name",
            "metadata": {"owner": True},
        }

    def assert_request(self, method, path, *, params=None, body=None):
        self.client.base_url.assert_called_once_with(APIVersion.V1)
        self.client.session.request.assert_called_once()
        request = self.client.session.request.call_args.kwargs
        self.assertEqual(request["method"], method)
        self.assertEqual(request["url"], f"{self.base}/{path}")
        self.assertEqual(request["params"], params)
        self.assertEqual(request["json"], body)
        self.assertIn("x-goog-api-client", request["headers"])

    def test_all_resource_request_shapes(self):
        search = {"query": 'metadata.log_type = "TEST"', "displayName": "Test"}
        columns = {"displayName": "Devices", "columnIds": ["principal.hostname"]}
        cases = [
            (
                "list_saved_searches",
                (),
                {},
                "GET",
                "searchQueries",
                {"pageSize": 100},
                None,
            ),
            (
                "get_saved_search",
                ("query-1",),
                {},
                "GET",
                "searchQueries/query-1",
                None,
                None,
            ),
            (
                "create_saved_search",
                ("query-1", search),
                {},
                "POST",
                "searchQueries",
                {"searchQueryId": "query-1"},
                search,
            ),
            (
                "update_saved_search",
                ("query-1", {"description": ""}),
                {"update_mask": "description"},
                "PATCH",
                "searchQueries/query-1",
                {"updateMask": "description"},
                {"description": ""},
            ),
            (
                "replace_saved_search",
                ("query-1", REPLACEMENT),
                {},
                "PATCH",
                "searchQueries/query-1",
                None,
                REPLACEMENT,
            ),
            (
                "list_saved_column_sets",
                (),
                {},
                "GET",
                "savedColumnSets",
                {"pageSize": 100},
                None,
            ),
            (
                "get_saved_column_set",
                ("server-id",),
                {},
                "GET",
                "savedColumnSets/server-id",
                None,
                None,
            ),
            (
                "create_saved_column_set",
                (columns,),
                {},
                "POST",
                "savedColumnSets",
                None,
                columns,
            ),
            (
                "update_saved_column_set",
                ("server-id", columns),
                {"update_mask": "displayName,columnIds"},
                "PATCH",
                "savedColumnSets/server-id",
                {"updateMask": "displayName,columnIds"},
                columns,
            ),
        ]
        for name, args, kwargs, method, path, params, body in cases:
            with self.subTest(name=name):
                self.client.reset_mock()
                result = getattr(saved_search, name)(self.client, *args, **kwargs)
                self.assertIs(result, self.response.json.return_value)
                self.assert_request(method, path, params=params, body=body)

    def test_single_page_and_explicit_next_page(self):
        page = {"searchQueries": [{"name": "one"}], "nextPageToken": "opaque/token+="}
        self.response.json.return_value = page
        result = saved_search.list_saved_searches(self.client, page_size=5)
        self.assertIs(result, page)
        self.assert_request("GET", "searchQueries", params={"pageSize": 5})
        self.client.reset_mock()
        saved_search.list_saved_searches(
            self.client, page_size=5, page_token=result["nextPageToken"]
        )
        self.assert_request(
            "GET",
            "searchQueries",
            params={"pageSize": 5, "pageToken": "opaque/token+="},
        )

    def test_explicit_sharing_mask_preserves_body(self):
        body = {"metadata": {"sharingMode": "MODE_SHARED_WITH_CUSTOMER"}}
        saved_search.update_saved_search(
            self.client, "query-1", body, update_mask="metadata.sharingMode"
        )
        self.assert_request(
            "PATCH",
            "searchQueries/query-1",
            params={"updateMask": "metadata.sharingMode"},
            body=body,
        )
        self.assertEqual(
            body, {"metadata": {"sharingMode": "MODE_SHARED_WITH_CUSTOMER"}}
        )

    def test_user_is_one_encoded_path_segment(self):
        saved_search.get_saved_search(
            self.client, "query-1", user="user+test@example.com"
        )
        url = self.client.session.request.call_args.kwargs["url"]
        self.assertIn("/users/user%2Btest%40example.com/searchQueries/query-1", url)

    def test_replace_rejects_invalid_body_or_path_without_request(self):
        missing_descriptions = REPLACEMENT.copy()
        missing_descriptions.pop("placeholderDescriptions")
        for query_id, body, user in (
            ("query-1", {"query": "x"}, "me"),
            ("query-1", {"metadata": REPLACEMENT["metadata"]}, "me"),
            ("query-1", {**REPLACEMENT, "query": " "}, "me"),
            ("query-1", {**REPLACEMENT, "metadata": {"owner": True}}, "me"),
            ("query-1", {**REPLACEMENT, "name": "server-generated"}, "me"),
            ("query-1", {**REPLACEMENT, "placeholderDescriptions": []}, "me"),
            ("query-1", missing_descriptions, "me"),
            ("query-1", {**REPLACEMENT, "metadata": {}}, "me"),
            ("a/b", REPLACEMENT, "me"),
            ("query-1", REPLACEMENT, "a/b"),
        ):
            with self.subTest(body=body, user=user), self.assertRaises(ValueError):
                saved_search.replace_saved_search(
                    self.client, query_id, body, user=user
                )
        self.client.session.request.assert_not_called()

    def test_replace_accepts_search_without_placeholders(self):
        body = {
            "query": 'metadata.log_type = "TEST"',
            "metadata": {"sharingMode": "MODE_PRIVATE"},
        }
        saved_search.replace_saved_search(self.client, "query-1", body)
        self.assert_request("PATCH", "searchQueries/query-1", body=body)

    def test_replace_propagates_failure_without_fallback(self):
        self.client.session.request.side_effect = requests.ConnectionError(
            "disconnected"
        )
        with self.assertRaisesRegex(APIError, "ConnectionError"):
            saved_search.replace_saved_search(self.client, "query-1", REPLACEMENT)
        self.client.session.request.assert_called_once()

    def test_bad_ids_and_users_never_issue_request(self):
        invalid = [
            "",
            ".",
            "..",
            "a..b",
            "a/b",
            "a\\b",
            "%2f",
            "x?y",
            "x#y",
            "x y",
            "x\n",
            None,
        ]
        for value in invalid:
            with self.subTest(create=value), self.assertRaises(ValueError):
                saved_search.create_saved_search(self.client, value, {"query": "x"})
            for field in ("user", "search_query_id", "column_set_id"):
                with (
                    self.subTest(value=value, field=field),
                    self.assertRaises(ValueError),
                ):
                    if field == "user":
                        saved_search.list_saved_searches(self.client, user=value)
                    elif field == "search_query_id":
                        saved_search.get_saved_search(self.client, value)
                    else:
                        saved_search.get_saved_column_set(self.client, value)
        self.client.session.request.assert_not_called()

    def test_bad_pages_never_issue_request(self):
        for function in (
            saved_search.list_saved_searches,
            saved_search.list_saved_column_sets,
        ):
            for size in (0, 1001, True, 1.5, "100"):
                with self.subTest(size=size), self.assertRaises(ValueError):
                    function(self.client, page_size=size)
            with self.assertRaises(ValueError):
                function(self.client, page_token=42)
        self.client.session.request.assert_not_called()

    def test_invalid_write_fields_and_masks_never_issue_request(self):
        searches = [
            {},
            {"description": "missing query"},
            {"query": " "},
            {"query": "x", "name": "not-writable"},
            {"query": "x", "metadata": {"createTime": "not-writable"}},
            {"query": "x", "metadata": {"sharingMode": "PUBLIC"}},
            {"query": "x", "caseInsensitive": "true"},
            {"query": "x", "placeholderNames": ["x"], "placeholderDescriptions": []},
        ]
        for body in searches:
            with self.subTest(body=body), self.assertRaises(ValueError):
                saved_search.create_saved_search(self.client, "query-1", body)
        for body in (
            {"displayName": "x"},
            {"displayName": "", "columnIds": ["x"]},
            {"displayName": "x", "columnIds": []},
            {"displayName": "x", "columnIds": [""]},
            {"displayName": "x", "columnIds": [1]},
        ):
            with self.subTest(body=body), self.assertRaises(ValueError):
                saved_search.create_saved_column_set(self.client, body)
        for mask in (
            None,
            "",
            "*",
            "name",
            "description,query",
            "metadata",
            "metadata.sharingMode",
            " description",
        ):
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                saved_search.update_saved_search(
                    self.client, "query-1", {"description": "x"}, update_mask=mask
                )
        self.client.session.request.assert_not_called()

    def test_http_errors_and_transport_errors_use_existing_api_error(self):
        self.response.status_code = 403
        self.response.json.return_value = {"error": {"message": "denied"}}
        with self.assertRaisesRegex(APIError, "status=403"):
            saved_search.create_saved_search(self.client, "query-1", {"query": "x"})
        self.client.session.request.assert_called_once()
        self.client.session.request.reset_mock()
        self.client.session.request.side_effect = requests.ConnectionError(
            "disconnected"
        )
        with self.assertRaisesRegex(APIError, "ConnectionError"):
            saved_search.create_saved_column_set(
                self.client, {"displayName": "x", "columnIds": ["x"]}
            )
        self.client.session.request.assert_called_once()

    def test_non_json_success_is_error_without_retry(self):
        self.response.json.side_effect = ValueError("not json")
        self.response.text = "unexpected text"
        self.response.headers = {"Content-Type": "text/plain"}
        with self.assertRaisesRegex(APIError, "Expected JSON response"):
            saved_search.get_saved_search(self.client, "query-1")
        self.client.session.request.assert_called_once()

    def test_client_methods_and_public_exports_delegate(self):
        client = ChronicleClient.__new__(ChronicleClient)
        cases = [
            (
                "list_saved_searches",
                (),
                {"user": "me", "page_size": 100, "page_token": None},
            ),
            ("get_saved_search", ("id",), {"user": "me"}),
            ("create_saved_search", ("id", {"query": "x"}), {"user": "me"}),
            (
                "update_saved_search",
                ("id", {"query": "x"}),
                {"user": "me", "update_mask": "query"},
            ),
            ("replace_saved_search", ("id", REPLACEMENT), {"user": "me"}),
            (
                "list_saved_column_sets",
                (),
                {"user": "me", "page_size": 100, "page_token": None},
            ),
            ("get_saved_column_set", ("id",), {"user": "me"}),
            (
                "create_saved_column_set",
                ({"displayName": "x", "columnIds": ["x"]},),
                {"user": "me"},
            ),
            (
                "update_saved_column_set",
                ("id", {"description": "x"}),
                {"user": "me", "update_mask": "description"},
            ),
        ]
        for name, args, kwargs in cases:
            with (
                self.subTest(name=name),
                mock.patch(f"secops.chronicle.client._{name}") as function,
            ):
                self.assertIs(getattr(public_api, name), getattr(saved_search, name))
                self.assertIs(
                    getattr(client, name)(*args, **kwargs), function.return_value
                )
                function.assert_called_once_with(client, *args, **kwargs)


class StatsDialectTests(unittest.TestCase):
    @mock.patch("secops.chronicle.stats.chronicle_request")
    def test_optional_dialects_and_unchanged_default(self, request):
        request.return_value = {"stats": {"results": []}}
        now = datetime.now(tz=timezone.utc)
        for dialect in (None, "YL2", "SQL"):
            with self.subTest(dialect=dialect):
                get_stats(mock.MagicMock(), "query", now, now, query_dialect=dialect)
                params = request.call_args.kwargs["params"]
                if dialect is None:
                    self.assertNotIn("queryDialect", params)
                else:
                    self.assertEqual(params["queryDialect"], dialect)
        request.reset_mock()
        with self.assertRaises(ValueError):
            get_stats(mock.MagicMock(), "query", now, now, query_dialect="unknown")
        request.assert_not_called()

    @mock.patch("secops.chronicle.client._get_stats")
    def test_client_forwards_optional_dialect(self, get_stats_function):
        client = ChronicleClient.__new__(ChronicleClient)
        now = datetime.now(tz=timezone.utc)
        client.get_stats("query", now, now, query_dialect="SQL")
        self.assertEqual(get_stats_function.call_args.kwargs["query_dialect"], "SQL")


if __name__ == "__main__":
    unittest.main()

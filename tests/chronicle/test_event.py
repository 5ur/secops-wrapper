"""Event evidence reads preserve scope, URL encoding and server provenance."""

import unittest
from unittest import mock

import requests
import secops.chronicle as public_api
from secops.chronicle import event
from secops.chronicle.client import ChronicleClient
from secops.chronicle.models import APIVersion
from secops.chronicle.utils.url_utils import validate_request_url
from secops.exceptions import APIError


class EventTests(unittest.TestCase):
    def setUp(self):
        self.client = mock.MagicMock()
        self.client.base_url.return_value = "https://eu-chronicle.googleapis.com/v1"
        self.client.instance_id = "projects/test/locations/eu/instances/test"
        self.body = {"udm": {"target": {"user": {"productObjectId": "source-id"}}}, "udmEnrichedFields": {"target.user.userid": {"sources": [{"displayName": "source"}]}}}
        self.response = requests.Response()
        self.response.status_code = 200
        self.response.json = mock.Mock(return_value=self.body)
        self.client.session.request.return_value = self.response

    def test_both_gets_encode_raw_id_once_and_preserve_body(self):
        for method, suffix in [(event.get_event, ""), (event.fetch_enriched_event, ":fetchEnrichedEvent")]:
            with self.subTest(suffix=suffix):
                self.assertIs(method(self.client, "a+b/c=="), self.body)
                call = self.client.session.request.call_args.kwargs
                self.assertEqual(call["method"], "GET")
                self.assertEqual(call["url"], "https://eu-chronicle.googleapis.com/v1/projects/test/locations/eu/instances/test/events/a%2Bb%2Fc%3D%3D"+suffix)
                self.assertIsNone(call["json"])
                self.assertIsNone(call["params"])
                self.assertIn("x-goog-api-client", call["headers"])
                self.client.base_url.assert_called_with(APIVersion.V1)
        self.assertEqual(self.client.session.request.call_count, 2)

    def test_encoded_slash_is_scoped_to_event_reads(self):
        hosts = frozenset({"eu-chronicle.googleapis.com"})
        base = f"{self.client.base_url()}/{self.client.instance_id}"
        for url in (
            f"{base}/rules/a%2Fb",
            f"{base}/events/a%2Fb:delete",
            f"{base}/events/a%252Fb",
            f"{base}/events/a%2Fb.extra",
            f"{base}/events/a%2Fb/other",
            f"{base}/events/a%2Fb".replace("/v1/", "/v1alpha/"),
            f"{base}/events/a%2Fb".replace("googleapis.com", "example.com"),
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_request_url(url, allowed_hosts=hosts)

    def test_invalid_input_never_makes_a_request(self):
        for value in [None, 1, [], "", "a b", "a\nb", "a%b", "../x", "x?y=1", "https://other.invalid/x"]:
            for method in [event.get_event, event.fetch_enriched_event]:
                with self.subTest(value=value, method=method):
                    with self.assertRaises(ValueError):
                        method(self.client, value)
        self.client.session.request.assert_not_called()

    def test_permission_and_server_errors_propagate_without_fallback(self):
        for status in [403, 404, 500]:
            for method in [event.get_event, event.fetch_enriched_event]:
                with self.subTest(status=status, method=method):
                    self.response.status_code = status
                    self.response.json.return_value = {"error": {"code": status}}
                    self.client.session.request.reset_mock()
                    with self.assertRaises(APIError):
                        method(self.client, "AAAA")
                    self.assertEqual(self.client.session.request.call_count, 1)

    def test_client_and_package_exports(self):
        self.assertIs(public_api.get_event, event.get_event)
        self.assertIs(public_api.fetch_enriched_event, event.fetch_enriched_event)
        with mock.patch("secops.chronicle.client._get_event", return_value=self.body) as get:
            self.assertIs(ChronicleClient.get_event(self.client, "AAAA"), self.body)
            get.assert_called_once_with(self.client, "AAAA")
        with mock.patch("secops.chronicle.client._fetch_enriched_event", return_value=self.body) as enriched:
            self.assertIs(ChronicleClient.fetch_enriched_event(self.client, "AAAA"), self.body)
            enriched.assert_called_once_with(self.client, "AAAA")


if __name__ == "__main__":
    unittest.main()

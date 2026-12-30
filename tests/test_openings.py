import gzip
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch

from api import app
from core.openings import MAX_RESPONSE, OpeningsCache, _opening, _read_board, fetch_openings


URL = "https://jobs.ashbyhq.com/PostHog/c3d98360-2514-4ad4-9a79-dc5c273894f9"
POST = {
    "title": "Analytics Engineer",
    "isListed": True,
    "publishedAt": "2026-01-01T15:00:00.000+00:00",
    "location": "Bengaluru",
    "address": {"postalAddress": {"addressCountry": "India"}},
    "secondaryLocations": [{"location": "Delhi"}],
    "workplaceType": "Hybrid",
    "isRemote": True,
    "employmentType": "FullTime",
    "jobUrl": URL,
    "applyUrl": URL + "/application",
    "descriptionPlain": "We use SQL, Python and JavaScript.\nNo experience with Docker.",
    "descriptionHtml": "<h2>Not displayed</h2>",
}


class OpeningsTest(TestCase):
    @staticmethod
    def response(data, encoding=""):
        body = BytesIO(data)
        body.headers = {"Content-Encoding": encoding}
        return body

    def test_keeps_paired_employer_links_and_positive_skill_mentions_only(self):
        row = _opening("posthog", POST)
        self.assertEqual(row["company"], "PostHog")
        self.assertEqual(row["job_url"], URL)
        self.assertEqual(row["apply_url"], URL + "/application")
        self.assertEqual(row["location"], "Bengaluru, India · Delhi")
        self.assertEqual(row["workplace"], "Hybrid")
        self.assertCountEqual(row["skills"], ["python", "sql", "javascript"])
        self.assertNotIn("descriptionPlain", row)
        self.assertNotIn("descriptionHtml", row)

    def test_rejects_unlisted_irrelevant_or_incomplete_rows(self):
        for edit in (
            {"isListed": False}, {"isListed": "True"}, {"title": "Office Manager"},
            {"descriptionPlain": "SQL only"}, {"descriptionPlain": None},
            {"publishedAt": "yesterday"}, {"applyUrl": None}, {"jobUrl": 42},
        ):
            with self.subTest(edit=edit):
                self.assertIsNone(_opening("posthog", POST | edit))

    def test_never_invents_an_apply_url_or_links_to_another_board(self):
        for url in (
            URL.replace("PostHog", "elsewhere"), URL.replace("https:", "http:"),
            URL.replace("ashbyhq.com", "ashbyhq.com.invalid"), URL + "?source=example",
            URL.replace("PostHog", "../PostHog"), "javascript:alert(1)",
        ):
            with self.subTest(url=url):
                row = POST | {"jobUrl": url, "applyUrl": url + "/application"}
                self.assertIsNone(_opening("posthog", row))
        self.assertIsNone(_opening("posthog", POST | {"applyUrl": URL + "/application?redirect=other"}))

    @patch("core.openings.BOARDS", {"posthog": "PostHog", "other": "Other"})
    @patch("core.openings._read_board")
    def test_partial_outage_and_duplicate_listings(self, read):
        def source(slug):
            if slug == "other":
                raise TimeoutError
            return [POST, None, POST]

        read.side_effect = source
        feed = fetch_openings()
        self.assertEqual(feed["unavailable"], ["other"])
        self.assertEqual(feed["sources"], ["posthog"])
        self.assertEqual(len(feed["jobs"]), 1)
        self.assertTrue(feed["fetched_at"].endswith("Z"))

    @patch("core.openings.build_opener")
    def test_bounds_and_validates_board_data(self, opener):
        for invalid in (b"not json", b"[]", b'{"jobs":{}}', b" " * (MAX_RESPONSE + 1)):
            opener.return_value.open.return_value = self.response(invalid)
            with self.assertRaises(ValueError):
                _read_board("linear")
        opener.return_value.open.return_value = self.response(json.dumps({"jobs": [POST]}).encode())
        self.assertEqual(_read_board("linear"), [POST])
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "https://api.ashbyhq.com/posting-api/job-board/linear")
        self.assertIsNone(request.data)

    @patch("core.openings.build_opener")
    def test_compressed_feed_enforces_the_limit_after_decompression(self, opener):
        body = gzip.compress(json.dumps({"jobs": [POST]}).encode())
        opener.return_value.open.return_value = self.response(body, "gzip")
        self.assertEqual(_read_board("linear"), [POST])
        body = gzip.compress(b" " * (MAX_RESPONSE + 1))
        opener.return_value.open.return_value = self.response(body, "gzip")
        with self.assertRaisesRegex(ValueError, "Oversized"):
            _read_board("linear")

    @patch("core.openings.monotonic", side_effect=[0, 11])
    @patch("core.openings.build_opener")
    def test_slow_download_has_a_deadline(self, opener, clock):
        opener.return_value.open.return_value = self.response(b'{"jobs":[]}')
        with self.assertRaises(TimeoutError):
            _read_board("linear")

    @patch("core.openings.fetch_openings")
    @patch("api.openings_cache", new_callable=OpeningsCache)
    def test_feed_endpoint_is_shared_and_independent_from_analysis(self, cache, fetch):
        fetch.return_value = {"jobs": [_opening("posthog", POST)]}
        with app.test_client() as client:
            self.assertEqual(client.post("/demo").status_code, 200)
            fetch.assert_not_called()
            self.assertEqual(client.post("/openings").status_code, 405)
            self.assertEqual(client.get("/openings").get_json(), fetch.return_value)
            self.assertEqual(client.get("/openings?skill=ignore").get_json(), fetch.return_value)
            fetch.assert_called_once_with()

    @patch("core.openings.monotonic")
    @patch("core.openings.fetch_openings")
    def test_short_retry_after_empty_feed_and_regular_refresh_after_success(self, fetch, clock):
        cache = OpeningsCache()
        fetch.side_effect = [{"jobs": []}, {"jobs": [POST]}, {"jobs": []}]
        clock.return_value = 0
        self.assertFalse(cache.get()["jobs"])
        clock.return_value = 59
        self.assertFalse(cache.get()["jobs"])
        clock.return_value = 60
        self.assertTrue(cache.get()["jobs"])
        clock.return_value = 959
        self.assertTrue(cache.get()["jobs"])
        clock.return_value = 960
        self.assertFalse(cache.get()["jobs"])
        self.assertEqual(fetch.call_count, 3)

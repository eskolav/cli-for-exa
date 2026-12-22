"""Unit tests for the exa CLI. No test touches the network."""

import email.message
import http.client
import importlib.machinery
import importlib.util
import io
import json
import os
import ssl
import subprocess
import sys
import textwrap
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

SCRIPT = Path(__file__).resolve().parent.parent / "exa"


def load_script():
    """Load the extension-less `exa` script as a module."""
    loader = importlib.machinery.SourceFileLoader("exa", str(SCRIPT))
    spec = importlib.util.spec_from_loader("exa", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


exa = load_script()


def parse(*argv):
    return exa.build_parser().parse_args(list(argv))


class SearchBodyTests(unittest.TestCase):
    def test_search_defaults(self):
        self.assertEqual(
            exa.build_search_body(parse("search", "llm news")),
            {
                "query": "llm news",
                "type": "auto",
                "numResults": 5,
                "contents": {"highlights": True},
            },
        )

    def test_search_all_filters(self):
        body = exa.build_search_body(
            parse(
                "search", "q", "-n", "3", "--type", "deep",
                "--category", "news",
                "--include-domain", "a.com", "--include-domain", "b.com",
                "--exclude-domain", "c.com",
                "--after", "2026-01-01", "--before", "2026-06-01",
                "--location", "FI",
                "--text", "--max-chars", "2000", "--max-age", "24",
            )
        )
        self.assertEqual(
            body,
            {
                "query": "q",
                "type": "deep",
                "numResults": 3,
                "category": "news",
                "includeDomains": ["a.com", "b.com"],
                "excludeDomains": ["c.com"],
                "startPublishedDate": "2026-01-01",
                "endPublishedDate": "2026-06-01",
                "userLocation": "FI",
                "contents": {"text": {"maxCharacters": 2000}, "maxAgeHours": 24},
            },
        )

    def test_search_no_contents_omits_contents_key(self):
        body = exa.build_search_body(parse("search", "q", "--no-contents"))
        self.assertNotIn("contents", body)

    def test_search_highlights_max_chars(self):
        body = exa.build_search_body(parse("search", "q", "--max-chars", "500"))
        self.assertEqual(body["contents"], {"highlights": {"maxCharacters": 500}})

    def test_search_text_without_limit(self):
        body = exa.build_search_body(parse("search", "q", "--text"))
        self.assertEqual(body["contents"], {"text": True})

    def test_search_summary(self):
        body = exa.build_search_body(parse("search", "q", "--summary"))
        self.assertEqual(body["contents"], {"summary": True})

    def test_search_category_with_space(self):
        body = exa.build_search_body(parse("search", "q", "--category", "financial report"))
        self.assertEqual(body["category"], "financial report")

    def test_search_max_chars_with_summary_is_usage_error(self):
        with self.assertRaises(exa.UsageError):
            exa.build_search_body(parse("search", "q", "--summary", "--max-chars", "100"))

    def test_search_max_age_with_no_contents_is_usage_error(self):
        with self.assertRaises(exa.UsageError):
            exa.build_search_body(parse("search", "q", "--no-contents", "--max-age", "1"))

    def test_search_empty_query_is_usage_error(self):
        with self.assertRaises(exa.UsageError):
            exa.build_search_body(parse("search", "   "))

    def test_search_num_out_of_range_exits_2(self):
        for value in ("0", "101", "-1", "abc"):
            with self.subTest(value=value):
                with self.assertRaises(SystemExit) as caught:
                    with _quiet_stderr():
                        parse("search", "q", "-n", value)
                self.assertEqual(caught.exception.code, 2)

    def test_search_content_modes_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit) as caught:
            with _quiet_stderr():
                parse("search", "q", "--text", "--summary")
        self.assertEqual(caught.exception.code, 2)


class ContentsBodyTests(unittest.TestCase):
    def test_contents_defaults(self):
        self.assertEqual(
            exa.build_contents_body(parse("contents", "https://a.com", "https://b.com")),
            {
                "urls": ["https://a.com", "https://b.com"],
                "text": {"maxCharacters": 10000},
            },
        )

    def test_contents_max_chars_zero_is_unlimited(self):
        body = exa.build_contents_body(parse("contents", "https://a.com", "--max-chars", "0"))
        self.assertIs(body["text"], True)

    def test_contents_highlights_with_query(self):
        body = exa.build_contents_body(
            parse("contents", "https://a.com", "--highlights", "--query", "pricing")
        )
        self.assertEqual(body, {"urls": ["https://a.com"], "highlights": {"query": "pricing"}})

    def test_contents_highlights_plain(self):
        body = exa.build_contents_body(parse("contents", "https://a.com", "--highlights"))
        self.assertIs(body["highlights"], True)
        self.assertNotIn("text", body)

    def test_contents_summary_with_query(self):
        body = exa.build_contents_body(
            parse("contents", "https://a.com", "--summary", "--query", "x")
        )
        self.assertEqual(body["summary"], {"query": "x"})
        self.assertNotIn("text", body)

    def test_contents_query_with_text_is_usage_error(self):
        with self.assertRaises(exa.UsageError):
            exa.build_contents_body(parse("contents", "https://a.com", "--query", "x"))

    def test_contents_max_chars_with_summary_is_usage_error(self):
        with self.assertRaises(exa.UsageError):
            exa.build_contents_body(
                parse("contents", "https://a.com", "--summary", "--max-chars", "100")
            )

    def test_contents_subpages_links_max_age(self):
        body = exa.build_contents_body(
            parse(
                "contents", "https://a.com",
                "--subpages", "5",
                "--subpage-target", "api", "--subpage-target", "pricing",
                "--links", "10", "--max-age", "0",
            )
        )
        self.assertEqual(body["subpages"], 5)
        self.assertEqual(body["subpageTarget"], ["api", "pricing"])
        self.assertEqual(body["extras"], {"links": 10})
        self.assertEqual(body["maxAgeHours"], 0)

    def test_contents_fields_are_top_level(self):
        body = exa.build_contents_body(parse("contents", "https://a.com"))
        self.assertNotIn("contents", body)

    def test_contents_requires_a_url(self):
        with self.assertRaises(SystemExit) as caught:
            with _quiet_stderr():
                parse("contents")
        self.assertEqual(caught.exception.code, 2)


class DeepMergeTests(unittest.TestCase):
    def test_deep_merge(self):
        self.assertEqual(
            exa.deep_merge(
                {"a": {"b": 1, "c": 2}, "d": [1]},
                {"a": {"b": 9}, "d": [2], "e": 3},
            ),
            {"a": {"b": 9, "c": 2}, "d": [2], "e": 3},
        )

    def test_deep_merge_replaces_bool_with_object(self):
        self.assertEqual(
            exa.deep_merge({"contents": {"highlights": True}}, {"contents": {"highlights": {"query": "x"}}}),
            {"contents": {"highlights": {"query": "x"}}},
        )


class FormatTests(unittest.TestCase):
    def test_format_highlights(self):
        out = exa.format_results(
            {
                "results": [
                    {
                        "title": "T",
                        "url": "https://a.com",
                        "publishedDate": "2026-11-30T10:00:00.000Z",
                        "author": "Ann",
                        "highlights": ["one\n two", "three"],
                    }
                ]
            }
        )
        self.assertEqual(
            out,
            "1. T\n   https://a.com\n   2026-11-30 · Ann\n   > one two\n   > three\n",
        )

    def test_format_null_fields(self):
        out = exa.format_results(
            {"results": [{"title": None, "url": "https://a.com", "publishedDate": None, "author": None}]}
        )
        self.assertEqual(out, "1. (no title)\n   https://a.com\n")

    def test_format_date_without_author(self):
        out = exa.format_results(
            {"results": [{"title": "T", "url": "https://a.com", "publishedDate": "2026-11-30"}]}
        )
        self.assertEqual(out, "1. T\n   https://a.com\n   2026-11-30\n")

    def test_format_text_body(self):
        out = exa.format_results(
            {
                "results": [
                    {"title": "A", "url": "https://a.com", "text": "  body a\nline 2\n"},
                    {"title": "B", "url": "https://b.com", "text": "body b"},
                ]
            }
        )
        self.assertEqual(
            out,
            "1. A\n   https://a.com\n\nbody a\nline 2\n\n2. B\n   https://b.com\n\nbody b\n",
        )

    def test_format_summary(self):
        out = exa.format_results(
            {"results": [{"title": "T", "url": "https://a.com", "summary": "Short\n  summary."}]}
        )
        self.assertEqual(out, "1. T\n   https://a.com\n   Summary: Short summary.\n")

    def test_format_subpages_and_links(self):
        out = exa.format_results(
            {
                "results": [
                    {
                        "title": "T",
                        "url": "https://a.com",
                        "extras": {"links": ["https://x.com", "https://y.com"]},
                        "subpages": [
                            {"title": "Sub", "url": "https://a.com/sub", "highlights": ["h"]}
                        ],
                    }
                ]
            }
        )
        self.assertEqual(
            out,
            "1. T\n   https://a.com\n   Links:\n   - https://x.com\n   - https://y.com\n"
            "   1.1. Sub\n      https://a.com/sub\n      > h\n",
        )

    def test_format_output_content_string(self):
        out = exa.format_results(
            {"output": {"content": "Hello"}, "results": [{"title": "T", "url": "https://a.com"}]}
        )
        self.assertEqual(out, "Answer:\nHello\n\n1. T\n   https://a.com\n")

    def test_format_output_content_object(self):
        out = exa.format_results({"output": {"content": {"a": 1}}, "results": []})
        self.assertEqual(out, 'Answer:\n{\n  "a": 1\n}\n')

    def test_format_no_results_is_empty(self):
        self.assertEqual(exa.format_results({"results": []}), "")


KEY = "secret-key-123"
SEARCH_RESPONSE = {
    "results": [{"title": "T", "url": "https://a.com", "highlights": ["h"]}],
    "costDollars": {"total": 0.005},
}


def run(*argv, env=None, response=None, error=None, stdout=None):
    """Run exa.main with the transport and environment replaced."""
    env = {"EXA_API_KEY": KEY} if env is None else env
    api = mock.Mock(return_value=SEARCH_RESPONSE if response is None else response)
    if error is not None:
        api.side_effect = error
    out = io.StringIO() if stdout is None else stdout
    err = io.StringIO()
    with mock.patch.object(exa, "call_api", api), \
            mock.patch.dict(os.environ, env, clear=True), \
            mock.patch.object(sys, "stdout", out), \
            mock.patch.object(sys, "stderr", err):
        code = exa.main(list(argv))
    return code, out, err.getvalue(), api


class MainTests(unittest.TestCase):
    def test_blank_arguments_fail_before_api_call(self):
        for blank in ("", "  "):
            cases = [("URL", ["contents", "https://example.org", blank])]
            for option in ("--include-domain", "--exclude-domain", "--after", "--before", "--location", "--extra"):
                cases.append((option, ["search", "q", option, blank]))
            for option in ("--query", "--subpage-target", "--extra"):
                cases.append((option, ["contents", "https://example.org", option, blank]))
            for name, argv in cases:
                with self.subTest(argv=argv):
                    code, _, err, api = run(*argv)
                    api.assert_not_called()
                    self.assertEqual(code, 2)
                    self.assertIn("exa: " + name, err)

    def test_main_search_calls_search_endpoint(self):
        code, out, err, api = run("search", "llm news")
        self.assertEqual(code, 0)
        api.assert_called_once_with(
            "/search",
            {"query": "llm news", "type": "auto", "numResults": 5, "contents": {"highlights": True}},
            KEY,
            60.0,
        )
        self.assertEqual(out.getvalue(), "1. T\n   https://a.com\n   > h\n")

    def test_main_contents_calls_contents_endpoint(self):
        response = {
            "results": [{"title": "A", "url": "https://a.com", "text": "body"}],
            "statuses": [{"id": "https://a.com", "status": "success"}],
        }
        code, out, err, api = run("contents", "https://a.com", "--timeout", "5", response=response)
        self.assertEqual(code, 0)
        api.assert_called_once_with(
            "/contents", {"urls": ["https://a.com"], "text": {"maxCharacters": 10000}}, KEY, 5.0
        )
        self.assertEqual(out.getvalue(), "1. A\n   https://a.com\n\nbody\n")

    def test_main_missing_key_exits_2(self):
        for env in ({}, {"EXA_API_KEY": "  "}):
            with self.subTest(env=env):
                code, out, err, api = run("search", "q", env=env)
                self.assertEqual(code, 2)
                self.assertIn("EXA_API_KEY", err)
                api.assert_not_called()

    def test_main_json_prints_raw_response(self):
        code, out, err, api = run("search", "q", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), SEARCH_RESPONSE)

    def test_main_extra_is_merged(self):
        code, out, err, api = run(
            "search", "q", "--extra", '{"contents": {"subpages": 2}, "moderation": true}'
        )
        self.assertEqual(code, 0)
        body = api.call_args[0][1]
        self.assertEqual(body["contents"], {"highlights": True, "subpages": 2})
        self.assertIs(body["moderation"], True)

    def test_main_extra_invalid_json_exits_2(self):
        for extra in ("{oops", "[1]", '"text"'):
            with self.subTest(extra=extra):
                code, out, err, api = run("search", "q", "--extra", extra)
                self.assertEqual(code, 2)
                self.assertIn("--extra", err)
                api.assert_not_called()

    def test_main_usage_error_exits_2(self):
        code, out, err, api = run("search", "  ")
        self.assertEqual(code, 2)
        self.assertEqual(err, "exa: the query must not be empty\n")
        api.assert_not_called()

    def test_main_footer_on_stderr(self):
        code, out, err, api = run("search", "q")
        self.assertEqual(err, "exa: 1 result · $0.0050\n")
        self.assertNotIn("$", out.getvalue())

    def test_main_footer_without_cost(self):
        response = {"results": [{"title": "A", "url": "https://a.com"}, {"title": "B", "url": "https://b.com"}]}
        code, out, err, api = run("search", "q", response=response)
        self.assertEqual(err, "exa: 2 results\n")

    def test_main_no_results(self):
        code, out, err, api = run("search", "q", response={"results": []})
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("No results", err)

    def test_main_api_error_exits_1(self):
        code, out, err, api = run("search", "q", error=exa.ApiError("Invalid API key", status=401))
        self.assertEqual(code, 1)
        self.assertEqual(err, "exa: HTTP 401: Invalid API key\n")
        self.assertEqual(out.getvalue(), "")

    def test_main_network_error_exits_1(self):
        code, out, err, api = run("search", "q", error=exa.ApiError("network error: timed out"))
        self.assertEqual(code, 1)
        self.assertEqual(err, "exa: network error: timed out\n")

    def test_main_error_never_contains_key(self):
        code, out, err, api = run(
            "search", "q", error=exa.ApiError("rejected key %s" % KEY, status=401)
        )
        self.assertEqual(code, 1)
        self.assertNotIn(KEY, err)
        self.assertIn("rejected key", err)

    def test_main_contents_partial_failure(self):
        response = {
            "results": [{"title": "A", "url": "https://a.com", "text": "body"}],
            "statuses": [
                {"id": "https://a.com", "status": "success"},
                {
                    "id": "https://bad.example",
                    "status": "error",
                    "error": {"tag": "CRAWL_NOT_FOUND", "httpStatusCode": 404},
                },
            ],
        }
        code, out, err, api = run("contents", "https://a.com", "https://bad.example", response=response)
        self.assertEqual(code, 0)
        self.assertIn("exa: https://bad.example: CRAWL_NOT_FOUND (404)\n", err)
        self.assertIn("1. A", out.getvalue())

    def test_main_contents_all_failed_exits_1(self):
        response = {
            "results": [],
            "statuses": [
                {"id": "https://bad.example", "status": "error", "error": {"tag": "CRAWL_TIMEOUT", "httpStatusCode": None}}
            ],
        }
        code, out, err, api = run("contents", "https://bad.example", response=response)
        self.assertEqual(code, 1)
        self.assertIn("exa: https://bad.example: CRAWL_TIMEOUT\n", err)
        self.assertEqual(out.getvalue(), "")

    def test_main_broken_pipe_is_quiet(self):
        class ClosedPipe(io.StringIO):
            def write(self, text):
                raise BrokenPipeError()

        code, out, err, api = run("search", "q", stdout=ClosedPipe())
        self.assertEqual(code, 0)
        self.assertNotIn("Traceback", err)

    def test_main_writes_utf8_to_non_utf8_stdout(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii")
        response = {"results": [{"title": "Päivän sää", "url": "https://a.com", "author": "Åke"}]}
        code, out, err, api = run("search", "q", response=response, stdout=stream)
        stream.flush()
        self.assertEqual(code, 0)
        self.assertIn("Päivän sää", raw.getvalue().decode("utf-8"))


class FakeHttpResponse:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(status, payload):
    return urllib.error.HTTPError(
        "https://api.exa.ai/search", status, "error", email.message.Message(), io.BytesIO(payload)
    )


class CallApiTests(unittest.TestCase):
    def test_call_api_request_shape(self):
        with mock.patch(
            "urllib.request.urlopen", return_value=FakeHttpResponse(b'{"results": []}')
        ) as urlopen:
            result = exa.call_api("/search", {"query": "sää"}, "k", 12.0)
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://api.exa.ai/search")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("X-api-key"), "k")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(request.get_header("User-agent"), "exa-cli/1.0")
        self.assertEqual(json.loads(request.data.decode("utf-8")), {"query": "sää"})
        self.assertEqual(urlopen.call_args[1]["timeout"], 12.0)
        self.assertEqual(result, {"results": []})

    def test_call_api_http_error_json_body(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(400, b'{"error": "bad"}')):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(caught.exception.message, "bad")

    def test_call_api_http_error_message_field(self):
        with mock.patch("urllib.request.urlopen", side_effect=http_error(429, b'{"message": "slow down"}')):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(caught.exception.message, "slow down")

    def test_call_api_http_error_html_body(self):
        page = b"<html><body>" + b"x" * 1000 + b"</body></html>"
        with mock.patch("urllib.request.urlopen", side_effect=http_error(502, page)):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertEqual(caught.exception.status, 502)
        self.assertTrue(caught.exception.message.startswith("<html><body>xxx"))
        self.assertLessEqual(len(caught.exception.message), 200)

    def test_call_api_network_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out")):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertIsNone(caught.exception.status)
        self.assertIn("timed out", caught.exception.message)

    def test_call_api_socket_timeout(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("The read operation timed out")):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertIsNone(caught.exception.status)
        self.assertIn("timed out", caught.exception.message)

    def test_call_api_non_json_success(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeHttpResponse(b"not json")):
            with self.assertRaises(exa.ApiError):
                exa.call_api("/search", {}, "k", 1.0)

    def test_call_api_non_object_success(self):
        with mock.patch("urllib.request.urlopen", return_value=FakeHttpResponse(b"[1, 2]")):
            with self.assertRaises(exa.ApiError):
                exa.call_api("/search", {}, "k", 1.0)


class SslContextTests(unittest.TestCase):
    """python.org builds of Python ship without a CA bundle; see make_ssl_context."""

    def test_context_verifies_certificates(self):
        context = exa.make_ssl_context()
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_loads_system_bundle_when_python_has_none(self):
        context = mock.Mock()
        paths = mock.Mock(cafile=None, capath=None)
        with mock.patch("ssl.create_default_context", return_value=context), \
                mock.patch("ssl.get_default_verify_paths", return_value=paths), \
                mock.patch("os.path.exists", side_effect=lambda path: path == "/etc/ssl/cert.pem"):
            exa.make_ssl_context()
        context.load_verify_locations.assert_called_once_with(cafile="/etc/ssl/cert.pem")

    def test_keeps_python_defaults_when_present(self):
        context = mock.Mock()
        paths = mock.Mock(cafile="/some/cert.pem", capath=None)
        with mock.patch("ssl.create_default_context", return_value=context), \
                mock.patch("ssl.get_default_verify_paths", return_value=paths):
            exa.make_ssl_context()
        context.load_verify_locations.assert_not_called()

    def test_call_api_uses_the_context(self):
        marker = object()
        with mock.patch.object(exa, "make_ssl_context", return_value=marker), \
                mock.patch("urllib.request.urlopen", return_value=FakeHttpResponse(b"{}")) as urlopen:
            exa.call_api("/search", {}, "k", 1.0)
        self.assertIs(urlopen.call_args[1]["context"], marker)


class ReviewFixTests(unittest.TestCase):
    """Regressions found by the final review."""

    def test_key_with_embedded_newline_exits_2_without_printing_it(self):
        code, out, err, api = run("search", "q", env={"EXA_API_KEY": "kq7\nzx9"})
        self.assertEqual(code, 2)
        self.assertIn("EXA_API_KEY", err)
        self.assertNotIn("kq7", err)
        self.assertNotIn("zx9", err)
        api.assert_not_called()

    def test_non_ascii_key_exits_2(self):
        code, out, err, api = run("search", "q", env={"EXA_API_KEY": "abc\u201d"})
        self.assertEqual(code, 2)
        self.assertNotIn("abc", err)
        api.assert_not_called()

    def test_unexpected_exception_prints_only_its_type(self):
        code, out, err, api = run("search", "q", error=RuntimeError("boom %s" % KEY))
        self.assertEqual(code, 1)
        self.assertEqual(err, "exa: unexpected error: RuntimeError\n")

    def test_keyboard_interrupt_exits_130(self):
        code, out, err, api = run("search", "q", error=KeyboardInterrupt())
        self.assertEqual(code, 130)
        self.assertNotIn("Traceback", err)

    def test_timeout_must_be_finite_and_bounded(self):
        for value in ("nan", "inf", "1e20", "0", "-1", "601"):
            with self.subTest(value=value):
                with self.assertRaises(SystemExit) as caught:
                    with _quiet_stderr():
                        parse("search", "q", "--timeout", value)
                self.assertEqual(caught.exception.code, 2)

    def test_call_api_truncated_body_is_api_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=http.client.IncompleteRead(b"")):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertIsNone(caught.exception.status)
        self.assertIn("network error", caught.exception.message)

    def test_call_api_error_body_that_cannot_be_read(self):
        error = http_error(503, b"")
        error.read = mock.Mock(side_effect=TimeoutError("timed out"))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, "k", 1.0)
        self.assertEqual(caught.exception.status, 503)

    def test_call_api_redacts_key_before_truncating(self):
        page = b"x" * 195 + KEY.encode() + b" was rejected"
        with mock.patch("urllib.request.urlopen", side_effect=http_error(401, page)):
            with self.assertRaises(exa.ApiError) as caught:
                exa.call_api("/search", {}, KEY, 1.0)
        self.assertNotIn("secret", caught.exception.message)

    def test_unexpected_response_shapes_fail_cleanly(self):
        shapes = [
            {"results": "oops"},
            {"results": {"a": 1}},
            {"results": 7},
            {"results": [None]},
            {"results": [{"title": "T", "url": "https://a.com", "author": ["a"]}]},
            {"results": [{"title": "T", "url": "https://a.com", "publishedDate": 20260101}]},
            {"results": [{"title": "T", "url": "https://a.com", "highlights": 5}]},
            {"results": [{"title": "T", "url": "https://a.com", "extras": ["x"]}]},
            {"results": [{"title": "T", "url": "https://a.com", "subpages": ["x"]}]},
            {"results": [], "output": "text"},
        ]
        for response in shapes:
            with self.subTest(response=response):
                code, out, err, api = run("search", "q", response=response)
                self.assertEqual(code, 1)
                self.assertEqual(err, "exa: unexpected response shape; retry with --json\n")
                self.assertEqual(out.getvalue(), "")

    def test_odd_statuses_and_cost_do_not_crash(self):
        response = {
            "results": [{"title": "A", "url": "https://a.com", "text": "body"}],
            "statuses": ["weird", {"id": "https://b.com", "status": "error", "error": "CRAWL_TIMEOUT"}],
            "costDollars": 0.5,
        }
        code, out, err, api = run("contents", "https://a.com", "https://b.com", response=response)
        self.assertEqual(code, 0)
        self.assertEqual(err, "exa: https://b.com: CRAWL_TIMEOUT\nexa: 1 result\n")

    def test_json_mode_survives_odd_statuses(self):
        response = {"results": [{"title": "A", "url": "https://a.com"}], "statuses": "weird", "costDollars": 1}
        code, out, err, api = run("contents", "https://a.com", "--json", response=response)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue()), response)

    def test_contents_without_results_or_statuses_exits_1(self):
        code, out, err, api = run("contents", "https://a.com", response={"results": []})
        self.assertEqual(code, 1)
        self.assertEqual(err, "exa: No results\n")

    def test_contents_json_all_failed_exits_1(self):
        response = {
            "results": [],
            "statuses": [{"id": "https://bad.example", "status": "error", "error": {"tag": "CRAWL_NOT_FOUND", "httpStatusCode": 404}}],
        }
        code, out, err, api = run("contents", "https://bad.example", "--json", response=response)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out.getvalue()), response)
        self.assertEqual(err, "exa: https://bad.example: CRAWL_NOT_FOUND (404)\n")

    def test_reader_closing_a_real_pipe_early_is_quiet(self):
        program = textwrap.dedent(
            """
            import importlib.machinery, importlib.util, sys
            sys.dont_write_bytecode = True
            loader = importlib.machinery.SourceFileLoader("exa", sys.argv[1])
            module = importlib.util.module_from_spec(importlib.util.spec_from_loader("exa", loader))
            loader.exec_module(module)
            results = [{"title": "T%d" % i, "url": "https://a.com/%d" % i} for i in range(5000)]
            module.call_api = lambda *args: {"results": results}
            sys.exit(module.main(["search", "q"]))
            """
        )
        process = subprocess.Popen(
            [sys.executable, "-c", program, str(SCRIPT)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ, EXA_API_KEY="k"),
        )
        process.stdout.read(10)
        process.stdout.close()
        err = process.stderr.read().decode("utf-8", "replace")
        process.stderr.close()
        self.assertEqual(process.wait(timeout=30), 0)
        self.assertEqual(err, "")


class _quiet_stderr:
    """Swallow argparse's usage message so test output stays clean."""

    def __enter__(self):
        import io

        self._saved = sys.stderr
        sys.stderr = io.StringIO()
        return self

    def __exit__(self, *exc):
        sys.stderr = self._saved
        return False


if __name__ == "__main__":
    unittest.main()

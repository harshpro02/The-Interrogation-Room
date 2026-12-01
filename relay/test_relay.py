"""Run with: python -m unittest relay/test_relay.py"""
import io
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from relay import Limits, make_handler, validate

ORIGIN = 'https://harshpro02.github.io'
GOOD = {'model': 'gemma-4-26b-a4b-it', 'contents': [{'role': 'user', 'parts': [{'text': 'Where did the budget go?'}]}],
        'generationConfig': {'temperature': 0.8, 'maxOutputTokens': 400, 'thinkingConfig': {'thinkingLevel': 'minimal'}}}


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


class LimitsTest(unittest.TestCase):
    def test_per_visitor_window_slides(self):
        clock = Clock()
        limits = Limits(per_visitor=2, window_seconds=60, per_day=100, clock=clock)
        self.assertIsNone(limits.take('a'))
        self.assertIsNone(limits.take('a'))
        self.assertIn('Try again in', limits.take('a'))
        self.assertIsNone(limits.take('b'), 'one visitor must not block another')
        clock.now += 61
        self.assertIsNone(limits.take('a'))

    def test_daily_cap_is_global_and_resets(self):
        clock = Clock()
        limits = Limits(per_visitor=10, window_seconds=60, per_day=2, clock=clock)
        limits.take('a')
        limits.take('b')
        self.assertIn('daily limit', limits.take('c'))
        clock.now += 86400
        self.assertIsNone(limits.take('c'))


class ValidateTest(unittest.TestCase):
    def test_accepts_the_page_request_and_caps_output(self):
        model, body = validate({**GOOD, 'generationConfig': {'temperature': 5, 'maxOutputTokens': 100000}})
        self.assertEqual(model, 'gemma-4-26b-a4b-it')
        self.assertEqual(body['generationConfig'], {'temperature': 1.0, 'maxOutputTokens': 400})

    def test_rejects_other_models_and_non_text_parts(self):
        with self.assertRaises(ValueError):
            validate({**GOOD, 'model': 'gemini-2.5-pro'})
        with self.assertRaises(ValueError):
            validate({**GOOD, 'contents': [{'role': 'user', 'parts': [{'inlineData': {'data': 'x'}}]}]})
        with self.assertRaises(ValueError):
            validate({**GOOD, 'contents': [{'role': 'system', 'parts': [{'text': 'x'}]}]})

    def test_rejects_oversized_conversations(self):
        with self.assertRaises(ValueError):
            validate({**GOOD, 'contents': [{'role': 'user', 'parts': [{'text': 'x' * 30_000}]}]})


class FakeUpstream:
    def __init__(self, status=200, body=None, error=None):
        self.status, self.body, self.error, self.requests = status, body or {}, error, []

    def __call__(self, request, timeout):
        self.requests.append(request)
        if self.error:
            raise self.error
        response = io.BytesIO(json.dumps(self.body).encode())
        response.status = self.status
        return _Wrap(response)


class _Wrap:
    def __init__(self, response):
        self.response = response

    def __enter__(self):
        return self.response

    def __exit__(self, *args):
        return False


class RelayTest(unittest.TestCase):
    def start(self, upstream, per_visitor=30):
        limits = Limits(per_visitor=per_visitor, window_seconds=600, per_day=1000)
        server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler('server-key', {ORIGIN}, limits, opener=upstream))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_address[1]}'

    def post(self, base, body, origin=ORIGIN):
        request = urllib.request.Request(base + '/generate', data=json.dumps(body).encode(), method='POST',
                                         headers={'Content-Type': 'application/json', 'Origin': origin})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read()), response.headers
        except urllib.error.HTTPError as failure:
            return failure.code, json.loads(failure.read()), failure.headers

    def test_forwards_with_server_key_and_returns_first_candidate(self):
        upstream = FakeUpstream(body={'candidates': [{'content': {'parts': [{'text': 'I do not recall.'}]}}, {'x': 1}], 'usageMetadata': {}})
        status, body, headers = self.post(self.start(upstream), GOOD)
        self.assertEqual(status, 200)
        self.assertEqual(body, {'candidates': [{'content': {'parts': [{'text': 'I do not recall.'}]}}]})
        self.assertEqual(headers['Access-Control-Allow-Origin'], ORIGIN)
        sent = upstream.requests[0]
        self.assertEqual(sent.get_header('X-goog-api-key'), 'server-key')
        self.assertIn('gemma-4-26b-a4b-it:generateContent', sent.full_url)

    def test_refuses_other_origins_without_calling_upstream(self):
        upstream = FakeUpstream()
        status, _, _ = self.post(self.start(upstream), GOOD, origin='https://evil.example')
        self.assertEqual(status, 403)
        self.assertEqual(upstream.requests, [])

    def test_rate_limit_returns_429(self):
        base = self.start(FakeUpstream(body={'candidates': []}), per_visitor=1)
        self.assertEqual(self.post(base, GOOD)[0], 200)
        status, body, _ = self.post(base, GOOD)
        self.assertEqual(status, 429)
        self.assertIn('own Gemini key', body['error']['message'])

    def test_upstream_400_passes_status_but_not_body(self):
        failure = urllib.error.HTTPError('u', 400, 'bad', {}, io.BytesIO(b'{"error":{"message":"secret detail"}}'))
        status, body, _ = self.post(self.start(FakeUpstream(error=failure)), GOOD)
        self.assertEqual(status, 400)
        self.assertNotIn('secret', json.dumps(body))


if __name__ == '__main__':
    unittest.main()

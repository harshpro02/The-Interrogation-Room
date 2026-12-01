"""Keyless play for The Interrogation Room.

The game page calls this relay when the visitor has not pasted their own Gemini
key. The relay holds one server-side key and forwards only the request shape the
game makes, so it cannot be used as a general-purpose model proxy:

* only the two Gemma models the page offers
* text-only conversations with a bounded number of turns and characters
* output capped at the same 400 tokens the page asks for
* a per-visitor rolling limit and a global daily cap, so a stranger cannot
  exhaust the key's quota for everyone else

Prompts and answers are never logged. Standard library only, so the image stays
small enough to sit beside the other portfolio apps on one host.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
MODELS = {'gemma-4-26b-a4b-it', 'gemma-4-31b-it'}
MAX_BODY_BYTES = 64 * 1024
MAX_TURNS = 40
MAX_TEXT_CHARS = 24_000
MAX_OUTPUT_TOKENS = 400


class Limits:
    """Per-visitor sliding window plus one global counter that resets at UTC midnight."""

    def __init__(self, per_visitor, window_seconds, per_day, clock=time.time):
        self.per_visitor = per_visitor
        self.window = window_seconds
        self.per_day = per_day
        self.clock = clock
        self.visitors = {}
        self.day = None
        self.used_today = 0
        self.lock = threading.Lock()

    def take(self, visitor):
        """Return None if the request may proceed, otherwise a reason for the player."""
        now = self.clock()
        with self.lock:
            today = int(now // 86400)
            if today != self.day:
                self.day, self.used_today = today, 0
                self.visitors.clear()
            if self.used_today >= self.per_day:
                return 'The free demo has hit its daily limit. Paste your own Gemini key at the top to keep playing.'
            recent = self.visitors.setdefault(visitor, deque())
            while recent and recent[0] <= now - self.window:
                recent.popleft()
            if len(recent) >= self.per_visitor:
                wait = int(recent[0] + self.window - now) + 1
                return f'You are asking faster than the free demo allows. Try again in {wait} seconds, or paste your own Gemini key.'
            recent.append(now)
            self.used_today += 1
            return None


def validate(payload):
    """Return (model, upstream_body) or raise ValueError with a message safe to show."""
    if not isinstance(payload, dict):
        raise ValueError('Expected a JSON object.')
    model = payload.get('model')
    if model not in MODELS:
        raise ValueError('That model is not available on the free demo.')
    contents = payload.get('contents')
    if not isinstance(contents, list) or not 1 <= len(contents) <= MAX_TURNS:
        raise ValueError('The conversation is empty or too long. Reload the page to start over.')
    total = 0
    clean = []
    for turn in contents:
        if not isinstance(turn, dict) or turn.get('role') not in ('user', 'model'):
            raise ValueError('Unexpected conversation format.')
        parts = turn.get('parts')
        if not isinstance(parts, list) or not parts:
            raise ValueError('Unexpected conversation format.')
        texts = []
        for part in parts:
            text = part.get('text') if isinstance(part, dict) else None
            if not isinstance(text, str):
                raise ValueError('Only text messages are supported.')
            total += len(text)
            texts.append({'text': text})
        clean.append({'role': turn['role'], 'parts': texts})
    if total > MAX_TEXT_CHARS:
        raise ValueError('The conversation is too long for the free demo. Reload the page to start over.')
    config = payload.get('generationConfig') or {}
    temperature = config.get('temperature', 0.8)
    if not isinstance(temperature, (int, float)):
        temperature = 0.8
    generation = {'temperature': min(max(float(temperature), 0.0), 1.0), 'maxOutputTokens': MAX_OUTPUT_TOKENS}
    if config.get('thinkingConfig') == {'thinkingLevel': 'minimal'}:
        generation['thinkingConfig'] = {'thinkingLevel': 'minimal'}
    return model, {'contents': clean, 'generationConfig': generation}


def make_handler(key, origins, limits, opener=urllib.request.urlopen):
    class Relay(BaseHTTPRequestHandler):
        server_version = 'relay'
        sys_version = ''

        def log_message(self, *args):
            pass  # keep player text and IPs out of the logs

        def cors(self):
            origin = self.headers.get('Origin', '')
            if origin in origins:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Vary', 'Origin')

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.cors()
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def error(self, status, message):
            self.reply(status, {'error': {'message': message}})

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.send_header('Access-Control-Allow-Methods', 'POST')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Max-Age', '86400')
            self.end_headers()

        def do_GET(self):
            if self.path == '/health':
                self.reply(200, {'ok': True})
            else:
                self.error(404, 'Not found.')

        def do_POST(self):
            if self.path != '/generate':
                return self.error(404, 'Not found.')
            if self.headers.get('Origin', '') not in origins:
                return self.error(403, 'This relay only serves The Interrogation Room page.')
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY_BYTES:
                return self.error(413, 'The conversation is too long for the free demo. Reload the page to start over.')
            try:
                payload = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return self.error(400, 'Expected a JSON object.')
            try:
                model, body = validate(payload)
            except ValueError as problem:
                return self.error(400, str(problem))
            # Caddy sets X-Forwarded-For to the connecting address; the rightmost entry is the one it vouches for.
            visitor = self.headers.get('X-Forwarded-For', self.client_address[0]).split(',')[-1].strip()
            refused = limits.take(visitor)
            if refused:
                return self.error(429, refused)
            request = urllib.request.Request(
                UPSTREAM.format(model=model), data=json.dumps(body).encode(), method='POST',
                headers={'Content-Type': 'application/json', 'x-goog-api-key': key})
            try:
                with opener(request, timeout=60) as upstream:
                    data = json.loads(upstream.read())
                    status = upstream.status
            except urllib.error.HTTPError as failure:
                # Pass Google's status through (the page retries a 400 without thinkingConfig) but not its body,
                # which can echo request details.
                messages = {400: 'The model rejected the request.', 429: 'The free demo is busy right now. Try again in a minute, or paste your own Gemini key.'}
                return self.error(failure.code, messages.get(failure.code, 'The model service returned an error. Try again shortly.'))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
                return self.error(502, 'Could not reach the model service. Try again shortly.')
            candidates = data.get('candidates') or []
            self.reply(status, {'candidates': candidates[:1]})

    return Relay


def main():
    key = os.environ.get('GEMINI_API_KEY', '').strip()
    if not key:
        raise SystemExit('Set GEMINI_API_KEY.')
    origins = {o.strip() for o in os.environ.get('ALLOWED_ORIGINS', 'https://harshpro02.github.io').split(',') if o.strip()}
    limits = Limits(
        per_visitor=int(os.environ.get('RELAY_PER_VISITOR', '30')),
        window_seconds=int(os.environ.get('RELAY_WINDOW_SECONDS', '600')),
        per_day=int(os.environ.get('RELAY_PER_DAY', '1500')))
    server = ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', '8080'))), make_handler(key, origins, limits))
    server.daemon_threads = True
    server.serve_forever()


if __name__ == '__main__':
    main()

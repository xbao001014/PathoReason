"""Compress read responses and cache only immutable, content-hashed web assets."""
import re
from starlette.datastructures import MutableHeaders
from starlette.middleware.gzip import GZipMiddleware

HASHED_ASSET = re.compile(r'^/assets/[A-Za-z0-9_.-]+-[A-Za-z0-9_-]+\.(?:js|css|woff2?)$')


class ReadTransportMiddleware:
    def __init__(self, app):
        self.app = app
        self.compressed = GZipMiddleware(app, minimum_size=1024, compresslevel=5)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope.get('path', '')

        async def headers(message):
            if message['type'] == 'http.response.start' and message['status'] in (200, 304):
                values = MutableHeaders(scope=message)
                if HASHED_ASSET.fullmatch(path):
                    values['Cache-Control'] = 'public, max-age=31536000, immutable'
                elif path == '/':
                    values['Cache-Control'] = 'no-cache'
                elif path.startswith('/api/') and 'Cache-Control' not in values:
                    values['Cache-Control'] = 'private, no-store'
            await send(message)

        # Event streams must flush immediately; registered artifact downloads keep their byte semantics.
        compress = scope['method'] == 'GET' and not path.endswith(('/events', '/content'))
        return await (self.compressed if compress else self.app)(scope, receive, headers)

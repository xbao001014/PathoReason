import asyncio
import json
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.testclient import TestClient
from pathoreason.read_transport import ReadTransportMiddleware
from pathoreason.contracts import RuntimeEvent, RuntimePayload
from pathoreason.persistence import encoded, now
from test_p1_service import fixture


def test_gzip_and_immutable_assets_do_not_cache_live_state_or_buffer_streams():
    app = FastAPI()
    app.add_middleware(ReadTransportMiddleware)
    value = {'text': 'readable evidence ' * 1000}

    @app.get('/api/state')
    def state():
        return JSONResponse(value, headers={'Cache-Control': 'private, no-store'})

    @app.get('/api/plain')
    def plain():
        return value

    @app.get('/assets/index-hash123.js')
    def script():
        return Response('const text="evidence";\n' * 1000, media_type='text/javascript')

    @app.get('/')
    def index():
        return Response('<html>current release</html>', media_type='text/html')

    @app.get('/api/events')
    def events():
        async def stream():
            yield 'data: ' + 'x' * 2048 + '\n\n'
            yield 'data: done\n\n'
        return StreamingResponse(stream(), media_type='text/event-stream')

    @app.get('/artifacts/content')
    def artifact():
        return Response(b'x' * 2048, headers={'Cache-Control': 'private, no-store'})

    with TestClient(app) as client:
        state = client.get('/api/state', headers={'Accept-Encoding': 'gzip'})
        assert state.json() == value
        assert state.headers['Content-Encoding'] == 'gzip'
        assert state.headers['Cache-Control'] == 'private, no-store'
        assert 'Accept-Encoding' in state.headers['Vary']
        assert client.get('/api/plain').headers['Cache-Control'] == 'private, no-store'
        asset = client.get('/assets/index-hash123.js', headers={'Accept-Encoding': 'gzip'})
        assert asset.headers['Content-Encoding'] == 'gzip'
        assert 'immutable' in asset.headers['Cache-Control']
        assert client.get('/').headers['Cache-Control'] == 'no-cache'
        stream = client.get('/api/events', headers={'Accept-Encoding': 'gzip'})
        assert 'Content-Encoding' not in stream.headers
        assert stream.text.endswith('data: done\n\n')
        artifact = client.get('/artifacts/content', headers={'Accept-Encoding': 'gzip'})
        assert artifact.content == b'x' * 2048
        assert 'Content-Encoding' not in artifact.headers
        assert artifact.headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('live,after,last_id,expected', [
    (False, 0, '0', 1), (True, 0, '0', 4),
    (True, 0, '1', 2), (True, 2, '0', 3),
])
def test_live_subscription_skips_old_events_but_reconnect_replays_missed_events(fixture, monkeypatch, live, after, last_id, expected):
    import pathoreason.api as api
    service, conv, *_ = fixture
    monkeypatch.setattr(api, 'service', lambda: service)

    def append_event(db, seq):
        event = RuntimeEvent(id=f'evt_synthetic_{seq}', project_id=conv['project_id'],
            conversation_id=conv['id'], turn_id='turn_synthetic', runtime_binding_id='binding_synthetic',
            seq=seq, occurred_at=now(), source_event_key=f'synthetic:{seq}',
            payload=RuntimePayload(kind='turn_status', turn_status='completed'))
        db.execute('INSERT INTO events(conversation_id,seq,document) VALUES(?,?,?)',
            (conv['id'], seq, encoded(event.model_dump(mode='json'))))

    with service.store.connect(True) as db:
        for seq in range(1, 4):
            append_event(db, seq)

    class Request:
        headers = {'last-event-id': last_id}
        async def is_disconnected(self):
            return False

    async def check():
        response = await api.events(conv['id'], Request(), after=after, live=live)
        # An event after subscription is captured is still delivered immediately.
        with service.store.connect(True) as db:
            append_event(db, 4)
        chunk = await anext(response.body_iterator)
        payload = json.loads(chunk.split('data: ', 1)[1])
        assert payload['seq'] == expected
        await response.body_iterator.aclose()
        assert service.store.event_cursor(conv['id']) == 4
        assert len(service.store.events(conv['id'], 0)) == 4
    asyncio.run(check())

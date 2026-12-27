"""認識結果をWebSocketで配信する、読み取り専用のローカルサーバー。127.0.0.1 だけで待ち受ける。"""
import asyncio
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from websockets.asyncio.server import broadcast, serve
from websockets.exceptions import ConnectionClosed

from .events import TOPICS, dumps

HOST, PORT, PATH = '127.0.0.1', 8790, '/api/v0'
REQUEST_INTERVAL = 0.5  # スナップショットの再要求を受け付ける間隔 (秒)
FILES = {'/': ('viewer.html', 'text/html; charset=utf-8'),
         '/event.schema.json': ('event.schema.json', 'application/schema+json; charset=utf-8')}


class ApiServer:
    def __init__(self, publisher, port=PORT, origins=()):
        self.publisher, self.port, self.origins = publisher, port, set(origins)
        self.clients = {}  # 接続 -> 購読するトピック

    def publish(self, topic, data):
        """変化があれば、購読している全員へ送る。"""
        message = self.publisher.publish(topic, data)
        if message:
            broadcast([c for c, topics in self.clients.items() if topic in topics], dumps(message))
        return message

    async def __aenter__(self):
        self._server = await serve(self._handle, HOST, self.port, process_request=self._check, max_size=256,
                                   server_header=None).__aenter__()
        self.port = self._server.sockets[0].getsockname()[1]  # port=0 なら空いている番号になる
        return self

    async def __aexit__(self, *args):
        self._server.close()
        await self._server.wait_closed()

    def _check(self, connection, request):
        """接続を受け入れる前の確認。Webサイトから勝手に読まれないよう、接続元を調べる。"""
        own = {f'{name}:{self.port}' for name in (HOST, 'localhost')}
        if request.headers.get_all('Host') not in [[h] for h in own]:
            return connection.respond(403, 'Host が許可されていません\n')
        origins = request.headers.get_all('Origin')  # ブラウザー以外は送ってこない
        if origins and (len(origins) > 1 or origins[0] not in {f'http://{h}' for h in own} | self.origins):
            return connection.respond(403, 'Origin が許可されていません\n')
        url = urlsplit(request.path)
        if url.path in FILES:
            name, kind = FILES[url.path]
            response = connection.respond(200, (Path(__file__).parent / name).read_text(encoding='utf-8'))
            del response.headers['Content-Type']
            response.headers['Content-Type'] = kind
            return response
        if url.path != PATH:
            return connection.respond(404, f'{PATH} に接続してください\n')
        if _topics(url.query) is None:
            return connection.respond(400, f'topics は {",".join(TOPICS)} から選んでください\n')
        return None

    async def _handle(self, ws):
        topics = _topics(urlsplit(ws.request.path).query)

        def send_snapshot():
            for message in self.publisher.snapshot(topics):
                broadcast([ws], dumps(message))
        # 途中で待たずに送って登録するので、変化の通知と順番が入れ替わらない
        send_snapshot()
        self.clients[ws] = topics
        loop = asyncio.get_running_loop()
        allowed = loop.time() + REQUEST_INTERVAL
        try:
            async for text in ws:
                if not _is_snapshot_request(text):
                    await ws.close(1008, 'request_snapshot only')
                elif loop.time() >= allowed:
                    allowed = loop.time() + REQUEST_INTERVAL
                    send_snapshot()
        except ConnectionClosed:
            pass
        finally:
            del self.clients[ws]


def _topics(query):
    """購読するトピック。指定がなければ全部、正しくなければ None。"""
    if not query:
        return set(TOPICS)
    try:
        params = parse_qs(query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return None
    if set(params) != {'topics'} or len(params['topics']) != 1:
        return None
    names = params['topics'][0].split(',')
    return set(names) if set(names) <= set(TOPICS) and len(names) == len(set(names)) else None


def _is_snapshot_request(text):
    try:
        return isinstance(text, str) and json.loads(text) == {'type': 'request_snapshot'}
    except ValueError:
        return False

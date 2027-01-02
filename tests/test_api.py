import asyncio
import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_api.events import CLEAR_TYPES, INACTIVE, Publisher, field, result_data, screen_events, song_id  # noqa: E402
from inf_api.mock import SAMPLE, load_recording, play  # noqa: E402
from inf_api.server import ApiServer  # noqa: E402
from inf_lens.reader import Screen  # noqa: E402
from inf_lens.reading import CONFIRMED, PENDING, Reading  # noqa: E402
from inf_lens.screen import Location  # noqa: E402

SCHEMA = json.loads((Path(__file__).parent.parent / 'inf_api' / 'event.schema.json').read_text(encoding='utf-8'))
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)
SCREEN = {'capture_ready': True, 'kind': None, 'play_side': None}


class Format(unittest.TestCase):
    def test_sample_follows_schema(self):
        publisher, statuses = Publisher('mock', 'mock'), set()
        for message in publisher.snapshot():
            VALIDATOR.validate(message)
        for _, topic, data in load_recording(SAMPLE):
            message = publisher.publish(topic, data)
            VALIDATOR.validate(message)
            statuses |= {s for s in ('confirmed', 'pending', 'unknown', 'no_value', 'not_displayed')
                         if f'"{s}"' in json.dumps(message)}
        self.assertEqual(len(statuses), 5)  # 付属の記録で、すべての状態を試せる

    def test_schema_rejects_wrong_messages(self):
        publisher = Publisher('mock', 'mock')
        rows = [d for _, t, d in load_recording(SAMPLE) if t == 'result' and d['active']]
        for change in ({'value': '1', 'status': 'pending'}, {'value': 0, 'status': 'unknown'},
                       {'value': 1, 'status': 'confirmed', 'checks': []}):
            data = {**rows[0], 'score': {**rows[0]['score'], **change}}
            self.assertFalse(VALIDATOR.is_valid(publisher.publish('result', data)), change)
        self.assertFalse(VALIDATOR.is_valid(publisher.publish('select', {'active': True})))

    def test_unread_values_are_not_zero(self):
        self.assertEqual(field(Reading())['value'], None)
        self.assertEqual(field(Reading(0, PENDING))['value'], 0)
        absent = field(Reading(None, PENDING, note='absent'))
        self.assertEqual((absent['value'], absent['reason']), (None, 'no_value'))

    def test_screen_conversion(self):
        values = {'title': Reading('曲', CONFIRMED, ['chart_db']), 'clear': Reading('EXH-CLEAR', CONFIRMED, ['color'])}
        events = dict(screen_events(Screen(Location(True), 'result', '2P', values)))
        self.assertEqual(events['select'], INACTIVE)
        self.assertEqual(events['result']['clear_type']['value'], 'EX_HARD_CLEAR')
        self.assertEqual(events['result']['score']['status'], 'unknown')
        for topic, data in events.items():
            VALIDATOR.validate(Publisher('live', 'x').publish(topic, data) or Publisher('live', 'x').latest[topic])
        folder = dict(screen_events(Screen(Location(True), 'select', '1P', {'item': Reading('folder', PENDING)})))
        self.assertEqual((folder['select']['item'], folder['select']['chart']), ('folder', None))
        self.assertFalse(dict(screen_events(None))['screen']['capture_ready'])

    def test_battle_is_a_style(self):
        data = result_data('2P', {'play_mode': Reading('DP BATTLE', PENDING)})
        self.assertEqual(data['chart']['style']['value'], 'DP BATTLE')
        VALIDATOR.validate(Publisher('live', 'x').publish('result', data))

    def test_play_speed_is_a_ratio(self):
        for reading, expected in ((Reading(0.9, PENDING), (0.9, None)),
                                  (Reading(note='not_displayed'), (None, 'not_displayed')), (Reading(), (None, None))):
            data = result_data('2P', {'play_speed': reading})
            self.assertEqual((data['play_speed']['value'], data['play_speed']['reason']), expected)
            VALIDATOR.validate(Publisher('live', 'x').publish('result', data))

    def test_clear_types_match_schema(self):
        names = SCHEMA['$defs']['clear_type']['properties']['value']['enum']
        self.assertEqual(set(names) - {None}, set(CLEAR_TYPES.values()))

    def test_song_id(self):
        self.assertEqual(song_id('Ａ mix'), song_id('A  mix'))
        self.assertNotEqual(song_id('Take Me Higher'), song_id('take me higher'))  # 別の曲

    def test_only_changes_are_published(self):
        p = Publisher('mock', 'mock')
        self.assertIsNone(p.publish('screen', {**SCREEN, 'capture_ready': False}))
        self.assertEqual(p.publish('screen', SCREEN)['sequence'], 2)
        self.assertIsNone(p.publish('screen', dict(SCREEN)))


class Server(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = ApiServer(Publisher('mock', 'mock'), port=0, origins=['http://tool.test'])
        await self.server.__aenter__()
        self.addAsyncCleanup(self.server.__aexit__)
        self.url = f'ws://127.0.0.1:{self.server.port}/api/v0'

    async def receive(self, ws, n):
        return [json.loads(await asyncio.wait_for(ws.recv(), 2)) for _ in range(n)]

    async def test_snapshot_then_changes(self):
        async with connect(self.url) as ws:
            self.assertEqual([m['type'] for m in await self.receive(ws, 3)], ['screen', 'select', 'result'])
            sent = self.server.publish('screen', SCREEN)
            self.server.publish('screen', SCREEN)  # 変化がないので届かない
            self.assertEqual(await self.receive(ws, 1), [sent])
            async with connect(self.url) as late:  # 途中からでも、今の状態が同じIDで届く
                self.assertEqual((await self.receive(late, 3))[0], sent)

    async def test_topics_and_request(self):
        async with connect(self.url + '?topics=result') as ws:
            first = await self.receive(ws, 1)
            self.server.publish('screen', SCREEN)
            await asyncio.sleep(0.55)
            await ws.send('{"type":"request_snapshot"}')
            self.assertEqual(await self.receive(ws, 1), first)

    async def test_other_commands_are_refused(self):
        async with connect(self.url + '?topics=screen') as ws:
            await self.receive(ws, 1)
            await ws.send('{"type":"delete"}')
            with self.assertRaises(ConnectionClosed) as e:
                await self.receive(ws, 1)
            self.assertEqual(e.exception.rcvd.code, 1008)

    async def refused(self, url, **kw):
        with self.assertRaises(InvalidStatus) as e:
            async with connect(url, **kw):
                pass
        return e.exception.response.status_code

    async def test_origin_host_and_path(self):
        for origin in ('https://example.com', 'null', f'http://127.0.0.1:{self.server.port + 1}'):
            self.assertEqual(await self.refused(self.url, origin=origin), 403, origin)
        for origin in ('http://tool.test', f'http://127.0.0.1:{self.server.port}', None):
            async with connect(self.url, origin=origin) as ws:
                await self.receive(ws, 3)
        # 別の名前で 127.0.0.1 につながせる攻撃 (DNSリバインディング)
        rebind = self.url.replace('127.0.0.1', 'evil.test')
        # proxy=None: HTTPS_PROXYのある環境（クラウドなど）でも、直接つなぐ
        self.assertEqual(await self.refused(rebind, host='127.0.0.1', port=self.server.port, proxy=None), 403)
        self.assertEqual(await self.refused(self.url.replace('v0', 'v9')), 404)
        for query in ('?topics=', '?topics=play', '?topics=screen,screen', '?x=1', '?topics=screen&topics=result'):
            self.assertEqual(await self.refused(self.url + query), 400, query)

    async def test_mock_replays_everything_in_order(self):
        rows = load_recording(SAMPLE)
        async with connect(self.url) as ws:
            await self.receive(ws, 3)
            await play(self.server, rows, speed=1e6)
            got = await self.receive(ws, len(rows))
        self.assertEqual([(m['type'], m['data']) for m in got], [(t, d) for _, t, d in rows])


if __name__ == '__main__':
    unittest.main()

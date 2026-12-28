import asyncio
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_api.events import Publisher, screen_events  # noqa: E402
from inf_api.live import Recognizer, run  # noqa: E402
from inf_api.mock import load_recording  # noqa: E402
from inf_api.recorder import Recorder  # noqa: E402
from inf_api.server import ApiServer  # noqa: E402
from inf_lens.reader import Screen  # noqa: E402
from inf_lens.reading import CONFIRMED, PENDING, UNKNOWN, Reading  # noqa: E402
from inf_lens.screen import Location  # noqa: E402
from inf_lens.session import STABLE, Session  # noqa: E402
from inf_lens.songs import SongFinder, same_text  # noqa: E402


def ok(v):
    return Reading(v, CONFIRMED, ['check'])


def read(v, **kw):
    return Reading(v, PENDING, **kw)


def screen(kind='result', height=1080, **values):
    return Screen(Location(True), kind, '1P', values, height)


NONE = Screen(Location(False), height=1080)


class Feed:
    def __init__(self):
        self.session, self.now = Session(), 100.0

    def __call__(self, s, seconds=0.0, step=0.2):
        for _ in range(max(1, round(seconds / step))):
            out = self.session.update(s, self.now)
            self.now += step
        return out

    def status(self, *args, name='score', **kw):
        r = self(*args, **kw).values[name]
        return r.value, r.status


class Confirm(unittest.TestCase):
    def setUp(self):
        self.feed = Feed()

    def test_confirmed_only_after_settling(self):
        self.assertEqual(self.feed.status(screen(score=ok(0))), (0, PENDING))
        self.assertEqual(self.feed.status(screen(score=ok(0)), 0.6), (0, PENDING))
        self.assertEqual(self.feed.status(screen(score=ok(0)), 0.8), (0, CONFIRMED))

    def test_nothing_is_confirmed_while_a_number_moves(self):
        # 検算が 0 = 0 で成立しても、ほかの数字が動いているうちは確定しない
        for n in range(20):
            self.assertEqual(self.feed.status(screen(score=ok(0), notes=read(n))), (0, PENDING))
        self.assertEqual(self.feed.status(screen(score=ok(0), notes=read(20)), 1.6), (0, CONFIRMED))

    def test_stable_reading_without_check(self):
        r = self.feed(screen(combo_break=read(14)), 1.6).values['combo_break']
        self.assertEqual((r.status, r.checks), (CONFIRMED, [STABLE]))

    def test_not_confirmed_by_stability(self):
        self.assertEqual(self.feed.status(screen(title=read('曲')), 5, name='title'), ('曲', PENDING))
        self.assertEqual(Feed().status(screen(score=read(5, failed=['pg_gr_sum'])), 5), (5, PENDING))
        self.assertEqual(Feed().status(screen(score=read(5), height=480), 5), (5, PENDING))
        self.assertEqual(Feed().status(screen(score=Reading()), 5), (None, UNKNOWN))
        self.assertEqual(Feed().status(screen(option=Reading(note='not_displayed')), 5, name='option'), (None, UNKNOWN))

    def test_absent_value_can_be_confirmed(self):
        self.assertEqual(self.feed.status(screen(miss=read(None, note='absent')), 1.6, name='miss'), (None, CONFIRMED))

    def test_short_misreading_is_ignored(self):
        self.feed(screen(score=ok(1792)), 1.6)
        self.assertEqual(self.feed.status(screen(score=Reading())), (1792, CONFIRMED))
        self.assertEqual(self.feed.status(screen(score=read(1192))), (1792, CONFIRMED))
        self.assertEqual(self.feed.status(screen(score=ok(1792)), 0.4), (1792, CONFIRMED))
        self.assertEqual(self.feed.status(screen(score=ok(1800)), 1.6), (1800, CONFIRMED))  # 続けば直す

    def test_unconfirmed_value_is_dropped_when_unreadable(self):
        # 表示の途中で別の曲名と読み違え、その後は読めないとき、違う曲名を出し続けない
        self.feed(screen(title=read('違う曲'), score=ok(5)))
        self.assertEqual(self.feed.status(screen(title=Reading(), score=ok(5)), 2, name='title'), (None, UNKNOWN))

    def test_leaving_forgets_values(self):
        self.feed(screen(score=ok(5)), 1.6)
        self.assertEqual(self.feed(NONE).kind, 'result')  # 一瞬見失っただけ
        self.assertIsNone(self.feed(NONE, 0.8).kind)
        self.assertEqual(self.feed.status(screen(score=ok(5))), (5, PENDING))

    def test_lost_capture(self):
        self.assertIsNone(self.feed(None))
        self.feed(screen(score=ok(5)), 1.6)
        self.assertIsNone(self.feed(None, 0.8).kind)
        self.assertIsNone(self.feed(None, 1.6))

    def test_next_song_does_not_inherit_values(self):
        def select(title, score):
            return screen('select', item=read('song'), title=title, best_score=score)
        get = dict(name='best_score')
        self.assertEqual(self.feed.status(select(ok('A'), read(100)), 1.6, **get), (100, CONFIRMED))
        self.assertEqual(self.feed.status(select(ok('B'), Reading()), **get), (None, UNKNOWN))
        # 曲名が読めない曲どうしでも、前の値を残さない
        self.feed(select(Reading(), read(200)), 1.6)
        self.assertEqual(self.feed.status(select(Reading(), Reading()), **get), (None, UNKNOWN))


class SongCache(unittest.TestCase):
    def image(self, seed, width=300):
        block = np.random.default_rng(seed).integers(0, 2, (8, width // 4), np.uint8) * 255
        return np.repeat(block.repeat(4, 0).repeat(4, 1)[..., None], 3, 2)

    def test_one_changed_letter_is_another_text(self):
        a = self.image(1)
        b = a.copy()
        b[:, 200:224] = self.image(2)[:, 200:224]
        self.assertTrue(same_text(a, (a * 0.8).astype(np.uint8)))
        self.assertFalse(same_text(a, b))
        self.assertFalse(same_text(a, a[:, :200]))

    def test_ocr_is_skipped_for_same_song(self):
        calls = []

        class Ocr:
            def read(self, image, tight):
                calls.append(1)
                return ['title']

        class Master:
            sure = True

            def find(self, titles, artists):
                return {'title': 'title'}, self.sure
        finder = SongFinder(Master(), Ocr())
        for _ in range(5):
            finder.find(self.image(1), self.image(3))
        self.assertEqual(len(calls), 2)
        finder.find(self.image(2), self.image(3))
        self.assertEqual(len(calls), 4)
        Master.sure = False
        for _ in range(40):
            finder.find(self.image(4), self.image(3))
        self.assertEqual(len(calls), 4 + 2 * len(SongFinder.TIGHT) * len(SongFinder.TRY_AT))


class Record(unittest.TestCase):
    def test_log_can_be_replayed_and_images_are_limited(self):
        publisher, frame = Publisher('live', 'x'), np.zeros((90, 160, 3), np.uint8)
        with tempfile.TemporaryDirectory() as folder:
            now = [0.0]
            r = Recorder(folder, clock=lambda: now[0])
            r.MAX_IMAGES = 2
            for n in range(4):
                now[0] += 1
                events = screen_events(screen(score=ok(n)))
                r.add(frame, [m for m in (publisher.publish(*e) for e in events) if m])
            r.add(None, [])
            rows = load_recording(r.folder / 'log.jsonl')
            self.assertEqual([d['score']['value'] for _, t, d in rows if t == 'result'], [0, 1, 2, 3])
            self.assertEqual(sum(ms for ms, _, _ in rows), 4000)
            self.assertEqual(len(list(r.folder.glob('*.png'))), 2)

    def test_other_screens_are_saved_only_when_asked(self):
        frame = np.zeros((90, 160, 3), np.uint8)
        for others, count in ((False, 0), (True, 2)):
            with tempfile.TemporaryDirectory() as folder:
                now = [0.0]
                r = Recorder(folder, others, clock=lambda: now[0])
                for _ in range(35):
                    now[0] += 1
                    r.add(frame, [])
                self.assertEqual(len(list(r.folder.glob('*.png'))), count)


class Live(unittest.IsolatedAsyncioTestCase):
    async def test_recovers_from_capture_error(self):
        made, frame = [], np.zeros((1080, 1920, 3), np.uint8)

        class Source:
            def __init__(self):
                made.append(self)
                self.closed = False

            def read(self):
                if len(made) == 1:
                    raise OSError('window closed')
                return frame

            def close(self):
                self.closed = True

        class Reader:
            count = 0

            def read(self, image):
                self.count += 1
                return NONE
        reader = Reader()
        async with ApiServer(Publisher('live', 'x'), port=0) as server:
            task = asyncio.create_task(run(Recognizer(Source, reader), server, 0.01))
            await asyncio.sleep(1.3)
            self.assertTrue(server.publisher.latest['screen']['data']['capture_ready'])
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual([s.closed for s in made], [True, True])
        self.assertEqual(reader.count, 1)  # 同じ画像は読み直さない

    async def test_reads_less_often_while_playing(self):
        now, shown = [0.0], [NONE]

        class Source:
            def read(self):
                return np.zeros((2, 2, 3), np.uint8)

            def close(self):
                pass

        class Reader:
            def read(self, image):
                return shown[0]
        r = Recognizer(Source, Reader(), clock=lambda: now[0])

        def after(seconds, s):
            now[0] += seconds
            shown[0] = s
            r.step()
            return r.playing
        self.assertFalse(after(0, NONE))
        self.assertFalse(after(2.9, NONE))    # 曲の読み込みなど、短い間は変えない
        self.assertTrue(after(0.2, NONE))
        self.assertFalse(after(1, screen()))  # リザルトに気づいたら、すぐ戻す
        self.assertFalse(after(1, NONE))

        waits = []

        async def sleep(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                raise asyncio.CancelledError
        for playing, low, high in ((False, 0.1, 0.2), (True, 0.9, 1.0)):
            waits.clear()
            r.other_since = now[0] - 10 if playing else None
            shown[0] = NONE if playing else screen()
            async with ApiServer(Publisher('live', 'x'), port=0) as server:
                with mock.patch('inf_api.live.asyncio.sleep', sleep), self.assertRaises(asyncio.CancelledError):
                    await run(r, server, 0.2, play_interval=1.0)
            self.assertTrue(all(low < w <= high for w in waits), waits)


if __name__ == '__main__':
    unittest.main()

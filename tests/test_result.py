"""python -m unittest discover tests（画像は不要）"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_lens.clear import check_clears  # noqa: E402
from inf_lens.matching import least_similar, match  # noqa: E402
from inf_lens.reading import CONFIRMED, PENDING, Reading, update_status  # noqa: E402
from inf_lens.__main__ import SONGS, TEMPLATES  # noqa: E402
from inf_lens.result import (ResultReader, add_titles, apply_checks, check_charts, load_layout,  # noqa: E402
                             load_templates, pick_titles, split_option, split_titles)
from inf_lens.screen import add_anchor_templates, align, fit_frame, locate  # noqa: E402
from inf_lens.select import _choose  # noqa: E402
from inf_lens.songs import SongMaster, load_songs  # noqa: E402

VALUES = dict(score=2096, pgreat=912, great=272, good=92, bad=5, poor=14, miss=19,
              fast=223, slow=141, best_score=2113, best_miss=13, combo_break=10, notes=1286)


UNCHECKED = {'best_score', 'best_miss', 'combo_break', 'notes'}


def readings(**changes):
    return {k: Reading(v, PENDING) for k, v in {**VALUES, **changes}.items()}


class Checks(unittest.TestCase):
    def test_consistent_values_are_confirmed(self):
        r = readings()
        apply_checks(r)
        confirmed = {k for k, v in r.items() if v.status == CONFIRMED}
        # 確定の根拠になる検算がない項目は、保留のまま
        self.assertEqual(confirmed, set(VALUES) - UNCHECKED)

    def test_single_misread_is_never_confirmed(self):
        for name in set(VALUES) - UNCHECKED:
            for wrong in range(0, 3000):
                if wrong == VALUES[name]:
                    continue
                r = readings(**{name: wrong})
                apply_checks(r)
                self.assertEqual(r[name].status, PENDING, (name, wrong))

    def test_missing_miss_count_leaves_bad_and_poor_pending(self):
        r = readings(miss=None)
        apply_checks(r)
        self.assertEqual((r['bad'].status, r['poor'].status), (PENDING, PENDING))
        self.assertEqual(r['score'].status, CONFIRMED)


class Charts(unittest.TestCase):
    CHARTS = {'ILIAS|DP|ANOTHER': (10, 1286)}

    def read(self, **changes):
        v = {**dict(title='ILIAS', play_mode='DP', difficulty='ANOTHER', level=10, notes=1286), **changes}
        r = {k: Reading(x, PENDING) for k, x in v.items()}
        check_charts(r, self.CHARTS)
        update_status(r)
        return {x.status for x in r.values()}

    def test_registered_chart_is_confirmed(self):
        self.assertEqual(self.read(), {CONFIRMED})

    def test_mismatch_or_unregistered_is_pending(self):
        for change in ({'notes': 1288}, {'level': 11}, {'title': 'ANCHOR'}, {'difficulty': 'HYPER'}):
            self.assertEqual(self.read(**change), {PENDING}, change)


class BundledData(unittest.TestCase):
    """公開する data/ に、公開しないものが混ざっていないこと。"""

    def test_only_a_few_song_titles_are_bundled(self):
        # 同梱するのは、OCRで確定できない曲だけ。全曲分が混ざったら気づけるようにする
        t = load_templates(TEMPLATES)
        names = t['titles'][0]
        self.assertLess(len(names) + len(t['select']['titles'][0]), 30)
        self.assertEqual({k.rsplit('|', 2)[0] for k in t['charts']} - set(names), set())

    def test_pick_titles(self):
        rows = np.arange(6).reshape(3, 2)
        titles = {'titles': (['A', 'B', 'C'], rows), 'charts': {'A|SP|HYPER': (8, 900), 'C|D|DP|ANOTHER': (9, 1000)},
                  'select_titles': (['A', 'B', 'C'], rows)}
        t = pick_titles(titles, {'A'}, set())
        self.assertEqual((t['titles'][0], t['titles'][1].tolist()), (['A'], [[0, 1]]))
        self.assertEqual((t['charts'], t['select_titles']), ({'A|SP|HYPER': (8, 900)}, ([], None)))

    def test_songs_have_only_title_and_artist(self):
        songs = load_songs(SONGS)
        self.assertGreater(len(songs), 1000)
        self.assertEqual({tuple(s) for s in songs}, {('title', 'artist')})

    def test_split_titles_can_be_added_back(self):
        def make():
            return {'titles': (['A'], 1), 'charts': {'A|SP|HYPER': (8, 900)}, 'select': {'titles': (['B'], 2)}}
        t = make()
        titles = split_titles(t)
        self.assertEqual((t['titles'], t['charts'], t['select']['titles']), (([], None), {}, ([], None)))
        add_titles(t, titles)
        self.assertEqual(t, make())


class TitleConflict(unittest.TestCase):
    """画像で選んだ曲名が、登録済みの譜面と合わないとき。"""
    CHARTS = {'蛇神|DP|ANOTHER': (12, 1500), '海神|DP|ANOTHER': (12, 1557)}

    def resolve(self, by_ocr, notes=1557, charts=CHARTS):
        r = {k: Reading(v, PENDING) for k, v in dict(
            title='蛇神', play_mode='DP', difficulty='ANOTHER', level=12, notes=notes).items()}
        reader = ResultReader.__new__(ResultReader)
        reader.templates, reader._title_by_ocr = {'charts': charts}, lambda bgr: by_ocr
        check_charts(r, charts)
        reader._resolve_title(None, r)
        update_status(r)
        return r

    def test_ocr_with_artist_replaces_the_title(self):
        r = self.resolve(Reading('海神', PENDING, ['artist'], note='ocr'))
        self.assertEqual((r['title'].value, r['title'].status, r['notes'].status), ('海神', CONFIRMED, CONFIRMED))
        # 登録のない曲なら、ほかの値に矛盾の印を残さない
        r = self.resolve(Reading('海神', PENDING, ['artist'], note='ocr'), charts={'蛇神|DP|ANOTHER': (12, 1500)})
        self.assertEqual((r['title'].status, r['notes'].failed), (CONFIRMED, []))

    def test_undecided_title_becomes_unknown(self):
        for by_ocr in (Reading(), Reading('海神', PENDING, note='ocr')):
            r = self.resolve(by_ocr)
            self.assertIsNone(r['title'].value)
            self.assertEqual(r['notes'].status, PENDING)

    def test_misread_number_keeps_the_title(self):
        r = self.resolve(Reading('蛇神', PENDING, ['artist'], note='ocr'), notes=1508)
        self.assertEqual((r['title'].value, r['notes'].status), ('蛇神', PENDING))


class Clears(unittest.TestCase):
    def read(self, now='F-COMBO', best='NO PLAY', combo_break=0, best_score=0, miss_note=''):
        r = dict(clear=Reading(now, PENDING), best_clear=Reading(best, PENDING),
                 combo_break=Reading(combo_break, PENDING), best_score=Reading(best_score, PENDING),
                 best_miss=Reading(None, PENDING, note='absent'), miss=Reading(None, PENDING, note=miss_note))
        check_clears(r)
        update_status(r)
        return r['clear'].status, r['best_clear'].status

    def test_full_combo_and_no_play_are_confirmed_by_other_fields(self):
        self.assertEqual(self.read(), (CONFIRMED, CONFIRMED))

    def test_contradictions_are_pending(self):
        self.assertEqual(self.read(combo_break=3)[0], PENDING)
        self.assertEqual(self.read(best_score=100)[1], PENDING)
        self.assertEqual(self.read(miss_note='absent')[0], PENDING)


class Matching(unittest.TestCase):
    def test_partly_different_text_is_found(self):
        a = np.random.default_rng(0).random((30, 480)).astype(np.float32)
        a[:, :200] = a[:, 280:] = 0
        b = a.copy()
        b[:, 200:240] = np.random.default_rng(1).random((30, 40))
        self.assertGreater(least_similar(a.ravel(), a.ravel() * 0.5, 30), 0.99)
        self.assertLess(least_similar(a.ravel(), b.ravel(), 30), 0.5)

    def test_flat_area_does_not_match(self):
        t = np.random.default_rng(0).random((1, 80), np.float32)
        t = (t - t.mean()) / np.linalg.norm(t - t.mean())
        score, _ = match(np.zeros((40, 40), np.float32), 10, 10, 8, 10, t)
        self.assertLess(abs(float(score[0])), 0.01)

    def test_out_of_range_is_an_error(self):
        with self.assertRaises(ValueError):
            match(np.zeros((40, 40), np.float32), 33, 10, 8, 10, np.zeros((1, 80), np.float32))


class Option(unittest.TestCase):
    def test_split(self):
        self.assertEqual(split_option('OFF/MIR,FLIP'), ['OFF', '/', 'MIR', ',', 'FLIP'])


class Screen(unittest.TestCase):
    """目印の位置に模様を描いた、作り物の画面で確かめる。"""

    @classmethod
    def setUpClass(cls):
        cls.layout = load_layout()
        rng = np.random.default_rng(1)
        cls.frame = np.zeros((1080, 1920, 3), np.uint8)
        for x, y, w, h in cls.layout['screen_check']['anchors'].values():
            block = rng.integers(0, 2, (h // 4 + 1, w // 4 + 1), np.uint8) * 255
            cls.frame[y:y + h, x:x + w] = block.repeat(4, 0).repeat(4, 1)[:h, :w, None]
        cls.templates = {'anchors': {}}
        add_anchor_templates(cls.templates['anchors'], cls.frame, cls.layout)

    def test_shift_is_found_and_undone(self):
        moved = np.roll(self.frame, (-7, 12), (0, 1))
        location = locate(moved, self.templates, self.layout)
        self.assertEqual((location.found, location.scale, location.dx, location.dy), (True, 1.0, 12, -7))
        fixed = align(moved, location, self.layout)
        self.assertTrue(np.array_equal(fixed[100:1040, 1000:1890], self.frame[100:1040, 1000:1890]))

    def test_other_screen_is_rejected(self):
        noise = np.random.default_rng(2).integers(0, 256, self.frame.shape, np.uint8)
        for frame in (np.zeros_like(self.frame), noise, self.frame[:, ::-1].copy()):
            self.assertFalse(locate(frame, self.templates, self.layout).found)

    def test_wrong_aspect_ratio_is_rejected(self):
        self.assertIsNone(fit_frame(np.zeros((1080, 1360, 3), np.uint8), self.layout))


class SelectChoice(unittest.TestCase):
    def test_choose_needs_height_and_margin(self):
        self.assertEqual(_choose({'6': 0.9, '8': 0.7}, 0.65, 0.1), '6')
        self.assertIsNone(_choose({'6': 0.9, '8': 0.85}, 0.65, 0.1))
        self.assertIsNone(_choose({'6': 0.5}, 0.65, 0.1))
        self.assertIsNone(_choose({}, 0.65, 0.1))

    def test_exact_title_wins_over_similar_title(self):
        master = SongMaster([{'title': t, 'artist': 'kors k', 'version': ''}
                             for t in ('Nasty Techniques', 'Insane Techniques')])
        song, sure = master.find(['Nasty Techniques'], ['kors k'])
        self.assertEqual((song['title'], sure), ('Nasty Techniques', True))
        # 完全に一致しなければ、似た曲名は決めない
        self.assertEqual(master.find(['nane Techniques'], ['kors k']), (None, False))


class Songs(unittest.TestCase):
    MASTER = SongMaster([dict(title=t, artist=a) for t, a in (
        ('MAGIC & LOVE', 'DJ Genki feat. Yukacco'), ('Holy Snow', 'Mutsuhiko Izumi'), ('V', 'TAKA'))])

    def test_ocr_mistakes_are_absorbed(self):
        song, sure = self.MASTER.find(['MAGIC & COVE'], ['DJ Genki feat. Yukacco'])
        self.assertEqual((song['title'], sure), ('MAGIC & LOVE', True))

    def test_song_missing_from_master_is_not_guessed(self):
        self.assertEqual(self.MASTER.find(['ZEPHYRANTHES'], ['TAG']), (None, False))

    def test_different_artist_is_not_accepted(self):
        self.assertEqual(self.MASTER.find(['Holy Snow'], ['Neulakyussra']), (None, False))

    def test_nothing_read(self):
        self.assertEqual(self.MASTER.find([], []), (None, False))


if __name__ == '__main__':
    unittest.main()

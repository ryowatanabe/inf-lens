"""python -m unittest discover tests（画像は不要）"""
import sys
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_lens.clear import check_clears  # noqa: E402
from inf_lens.matching import least_similar, match  # noqa: E402
from inf_lens.reading import CONFIRMED, PENDING, Reading, update_status  # noqa: E402
from inf_lens.__main__ import SONGS, TEMPLATES  # noqa: E402
from inf_lens.result import (ResultReader, add_titles, apply_checks, check_charts, load_layout,  # noqa: E402
                             load_select_layouts, load_templates, pick_titles, split_option, split_titles)
from inf_lens.screen import add_anchor_templates, align, fit_frame, locate  # noqa: E402
from inf_lens.select import SelectReader, _choose, _row, _score, hide_star  # noqa: E402
from inf_lens.songs import SongFinder, SongMaster, fold, load_songs  # noqa: E402
from inf_lens.speed import read_speed  # noqa: E402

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
        self.assertLess(len(set(names) | set(t['select']['titles'][0])), len(load_songs(SONGS)) * 0.1)
        self.assertEqual({k.rsplit('|', 2)[0] for k in t['charts']} - set(names), set())

    def test_every_level_has_a_template(self):
        """見本のないレベルは、形の似た別のレベルと読むことがある（2を8と読んだ）。"""
        t = load_templates(TEMPLATES)
        levels = {name.split('|')[1] for name in t['levels'][0]}
        self.assertEqual(levels, {str(n) for n in range(1, 13)})
        self.assertEqual(set(t['difficulties']), {'BEGINNER', 'NORMAL', 'HYPER', 'ANOTHER', 'LEGGENDARIA'})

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


class TitleByImage(unittest.TestCase):
    """画像で決めた曲名を、譜面が未登録のときにアーティスト名で確かめる。"""

    def confirm(self, by_ocr, artist):
        class Finder:
            def support(self, title):
                return ['artist'] if artist else []
        reader = ResultReader.__new__(ResultReader)
        reader.song_finder, reader._title_by_ocr = Finder(), lambda bgr: by_ocr
        out = {'title': Reading('冥', PENDING)}
        reader._confirm_by_ocr(None, out)
        update_status(out)
        return out['title'].value, out['title'].status

    def test_artist_decides(self):
        self.assertEqual(self.confirm(Reading(), True), ('冥', CONFIRMED))
        self.assertEqual(self.confirm(Reading(), False), ('冥', PENDING))

    def test_ocr_pointing_to_another_song_makes_it_unknown(self):
        self.assertIsNone(self.confirm(Reading('翼', PENDING, ['artist'], note='ocr'), True)[0])


class Clears(unittest.TestCase):
    def test_no_play_with_a_score_is_not_a_contradiction(self):
        # 段位認定などでのプレーは、スコアが残ってもNO PLAYのまま
        r = dict(clear=Reading(), best_clear=Reading('NO PLAY', PENDING), combo_break=Reading(),
                 best_score=Reading(679, PENDING), best_miss=Reading(5, PENDING), miss=Reading())
        check_clears(r)
        self.assertEqual((r['best_clear'].checks, r['best_clear'].failed), ([], []))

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

    def test_missing_miss_count_does_not_mean_failed(self):
        # A-SCRなどを付けると、完走してもミスカウントが「—」になる
        self.assertEqual(self.read(miss_note='absent')[0], CONFIRMED)

    def test_no_break_without_miss_count_is_not_always_a_full_combo(self):
        # A-SCRを付けると、COMBO BREAK が0でもA-CLEARになる
        def failed(miss_note):
            r = dict(clear=Reading('A-CLEAR', PENDING), best_clear=Reading(), combo_break=Reading(0, PENDING),
                     best_score=Reading(), best_miss=Reading(), miss=Reading(None, PENDING, note=miss_note))
            check_clears(r)
            return r['clear'].failed
        self.assertEqual((failed('absent'), failed('')), ([], ['no_break']))


class PlayMode(unittest.TestCase):
    """DP BATTLE は、画面下部の表示が「DP」のまま。オプション欄で見分ける。"""

    def read(self, shown='DP', battle=0.0, label=1.0, words=('BATTLE',)):
        reader = ResultReader({'words': dict.fromkeys(words)})
        reader.battle_score, reader.label_score = lambda edges: battle, lambda edges: label
        return reader._play_mode(shown, None)

    def test_battle_is_not_dp(self):
        self.assertEqual(self.read(battle=0.95), 'DP BATTLE')
        self.assertEqual(self.read(battle=0.3), 'DP')
        self.assertEqual(self.read('SP', battle=0.95), 'SP')

    def test_doubtful_option_is_not_answered_as_dp(self):
        self.assertIsNone(self.read(battle=0.6))
        self.assertIsNone(self.read(battle=0.95, label=0.6))

    def test_without_template(self):
        self.assertEqual(self.read(battle=0.95, words=()), 'DP')


class Matching(unittest.TestCase):
    def test_partly_different_text_is_found(self):
        a = np.random.default_rng(0).random((30, 480)).astype(np.float32)
        a[:, :200] = a[:, 280:] = 0
        b = a.copy()
        b[:, 200:240] = np.random.default_rng(1).random((30, 40))
        self.assertGreater(least_similar(a.ravel(), a.ravel() * 0.5, 30), 0.99)
        self.assertLess(least_similar(a.ravel(), b.ravel(), 30), 0.5)

    def test_background_pattern_is_not_compared(self):
        rng = np.random.default_rng(4)
        text = np.zeros((30, 240), np.float32)
        text[:, :48] = rng.random((30, 48)) * 600
        behind = text.copy()
        behind[:, 96:] = rng.random((30, 144)) * 150  # 文字より弱い、背景の模様
        self.assertGreater(least_similar(text.reshape(1, -1), behind.reshape(1, -1), 30), 0.9)
        behind[:, 48:72] = rng.random((30, 24)) * 600  # 文字が1つ多い（「V」と「V2」）
        self.assertLess(least_similar(text.reshape(1, -1), behind.reshape(1, -1), 30), 0.7)

    def test_flat_area_does_not_match(self):
        t = np.random.default_rng(0).random((1, 80), np.float32)
        t = (t - t.mean()) / np.linalg.norm(t - t.mean())
        score, _ = match(np.zeros((40, 40), np.float32), 10, 10, 8, 10, t)
        self.assertLess(abs(float(score[0])), 0.01)

    def test_out_of_range_is_an_error(self):
        with self.assertRaises(ValueError):
            match(np.zeros((40, 40), np.float32), 33, 10, 8, 10, np.zeros((1, 80), np.float32))


class PlaySpeed(unittest.TestCase):
    """見本の輪郭を並べた画像で確かめる。"""

    def setUp(self):
        self.templates, self.layout = load_templates(TEMPLATES), load_layout()

    def read(self, text, label='gray', templates=None):
        """text の数字は見本の輪郭、それ以外の文字はノイズにする。label: None なら表示なし。"""
        spec = self.layout['play_speed']
        (x0, y0, x1, y1), d = spec['roi'], spec['digits']
        edges = np.zeros((y1 - y0, x1 - x0), np.float32)

        def put(x, y, size, row):
            edges[y - y0:y - y0 + size[1], x - x0:x - x0 + size[0]] = row.reshape(size[1], size[0])
        names, rows = self.templates['speed_digits']
        for x, ch in zip(d['left'], text, strict=True):
            put(x, d['top'], d['size'], rows[names.index(ch)] if ch in names else
                np.random.default_rng(0).normal(0, 0.05, rows.shape[1]))
        if label:
            kinds, rows = self.templates['speed_labels']
            put(*spec['label'][:2], spec['label'][2:], rows[kinds.index(label)])
        with mock.patch('inf_lens.speed._edges', return_value=edges):
            return read_speed(None, templates or self.templates, self.layout)

    def test_read_with_both_plates(self):
        for label in ('gray', 'blue'):
            for text, value in (('120', 1.2), ('075', 0.75), ('085', 0.85), ('090', 0.9), ('130', 1.3), ('145', 1.45)):
                r = self.read(text, label)
                self.assertEqual((r.value, r.status), (value, PENDING), (label, text))

    def test_hidden_and_unreadable_are_different(self):
        self.assertEqual(self.read('090', label=None).note, 'not_displayed')
        r = self.read('0?0')
        self.assertEqual((r.value, r.note), (None, ''))

    def test_digit_without_a_template_is_not_replaced_by_a_similar_one(self):
        names, rows = self.templates['speed_digits']
        for text in ('070', '075', '080', '090', '110', '120', '130', '140'):
            self.assertIsNotNone(self.read(text).value, text)
            for ch in set(text):
                keep = [i for i, n in enumerate(names) if n != ch]
                less = {**self.templates, 'speed_digits': ([names[i] for i in keep], rows[keep])}
                # 倍率の範囲の確認に頼らず、数字の見分けだけで不明になること
                with mock.patch.dict(self.layout['play_speed'], range=[0, 999], step=1):
                    self.assertIsNone(self.read(text, templates=less).value, (text, ch))

    def test_every_selectable_speed_is_read_and_others_are_not(self):
        for value in range(0, 200):
            expected = value / 100 if 70 <= value <= 150 and value % 5 == 0 else None
            if '6' not in f'{value:03}':  # 6 は選べる倍率に出てこないので、見本がない
                self.assertEqual(self.read(f'{value:03}').value, expected, value)

    def test_without_templates(self):
        r = self.read('090', templates={'words': {}})
        self.assertEqual((r.value, r.note), (None, ''))


class Option(unittest.TestCase):
    def test_split(self):
        self.assertEqual(split_option('OFF/MIR,FLIP'), ['OFF', '/', 'MIR', ',', 'FLIP'])

    def test_bundled_words_are_told_apart(self):
        """RAN と RANDOM のように書き出しが同じ語も、同梱の見本どうしで取り違えない。"""
        reader = ResultReader(load_templates(TEMPLATES))
        option, words = reader.layout['option'], {**reader.templates['words'], **reader.templates['separators']}
        x0, y = reader._local(option['text_left'], option['top'])
        lx, ly, lw, lh = option['label']
        lx, ly = reader._local(lx, ly)
        height, width = reader.layout['roi'][3] - reader.layout['roi'][1], reader.layout['roi'][2] - reader.layout['roi'][0]

        def draw(edges, x, y, w, h, template):
            t = template.reshape(h, w)
            edges[y:y + h, x:x + w] = (t - t.min()) / (t.max() - t.min()) * 255
        for word in sorted(reader.templates['words']):
            for text in (word, f'{word},A-SCR'):
                with self.subTest(text):
                    edges, x = np.zeros((height, width), np.float32), x0
                    draw(edges, lx, ly, lw, lh, reader.templates['label'][0])
                    for token in split_option(text):
                        w, t = words[token]
                        draw(edges, x, y, w, option['height'], t)
                        x += w + (2 if token == ',' else option['gap'])
                    self.assertEqual(reader._option(edges).value, text)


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


class SelectSide(unittest.TestCase):
    """選曲画面の1P側と2P側。同じ部品を、それぞれの位置に置いた作り物の画面で確かめる。"""

    def test_side_is_found_with_shared_templates(self):
        layouts, rng = load_select_layouts(), np.random.default_rng(1)
        boxes = {side: {**c['screen_check']['anchors'], 'side': c['side']['box']} for side, c in layouts.items()}
        frames = {side: np.zeros((1080, 1920, 3), np.uint8) for side in layouts}
        for name, (_, _, w, h) in boxes['1P'].items():
            block = rng.integers(0, 2, (h // 4 + 1, w // 4 + 1), np.uint8) * 255
            for side, frame in frames.items():
                x, y = boxes[side][name][:2]
                frame[y:y + h, x:x + w] = block.repeat(4, 0).repeat(4, 1)[:h, :w, None]
        templates = {'anchors': {}, 'side': _row(frames['1P'], *boxes['1P']['side'])}
        add_anchor_templates(templates['anchors'], frames['1P'], layouts['1P'])
        for shown, frame in frames.items():
            for side, layout in layouts.items():
                with self.subTest(shown=shown, layout=side):
                    self.assertEqual(locate(frame, templates, layout).found, shown == side)
                    self.assertEqual(SelectReader(templates, layout).side(frame), side if shown == side else None)


class SelectTitle(unittest.TestCase):
    """選曲画面の曲名。OCRと画像照合の結果を組み合わせる。"""

    def read(self, by_ocr, by_image, support=()):
        class Finder:
            def find(self, *images):
                return by_ocr

            def support(self, title):
                return list(support)
        reader = SelectReader({}, load_layout('select'), Finder())
        reader._title_by_image = lambda frame: by_image
        out = {'title': reader._title(np.zeros((1080, 1920, 3), np.uint8))}
        update_status(out)
        return out['title'].value, out['title'].status

    def test_image_and_ocr(self):
        song = {'title': '摩天楼'}
        self.assertEqual(self.read((song, True), '冥'), ('摩天楼', CONFIRMED))
        self.assertEqual(self.read((song, False), None), ('摩天楼', PENDING))
        self.assertEqual(self.read((song, False), '摩天楼', ['artist']), ('摩天楼', CONFIRMED))
        self.assertEqual(self.read((None, False), '冥'), ('冥', PENDING))
        self.assertIsNone(self.read((song, False), '冥')[0])


class SelectTitleImage(unittest.TestCase):
    """選曲画面の曲名の画像照合。余白の模様が同じで、全体の一致度が高い曲名どうしを見分ける。"""

    def read(self, shown, *others):
        layout = load_layout('select')
        x, y, w, h = layout['title']['box']

        def frame(seed):
            out = np.zeros((1080, 1920, 3), np.uint8)
            blocks = np.random.default_rng(9).integers(0, 2, (h // 3, 120), np.uint8) * 200
            out[y:y + h, x + 60:x + 420] = np.kron(blocks, np.ones((3, 3), np.uint8))[:, :, None]
            blocks = np.random.default_rng(seed).integers(0, 2, (h // 3, 12), np.uint8) * 200
            out[y:y + h, x + 6:x + 42] = np.kron(blocks, np.ones((3, 3), np.uint8))[:, :, None]
            return out
        rows = np.stack([_row(frame(s), x, y, w, h) for s in others])
        reader = SelectReader({'titles': ([str(s) for s in others], rows)}, layout)
        scores = _score(frame(shown), layout['title']['box'], rows)
        return reader._title_by_image(frame(shown)), scores, layout['title']

    def test_rival_with_a_different_part_is_ignored(self):
        name, scores, c = self.read(1, 1, 2)
        self.assertLess(scores[0] - scores[1], c['margin_min'])
        self.assertEqual(name, '1')

    def test_unknown_or_identical_titles_are_not_answered(self):
        name, scores, c = self.read(3, 1, 2)
        self.assertGreater(scores.max(), c['min'])
        self.assertIsNone(name)
        self.assertIsNone(self.read(1, 1, 1)[0])


class SelectChoice(unittest.TestCase):
    def test_star_over_the_title_is_hidden(self):
        layout = load_layout('select')
        frame = np.full((1080, 1920, 3), 40, np.uint8)
        self.assertIs(hide_star(frame, layout), frame)
        x, y, w, h = layout['star']['box']
        frame[y + 5:y + h - 5, x + 5:x + w - 5] = (0, 195, 255)  # 黄色
        self.assertTrue((hide_star(frame, layout) == 40).all())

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

    def test_lookalike_letters_and_accents(self):
        self.assertEqual(fold('ＴЁЯＲＡ'), fold('TÉRRA'))
        self.assertEqual(fold('ΕΛΠΙΣ')[0], 'e')
        self.assertNotEqual(fold('ハ'), fold('バ'))
        self.assertNotEqual(fold('ハ'), fold('パ'))

    def test_version_missing_from_master_is_not_confirmed(self):
        master = SongMaster([{'title': 'Timepiece phase II', 'artist': 'TAG'},
                             {'title': 'Other Song', 'artist': 'Someone'}])
        self.assertFalse(master.find(['Timepiece phase II (CN Ver.)'], ['TAG'])[1])
        self.assertTrue(master.find(['Timepiece phase II'], ['TAG'])[1])

    def test_long_title_without_artist_is_pending(self):
        master = SongMaster([{'title': 'SOLID STATE SQUAD', 'artist': 'Someone'},
                             {'title': 'Other Song', 'artist': 'Another'}])
        song, sure = master.find(['SOLID STATE SQUAD'], ['??'])
        self.assertEqual((song['title'], sure), ('SOLID STATE SQUAD', False))
        self.assertIsNone(master.find(['SOLID STATE SQUAD -RISEN'], ['??'])[0])

    def test_artist_supports_a_title_read_from_image(self):
        master = SongMaster([{'title': 'V', 'artist': 'TAKA'}, {'title': 'V2', 'artist': 'TAKA'},
                             {'title': '≡+≡', 'artist': 'Ryu☆'}, {'title': 'O/D*20', 'artist': 'Ryu*'}])
        self.assertTrue(master.artist_matches('V', ['TAKA', 'E_TAKA']))
        self.assertFalse(master.artist_matches('V', ['Nhato']))
        self.assertFalse(master.artist_matches('V', []))
        self.assertFalse(master.artist_matches('マスタにない曲', ['TAKA']))
        self.assertFalse(master.artist_matches('≡+≡', ['TAKA', 'Ryu']))  # 別のアーティストのほうがよく合う

    def test_partly_read_artist_does_not_hide_a_full_reading(self):
        master = SongMaster([{'title': '焱影', 'artist': 'RoughSkreamZ feat.楽天斎'},
                             {'title': '別の曲', 'artist': 'RoughSkreamZ'}])
        self.assertTrue(master.artist_matches('焱影', ['RoughSkreamZ', 'RoughSkreamZ feat. 斎']))
        self.assertFalse(master.artist_matches('焱影', ['RoughSkreamZ']))

    def test_dropped_voiced_marks_in_artist_are_ignored(self):
        master = SongMaster([{'title': '音楽', 'artist': '弁士カンタビレオ'}, {'title': 'A', 'artist': 'vivi'}])
        self.assertTrue(master.artist_matches('音楽', ['井 士 カ ン タ ヒ レ オ', 'v II']))
        self.assertFalse(master.artist_matches('音楽', ['井 士 カ ン']))

    def test_symbols_in_artist_are_ignored(self):
        with_quotes, without = 'BEMANI Sound Team "HuΣeR" feat.Fernweh', 'BEMANI Sound Team HuΣeR feat.Fernweh'
        master = SongMaster([{'title': '≡+≡', 'artist': 'Ryu☆'}, {'title': 'O/D*20', 'artist': 'Ryu*'},
                             {'title': '逆月', 'artist': with_quotes}, {'title': '純真可憐デザイア', 'artist': without},
                             {'title': 'Iris', 'artist': 'BEMANI Sound Team "HuΣeR" feat.紫村 花澄'}])
        self.assertTrue(master.artist_matches('≡+≡', ['Ryu*']))  # OCRは☆を「*」と読む
        self.assertTrue(master.artist_matches('逆月', ['BEMANI Sound Team HuEeR feat.Fernweh']))  # 引用符は読めない
        self.assertFalse(master.artist_matches('Iris', ['BEMANI Sound Team HuEeR feat.Fernweh']))
        self.assertTrue(SongMaster([{'title': '朧', 'artist': 'HHH×MM×ST'}]).artist_matches('朧', ['HHHXMMXST']))
        # 同じ扱いになるアーティストの曲は、曲名で区別する
        self.assertEqual(master.find(['O/D*20'], ['Ryu*'])[0]['title'], 'O/D*20')
        self.assertIsNone(master.find(['??'], ['Ryu*'])[0])

    def test_title_text_supports_a_title_read_from_image(self):
        # 「朱雀」のような短いアーティスト名は、OCRで読めないことがある
        master = SongMaster([{'title': 'CONTRACT', 'artist': '朱雀'}, {'title': '3y3s', 'artist': '青龍'},
                             {'title': '3y3s(Long ver.)', 'artist': '青龍'}])
        self.assertTrue(master.title_matches('CONTRACT', ['CONTRA-CT']))
        self.assertFalse(master.title_matches('CONTRACT', []))
        self.assertFalse(master.title_matches('3y3s', ['3y3s(Long ver.)']))

    def test_artist_of_the_previous_song_is_not_used(self):
        class Ocr:
            def read(self, image, tight):
                return ['TAKA'] if image is artist else []
        artist, finder = np.zeros((34, 720, 3), np.uint8), None
        finder = SongFinder(SongMaster([{'title': 'V', 'artist': 'TAKA'}, {'title': 'I', 'artist': '黒魔'}]), Ocr())
        first = np.zeros((34, 200, 3), np.uint8)
        first[8:26, 20:60] = 255
        finder.find(first, artist)
        self.assertEqual(finder.support('V'), ['artist'])
        finder.find(first[:, ::-1].copy(), np.zeros((34, 720, 3), np.uint8))
        self.assertEqual(finder.support('V'), [])

    def test_short_title_needs_every_reading_to_agree(self):
        master = SongMaster([{'title': t, 'artist': 'TAKA'} for t in ('V', 'V2')] +
                            [{'title': 'CONTRACT', 'artist': '朱雀'}, {'title': '冥', 'artist': 'Amuro vs Killer'}])

        def find(artist, *titles):
            class Ocr:
                def read(self, image, tight):
                    return [artist] if image == 'artist' else [titles[tight]] if titles[tight] else []
            song, sure = SongFinder(master, Ocr())._read('title', ['artist'])
            return song and song['title'], sure
        self.assertEqual(find('TAKA', 'V2', 'V2'), ('V2', True))
        # どの読み方でも「2」が落ちることがあるので、「V」はOCRだけでは確定しない
        self.assertEqual(find('TAKA', 'V', 'V'), ('V', False))
        self.assertEqual(find('Amuro vs Killer', '冥', '冥'), ('冥', True))
        # 「2」を落として読んだときに「V」と答えない
        self.assertEqual(find('TAKA', 'V', 'V2'), (None, False))
        self.assertEqual(find('TAKA', 'V2', 'V'), (None, False))
        self.assertEqual(find('TAKA', 'V', ''), ('V', False))
        # 長い曲名は、1つの読み方で決まれば確定する
        self.assertEqual(find('朱雀', 'CONTRACT', ''), ('CONTRACT', True))

    def test_nothing_read(self):
        self.assertEqual(self.MASTER.find([], []), (None, False))


if __name__ == '__main__':
    unittest.main()

"""python -m unittest discover tests（画像は不要。合成した画像を使う）"""
import contextlib
import csv
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_lens.__main__ import TEMPLATES  # noqa: E402
from inf_lens.build import build, drop_similar  # noqa: E402
from inf_lens.result import add_titles, load_layout, load_templates, merge_templates  # noqa: E402

RESULT = dict(side='2P', title='追加の曲', difficulty='ANOTHER', level='12', notes='1286', best_score='2113',
              score='2096', best_miss='13', miss='19', pgreat='912', great='272', good='92', bad='5', poor='14',
              fast='223', slow='141', combo_break='10', option='', play_mode='DP', best_clear='CLEAR', clear='CLEAR',
              play_speed='')
SELECT = dict(side='1P', title='追加の曲', play_mode='DP', difficulty='ANOTHER', level='12', levels='-/5/9/12/-',
              best_score='2113', best_miss='13', best_clear='CLEAR')


def fake_frame(seed):
    """灰色の雑音に、難易度とレベルの代わりの色つきの四角を置いた画像。"""
    gray = np.random.default_rng(seed).integers(0, 255, (1080, 1920, 1), np.uint8)
    frame = np.repeat(gray, 3, 2)
    d = load_layout()['chart']['difficulty']
    x, y, h = d['area'][0] + 20, d['top'], d['height']
    for left, right in ((x, x + 100), (x + 100 + d['word_gap'] + 5, x + 130 + d['word_gap'])):
        frame[y:y + h, left:right] = (0, 0, 255)
    return frame


class Build(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.templates = self.root / 'data' / 'templates.npz'
        self.templates.parent.mkdir()
        shutil.copy(TEMPLATES, self.templates)

    def build(self, name, rebuild=False, result=(), select=()):
        """result と select は、正解のうち変える項目の一覧。画面に出した文を返す。"""
        root = self.root / name
        root.mkdir()
        for file, base, rows in (('labels.csv', RESULT, result), ('select_labels.csv', SELECT, select)):
            if not rows:
                continue
            with open(root / file, 'w', encoding='utf-8-sig', newline='') as f:
                writer = csv.DictWriter(f, ['file', *base])
                writer.writeheader()
                for n, change in enumerate(rows):
                    image = f'{Path(file).stem}{n}.png'
                    cv2.imencode('.png', fake_frame(n))[1].tofile(root / image)
                    writer.writerow({'file': image, **base, **change})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            build(root, self.templates, None, rebuild)
        return out.getvalue()

    def assert_kept(self, before, after, path=''):
        """before の見本が、すべて同じ値で after に残っていること。"""
        if isinstance(before, dict):
            for key, value in before.items():
                self.assertIn(key, after, path)
                self.assert_kept(value, after[key], f'{path}/{key}')
        elif isinstance(before, np.ndarray):
            np.testing.assert_array_equal(before, after[:len(before)], path)
        elif isinstance(before, (list, tuple)):
            for a, b in zip(before, after, strict=False):
                self.assert_kept(a, b, path)
            self.assertGreaterEqual(len(after), len(before), path)
        else:
            self.assertEqual(before, after, path)

    def test_one_image_adds_a_song_and_keeps_everything(self):
        before = load_templates(TEMPLATES)
        self.build('mine', result=[{}], select=[{}])
        after = load_templates(self.templates)
        self.assert_kept(before, after)
        self.assertEqual(after['titles'][0], [*before['titles'][0], '追加の曲'])
        self.assertEqual(after['select']['titles'][0], [*before['select']['titles'][0], '追加の曲'])
        self.assertEqual(after['charts']['追加の曲|DP|ANOTHER'], [12, 1286])

    def test_battle_is_another_chart_with_the_same_display(self):
        before = load_templates(TEMPLATES)
        self.build('mine', result=[{}, {'play_mode': 'DP BATTLE', 'notes': '1500', 'best_clear': '-'}])
        after = load_templates(self.templates)
        self.assert_kept(before, after)
        self.assertEqual((after['charts']['追加の曲|DP|ANOTHER'], after['charts']['追加の曲|DP BATTLE|ANOTHER']),
                         ([12, 1286], [12, 1500]))
        self.assertEqual((after['modes'][0], list(after['clears'])), (before['modes'][0], list(before['clears'])))

    def test_play_speed_adds_only_missing_digits(self):
        before = load_templates(TEMPLATES)
        self.build('mine', result=[{'play_speed': '0.65'}])
        after = load_templates(self.templates)
        self.assert_kept(before, after)
        self.assertEqual(after['speed_digits'][0], [*before['speed_digits'][0], '6'])

    def test_second_player_select(self):
        before = load_templates(self.templates)
        self.build('second_player', select=[{'side': '2P'}])
        after = load_templates(self.templates)
        self.assert_kept(before['select'], after['select'])
        self.assertIn('追加の曲', after['select']['titles'][0])

    def test_result_only_and_select_only(self):
        before = load_templates(TEMPLATES)
        self.build('result', result=[{}])
        self.build('select', select=[{'title': 'もう1曲'}])
        after = load_templates(self.templates)
        self.assert_kept(before, after)
        self.assertEqual((after['titles'][0][-1], after['select']['titles'][0][-1]), ('追加の曲', 'もう1曲'))

    def test_same_images_change_nothing(self):
        self.build('first', result=[{}], select=[{}])
        saved = self.templates.read_bytes()
        self.assertIn('足した見本: なし', self.build('second', result=[{}], select=[{}]))
        self.assertEqual(self.templates.read_bytes(), saved)

    def test_known_song_gets_a_new_chart_but_keeps_the_old_one(self):
        self.build('first', result=[{}])
        text = self.build('second', result=[{'notes': '1300'}, {'difficulty': 'HYPER', 'level': '10'}])
        charts = load_templates(self.templates)['charts']
        self.assertEqual((charts['追加の曲|DP|ANOTHER'], charts['追加の曲|DP|HYPER']), ([12, 1286], [10, 1286]))
        self.assertIn('登録済みの譜面と違います', text)

    def test_rebuild_replaces_only_what_has_images(self):
        before = load_templates(TEMPLATES)
        self.build('first', result=[{}, {'difficulty': 'HYPER', 'level': '10'}])
        self.build('second', rebuild=True, result=[{'notes': '1300'}])
        after = load_templates(self.templates)
        # 画像のない曲と、画像のない譜面は残る
        self.assertEqual(set(after['titles'][0]), {*before['titles'][0], '追加の曲'})
        self.assertEqual((after['charts']['追加の曲|DP|ANOTHER'], after['charts']['追加の曲|DP|HYPER']),
                         ([12, 1300], [10, 1286]))
        self.assertLessEqual(set(before['levels'][0]), set(after['levels'][0]))
        self.assert_kept(before['select'], after['select'])

    def test_without_bundled_data_everything_is_required(self):
        self.templates.unlink()
        with self.assertRaisesRegex(ValueError, '見本が足りません'):
            self.build('mine', result=[{}])


class Merge(unittest.TestCase):
    def test_existing_values_win(self):
        base = {'words': {'OFF': (2, np.zeros(2))}, 'levels': (['A|1'], np.zeros((1, 2)))}
        extra = {'words': {'OFF': (3, np.ones(2)), 'S-RAN': (4, np.ones(2))},
                 'levels': (['A|1', 'A|2'], np.ones((2, 2))), 'dash': 1}
        out = merge_templates(base, extra)
        self.assertEqual({k: v[0] for k, v in out['words'].items()}, {'OFF': 2, 'S-RAN': 4})
        self.assertEqual((out['levels'][0], out['levels'][1].tolist()), (['A|1', 'A|2'], [[0, 0], [1, 1]]))
        self.assertEqual((out['dash'], list(base['words'])), (1, ['OFF']))

    def test_added_titles_do_not_hide_known_titles(self):
        t = {'titles': (['A'], np.zeros((1, 2))), 'charts': {'A|SP|HYPER': (8, 900)},
             'select': {'titles': (['A'], np.zeros((1, 2)))}}
        add_titles(t, {'titles': (['B'], np.ones((1, 2))), 'charts': {'B|SP|HYPER': (9, 1000)},
                       'select_titles': (['B'], np.ones((1, 2)))})
        self.assertEqual((t['titles'][0], t['select']['titles'][0], len(t['charts'])), (['A', 'B'], ['A', 'B'], 2))


class Similar(unittest.TestCase):
    def test_song_too_similar_to_a_known_one_is_dropped(self):
        layout = {'box': [0, 0, 40, 10], 'margin_min': 0.1}
        rng = np.random.default_rng(0)

        def row(a):
            a = a - a.mean()
            return a / np.linalg.norm(a)
        known, other = row(rng.random(400)), row(rng.random(400))
        near = row(known + other * 0.3)
        kept, dropped = drop_similar((['A'], known[None]), (['A', "A'", 'B'], np.stack([known, near, other])), layout)
        self.assertEqual((kept[0], dropped), (['A', 'B'], [("A'", 'A')]))

    def test_song_with_a_clearly_different_part_is_kept(self):
        layout = {'box': [0, 0, 240, 30], 'margin_min': 0.1}
        a = np.random.default_rng(0).random((30, 240)) * 600
        b = a.copy()
        b[:, :24] = np.random.default_rng(1).random((30, 24)) * 600
        rows = np.stack([(x - x.mean()).ravel() / np.linalg.norm(x - x.mean()) for x in (a, b)])
        self.assertEqual(drop_similar(([], None), (['A', 'B'], rows), layout)[1], [('B', 'A')])
        self.assertEqual(drop_similar(([], None), (['A', 'B'], rows), {**layout, 'distinct_max': 0.65})[1], [])
        same = np.stack([rows[0], rows[0]])
        self.assertEqual(drop_similar(([], None), (['A', 'B'], same), {**layout, 'distinct_max': 0.65})[1], [('B', 'A')])

    def test_bundled_titles_are_distinguishable(self):
        t = load_templates(TEMPLATES)
        for titles, layout in ((t['titles'], load_layout()['chart']['title']),
                               (t['select']['titles'], load_layout('select')['title'])):
            self.assertEqual(drop_similar(([], None), titles, layout)[1], [])


if __name__ == '__main__':
    unittest.main()

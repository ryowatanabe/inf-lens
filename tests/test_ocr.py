"""同梱のOCRモデルのテスト。ゲーム画面の画像は使わない。"""
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_lens.__main__ import SONGS  # noqa: E402
from inf_lens.ocr import PaddleOcr, decode, is_foreign_kanji, trim  # noqa: E402
from inf_lens.songs import load_songs  # noqa: E402


def line(text, x=10, width=500):
    image = np.full((34, width, 3), 40, np.uint8)
    return cv2.putText(image, text, (x, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)


class Ocr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ocr = PaddleOcr()

    def test_characters_match_the_model(self):
        self.assertEqual(self.ocr.session.get_outputs()[0].shape[-1], len(self.ocr.characters))

    def test_text_is_read(self):
        for tight in (False, True):
            self.assertEqual([t.replace(' ', '') for t in self.ocr.read(line('SAMPLE 2026'), tight)], ['SAMPLE2026'])

    def test_blank_image_gives_nothing(self):
        for tight in (False, True):
            self.assertEqual(self.ocr.read(np.full((34, 300, 3), 40, np.uint8), tight), [])


class Parts(unittest.TestCase):
    def test_every_song_can_be_written(self):
        text = ''.join(s['title'] + s['artist'] for s in load_songs(SONGS))
        self.assertEqual({c for c in text if is_foreign_kanji(c)}, set())

    def test_only_kanji_outside_japanese_are_unused(self):
        self.assertEqual([c for c in '縁緣団团檄焱☆Øあ' if is_foreign_kanji(c)], ['緣', '团'])

    def test_decode(self):
        self.assertEqual(decode([0, 1, 1, 0, 1, 2, 2, 0], ['', 'a', 'b']), 'aab')

    def test_trim_keeps_the_text(self):
        image = line('TITLE', x=300)
        columns = np.flatnonzero((image > 200).any((0, 2)))
        out = trim(image)
        self.assertLess(out.shape[1], 120)
        self.assertGreaterEqual(out.shape[1], columns[-1] - columns[0] + 1)
        blank = np.full((34, 300, 3), 40, np.uint8)
        self.assertIs(trim(blank), blank)


if __name__ == '__main__':
    unittest.main()

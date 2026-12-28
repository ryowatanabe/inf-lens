"""未登録の曲を、OCRと曲名マスタで読む部分の評価。

使い方: python experiments/evaluate_ocr.py local/samples data/songs.json

正解の曲をマスタから抜いた場合（CSVにない曲に相当）に、別の曲名を答えないかも確かめる。
"""
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cross_image import cases  # noqa: E402
from inf_lens.matching import white_text  # noqa: E402
from inf_lens.result import load_layout, song_images  # noqa: E402
from inf_lens.samples import load_image, load_labels  # noqa: E402
from inf_lens.songs import SongFinder  # noqa: E402

WORKERS = 8


def read_texts(args):
    from inf_lens.ocr import PaddleOcr
    root, part = args
    cv2.setNumThreads(1)
    layout, ocr = load_layout(), PaddleOcr(threads=1)
    x0, y0, x1, y1 = layout['chart']['roi']
    out = []
    for n, label in list(enumerate(load_labels(root)))[part::WORKERS]:
        frame = load_image(root / label['file'])
        for case, area in cases(frame[y0:y1, x0:x1].copy()).items():
            title, artist = song_images(area, layout)
            out.append((n, case, label['title'], {(k, t): ocr.read(i, t) for t in SongFinder.TIGHT for k, i in (
                ('title', title), ('artist', artist), ('white', white_text(artist)))}))
    return out


class Recorded:
    """読み取り済みの文字を返す、OCRの代わり。マスタを変えて何度も試すため。"""

    def __init__(self, texts):
        self.texts = texts

    def read(self, name, tight):
        return self.texts[name, tight]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    from inf_lens.songs import SongMaster, load_songs
    root, songs = Path(sys.argv[1]), load_songs(Path(sys.argv[2]))
    with ProcessPoolExecutor(WORKERS) as pool:
        texts = [t for part in pool.map(read_texts, [(root, p) for p in range(WORKERS)]) for t in part]
    full = SongMaster(songs)
    without = {t: SongMaster([s for s in songs if s['title'] != t]) for t in {t[2] for t in texts}}
    result, errors = defaultdict(Counter), []
    for n, case, title, read in texts:
        for name, master in (('マスタにある', full), ('マスタから抜く', without[title])):
            song, sure = SongFinder(master, Recorded(read))._read('title', ['artist', 'white'])
            kind = '不明' if song is None else ('正' if song['title'] == title else '誤') + ('・確定' if sure else '・保留')
            result[name, case][kind] += 1
            if kind.startswith('誤') or (case == 'none' and name == 'マスタにある' and kind != '正・確定'):
                errors.append((name, case, title, song and song['title'], kind, read['title', False]))
    for (name, case), c in sorted(result.items(), key=lambda i: i[0][0]):
        print(f'{name} {case:24}', dict(sorted(c.items())))
    for e in errors:
        print('  ', e)


if __name__ == '__main__':
    main()

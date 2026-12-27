"""画面の判定と、位置・倍率のずれの補正を評価する。

使い方: python experiments/evaluate_screen.py local/samples

各画像をずらし・拡大縮小・劣化させてから読み、正解と比べる。
1P側は、本物の画像（読む画像自身は見本から外す）と、2P側の部品を1P側の位置へ移した合成画像で確かめる。
"""
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cross_image import background, jpeg, limited, rescale  # noqa: E402
from inf_lens.reader import ScreenReader  # noqa: E402
from inf_lens.result import build_templates, load_layout  # noqa: E402
from inf_lens.samples import choose_images, load_image, load_labels  # noqa: E402

WORKERS = 4


def move(img, s, dx, dy):
    m = np.array([[s, 0, dx], [0, s, dy]], np.float64)
    return cv2.warpAffine(img, m, (1920, 1080), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)


def to_1p(img):
    """2P側の画像の部品を、1P側の位置へ移す。"""
    out = img.copy()
    out[:, :640] = 0
    out[:, 1366:] = 0
    for x0, y0, x1, y1, shift in ((1366, 326, 1880, 362, -1324), (1366, 400, 1905, 740, -1350),
                                  (1640, 780, 1862, 925, -1349), (1370, 955, 1642, 1016, -1344),
                                  (1662, 965, 1900, 1016, -1350)):
        out[y0:y1, x0 + shift:x1 + shift] = img[y0:y1, x0:x1]
    return out


CASES = {
    'そのまま': lambda i: i,
    'ずれ (+3,-2)': lambda i: move(i, 1, 3, -2),
    'ずれ (-20,+15)': lambda i: move(i, 1, -20, 15),
    'ずれ (+30,-40)': lambda i: move(i, 1, 30, -40),
    'ずれ (+0.5,+0.5)': lambda i: move(i, 1, .5, .5),
    'ずれ (+0.3,-0.4)': lambda i: move(i, 1, .3, -.4),
    '倍率0.99': lambda i: move(i, .99, 8, 5),
    '倍率0.98': lambda i: move(i, .98, 19, 11),
    '倍率1.01': lambda i: move(i, 1.01, -10, -5),
    '1280x720の画像': lambda i: cv2.resize(i, (1280, 720), interpolation=cv2.INTER_AREA),
    '2560x1440の画像': lambda i: cv2.resize(i, (2560, 1440), interpolation=cv2.INTER_CUBIC),
    'ずれ+720p+JPEG50+色範囲': lambda i: limited(jpeg(rescale(move(i, 1, -7, 6), 720), 50)),
    '1P側（合成）': to_1p,
    '1P側（合成）+ずれ (-12,+9)': lambda i: move(to_1p(i), 1, -12, 9),
    '1P側（合成）+720p+JPEG50': lambda i: jpeg(rescale(to_1p(i), 720), 50),
    'ずれ+背景70%': lambda i: move(background(i, 2, .7), 1, 12, 9),
}
# リザルト画面ではないもの（合成）。本物の選曲・プレー画面は、samples に置かれていれば使う
NEGATIVES = {
    '左右反転': lambda i: i[:, ::-1].copy(),
    '大きなずれ (200,120)': lambda i: move(i, 1, 200, 120),
    '右半分なし': lambda i: np.hstack([i[:, :1100], i[:, :820]]),
    '強いぼかし': lambda i: cv2.GaussianBlur(i, (0, 0), 12),
    '真っ黒': lambda i: np.zeros_like(i),
    'ノイズ': lambda i: np.random.default_rng(0).integers(0, 256, i.shape, np.uint8),
}


def compare(label, side, result):
    c = Counter()
    for k, r in result.items():
        got = {'absent': '-', 'not_displayed': ''}.get(r.note, str(r.value))
        if k != 'title':  # 曲名は evaluate_ocr.py などで確かめる
            c['不明' if r.value is None and not r.note else
              ('正' if got == label[k] else '誤') + ('確定' if r.status == 'confirmed' else '保留')] += 1
    if side is not None and side != label['side']:
        c['サイド誤り'] += 1
    return c


def work(args):
    root, part = args
    cv2.setNumThreads(1)
    layout, labels = load_layout(), load_labels(root)

    def samples(rows):
        return [(load_image(root / r['file']), r) for r in rows]
    second = [r for r in labels if r['side'] == '2P']
    first = [r for r in labels if r['side'] == '1P']
    picked = choose_images(second, layout, 0)
    base = samples(second[n] for n in picked)
    reader = ScreenReader(build_templates(base))
    out = []
    for n in [n for n in range(len(second)) if n not in picked][part::WORKERS]:
        img = load_image(root / second[n]['file'])
        for name, f in CASES.items():
            x = f(img)
            t = time.perf_counter()
            r = reader.read(x)
            location, side, result = r.location, r.side, r.values
            t = time.perf_counter() - t
            label = {**second[n], 'side': '1P'} if name.startswith('1P側') else second[n]
            out.append((True, name, location, compare(label, side, result), t))
        for name, f in NEGATIVES.items():
            out.append((False, name, reader.read(f(img)).location, Counter(), 0))
    for label in first[part::WORKERS]:
        own = ScreenReader(build_templates(base + samples(r for r in first if r is not label)))
        for name, f in (('本物の1P側', lambda i: i), ('本物の1P側+ずれ+720p+JPEG50',
                                                  lambda i: jpeg(rescale(move(i, 1, 9, -6), 720), 50))):
            r = own.read(f(load_image(root / label['file'])))
            location, side, result = r.location, r.side, r.values
            out.append((True, name, location, compare(label, side, result), 0))
    others = [p for d in ('select', 'play') for p in sorted((root / d).glob('*.png'))]
    for p in others[part::WORKERS]:
        out.append((False, f'本物の{p.parent.name}画面', reader.read(load_image(p, any_size=True)).location, Counter(), 0))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = [r for part in pool.map(work, [(Path(sys.argv[1]), p) for p in range(WORKERS)]) for r in part]
    for positive in (True, False):
        print('[リザルト画面]' if positive else '\n[リザルト以外]')
        for name in dict.fromkeys(r[1] for r in rows if r[0] == positive):
            g = [r for r in rows if r[1] == name]
            votes = [r[2].votes for r in g]
            print(f'  {name:22} リザルトと判定 {sum(r[2].found for r in g)}/{len(g)}  目印 {min(votes)}〜{max(votes)}',
                  dict(sorted(sum((r[3] for r in g), Counter()).items())) if positive else '')
    print(f'\n1枚あたり {np.median([r[4] for r in rows if r[4]]) * 1000:.0f} ms')


if __name__ == '__main__':
    main()

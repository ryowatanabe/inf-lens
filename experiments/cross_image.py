"""数字の照合方式を、見本とは別のリザルト画像で比べる実験。

使い方: python experiments/cross_image.py local/samples

labels.csv（正解）と result/ の画像を使う。2P側専用。
見本は、0〜9がそろうまで無作為に選んだ画像から取り、その画像は対象から外す。これを5通り試す。
大きい数字の見本は白い「ベストスコア」だけから取り、水色・橙の数字にも同じ見本を使う。
各欄は右詰めの4桁として読み、数字のない桁（空欄と「—」）が数字に見えないかも調べる。
"""
import csv
import sys
from pathlib import Path

import cv2
import numpy as np

from digit_matching_robustness import (LARGE, SEARCH, SMALL, THRESHOLD, background, features,
                                       gamma, jpeg, limited, rescale)

SEEDS = 5
METHODS = ('hamming', 'ncc', 'grad', 'gray', 'gray-grad')
X0, Y0, X1, Y1 = 1512, 504, 1872, 936  # 数字の欄を含む範囲。縮小やJPEGの区切りに合わせる
CELLS = 4
FIELDS = {
    'large': (LARGE, {'best_score': (1681, 553), 'score': (1843, 553), 'target': (1843, 689),
                      'best_miss': (1681, 621), 'miss': (1843, 621)}),
    'small': (SMALL, {'pgreat': (1836, 788), 'great': (1836, 816), 'good': (1836, 844),
                      'bad': (1836, 872), 'poor': (1836, 900)}),
}
TEMPLATE_FIELDS = {'large': ('best_score',), 'small': ('pgreat', 'great', 'good', 'bad', 'poor')}


def cases(im):
    return {
        'none': im, 'range16-235': limited(im),
        'range-expand': np.clip((im.astype(float) - 16) * 255 / 219, 0, 255).astype(np.uint8),
        'gamma0.7': gamma(im, .7), 'gamma1.5': gamma(im, 1.5),
        'jpeg50': jpeg(im, 50), 'jpeg20': jpeg(im, 20),
        '720p': rescale(im, 720 * im.shape[0] // 1080), '480p': rescale(im, 480 * im.shape[0] // 1080),
        'shift2px': np.roll(im, (2, 2), (0, 1)),
        'bg70%': background(im, 2, .7), 'bg90%': background(im, 3, .9),
        '720p+jpeg50+range+bg70': limited(jpeg(rescale(background(im, 4, .7), 720 * im.shape[0] // 1080), 50)),
    }


def windows(feat, x, y, layout, pad):
    """(x, y) の周囲 ±pad px の全切り出しを、行ベクトルにして返す。"""
    h, w = layout['height'], layout['pitch']
    return np.array([feat[y + dy:y + dy + h, x + dx:x + dx + w].ravel()
                     for dy in range(-pad, pad + 1) for dx in range(-pad, pad + 1)], np.float32)


def normalize(rows):
    rows = rows - rows.mean(1, keepdims=True)
    norm = np.linalg.norm(rows, axis=1, keepdims=True)
    return rows / np.maximum(norm, 1e-6)


def cells(kind, label):
    """(欄, 正解の数字または None, 左端x, 上端y)"""
    layout, fields = FIELDS[kind]
    for name, (right, top) in fields.items():
        text = label['best_score' if name == 'target' else name]
        text = '' if text == '-' else text
        for i, ch in enumerate(text.rjust(CELLS)):
            x = right - (CELLS - 1 - i) * layout['pitch'] - layout['pitch'] // 2 - X0
            yield name, None if ch == ' ' else int(ch), x, top - layout['top_margin'] - Y0


def choose(kind, labels, seed):
    """見本に使う (画像番号, x, y) を数字ごとに選ぶ。"""
    found = {}
    for n in np.random.default_rng(seed).permutation(len(labels)):
        for name, d, x, y in cells(kind, labels[n]):
            if name in TEMPLATE_FIELDS[kind] and d is not None:
                found.setdefault(d, (int(n), x, y))
        if len(found) == 10:
            return [found[d] for d in range(10)]
    raise SystemExit(f'{kind}: 0〜9の見本がそろいません')


def load(path):
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None or img.shape != (1080, 1920, 3):
        raise SystemExit(f'1920x1080 の画像ではありません: {path}')
    return img[Y0:Y1, X0:X1]


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    with open(root / 'labels.csv', encoding='utf-8-sig', newline='') as f:
        labels = [r for r in csv.DictReader(f) if r['side'] == '2P']
    images = [load(root / r['file']) for r in labels]
    clean = [features(im) for im in images]

    picks, templates = {}, {}
    for kind, (layout, _) in FIELDS.items():
        for seed in range(SEEDS):
            p = picks[kind, seed] = choose(kind, labels, seed)
            for m in METHODS[1:]:
                templates[kind, m, seed] = normalize(np.concatenate(
                    [windows(clean[n][m], x, y, layout, 0) for n, x, y in p]))
            templates[kind, 'hamming', seed] = np.concatenate(
                [windows(clean[n]['ncc'], x, y, layout, 0) for n, x, y in p]) > THRESHOLD

    rows = []  # kind, case, method, seed, image, field, truth, 1位, 1位の値, 2位との差
    for n, im in enumerate(images):
        for case, img in cases(im).items():
            feats = features(img)
            for kind, (layout, _) in FIELDS.items():
                for name, d, x, y in cells(kind, labels[n]):
                    bits = windows(feats['ncc'], x, y, layout, 0) > THRESHOLD
                    win = {m: normalize(windows(feats[m], x, y, layout, SEARCH)) for m in METHODS[1:]}
                    for seed in range(SEEDS):
                        if any(n == p[0] for p in picks[kind, seed]):
                            continue
                        for m in METHODS:
                            t = templates[kind, m, seed]
                            s = 1 - (t != bits).mean(1) if m == 'hamming' else (win[m] @ t.T).max(0)
                            o = np.argsort(-s)
                            rows.append((kind, case, m, seed, n, name, d, int(o[0]), float(s[o[0]]),
                                         float(s[o[0]] - s[o[1]])))
    report(rows, len(labels))


def report(rows, count):
    case_names = list(dict.fromkeys(r[1] for r in rows))
    for kind in FIELDS:
        sub = [r for r in rows if r[0] == kind]
        digits = sum(r[1] == 'none' and r[2] == 'gray' and r[6] is not None for r in sub)
        print(f'\n[{kind}] 画像{count}枚、見本の選び方{SEEDS}通り、数字のべ{digits}桁')
        print('  誤り = 数字を別の数字と読んだ数 / 差 = 正解と2位の差の最小値')
        print('  数字 = 正しく読めた桁の1位の値の最小値 / 空欄 = 数字のない桁の1位の値の最大値')
        for m in METHODS:
            print(f'  {m}\n    {"case":24}{"誤り":>6}{"差":>8}{"数字":>8}{"空欄":>8}')
            for case in case_names:
                g = [r for r in sub if r[1] == case and r[2] == m]
                ok = [r for r in g if r[6] is not None and r[6] == r[7]]
                wrong = sum(r[6] is not None and r[6] != r[7] for r in g)
                blank = max(r[8] for r in g if r[6] is None)
                print(f'    {case:24}{wrong:>8}{min(r[9] for r in ok):>10.3f}'
                      f'{min(r[8] for r in ok):>10.3f}{blank:>10.3f}')


if __name__ == '__main__':
    main()

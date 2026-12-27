"""数字の照合方式を、劣化を加えたリザルト画像1枚 (1920x1080) で比べる実験。

使い方: python experiments/digit_matching_robustness.py local/result_sample.png

実験A: スコア欄の大きい数字。見本と対象が重なる（元画像では必ず有利になる）。
実験B: 小さい数字。見本はランキング欄から0〜9を1つずつ取り、
       見本に使っていない数字（ランキング欄の残りと判定数欄）だけを対象にする。

exact/hamming/ncc/grad は明るさをRGBの最大値で取り、gray/gray-grad は輝度で取る。
最大値だと色付きの縁取りが文字と同じ明るさになり、文字色が違う見本と合いにくい。
どちらも同じ1枚の画像の中での比較なので、実際の認識率を示すものではない。
座標と正解値は、手元の result_sample.png（2P側、DP）専用。
"""
import sys

import cv2
import numpy as np

METHODS = ('exact', 'hamming', 'ncc', 'grad', 'gray', 'gray-grad')
THRESHOLD = 215  # 二値化のしきい値
SEARCH = 2       # NCCで位置ずれを許す幅 (px)

# 欄: (右端の桁の中心x, 数字の上端y, 正解)。桁は右詰めで等間隔。
LARGE = {'pitch': 36, 'height': 28, 'top_margin': 4, 'fields': {
    'best': (1681, 553, '2113'),
    'now': (1843, 553, '2096'),
    'target': (1843, 689, '2113'),
}}
SMALL = {'pitch': 28, 'height': 21, 'top_margin': 3, 'fields': {
    'rank1': (383, 290, '2198'),
    'rank2': (383, 396, '2113'),
    'rank3': (383, 502, '2105'),
    'rank4': (383, 608, '2066'),
    'rank5': (383, 714, '1937'),
    'rank6': (383, 820, '1794'),
    'pgreat': (1836, 788, '912'),
    'great': (1836, 816, '272'),
    'good': (1836, 844, '92'),
    'bad': (1836, 872, '5'),
    'poor': (1836, 900, '14'),
}}


def value(img):
    return img.max(2)


def luma(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def features(img):
    v, y = value(img), luma(img)
    return {'ncc': v, 'grad': edges(v), 'gray': y, 'gray-grad': edges(y)}


def edges(gray):
    g = cv2.GaussianBlur(gray.astype(np.float32), (3, 3), 0)
    return cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))


def ncc(area, template):
    return float(cv2.matchTemplate(area.astype(np.float32), template.astype(np.float32),
                                   cv2.TM_CCOEFF_NORMED).max())


def digits(layout):
    """(正解, 左端x, 上端y) を欄の順、左の桁から順に返す。"""
    out = []
    for right, top, text in layout['fields'].values():
        for i, ch in enumerate(text):
            cx = right - (len(text) - 1 - i) * layout['pitch']
            out.append((ch, cx - layout['pitch'] // 2, top - layout['top_margin']))
    return out


def crop(gray, x, y, layout, pad=0):
    return gray[y - pad:y + layout['height'] + pad, x - pad:x + layout['pitch'] + pad]


def evaluate(img, layout, targets, templates):
    feats = features(img)
    result = {m: [0, 9.0] for m in METHODS}  # 正解数, 正解と次点の差の最小値
    for ch, x, y in targets:
        bits = crop(feats['ncc'], x, y, layout) > THRESHOLD
        binary = {k: t > THRESHOLD for k, t in templates['ncc'].items()}
        exact = [k for k, t in binary.items() if np.array_equal(t, bits)]
        result['exact'][0] += exact == [ch]
        scores = {'hamming': {k: 1 - np.mean(t != bits) for k, t in binary.items()}}
        for m, f in feats.items():
            area = crop(f, x, y, layout, SEARCH)
            scores[m] = {k: ncc(area, t) for k, t in templates[m].items()}
        for m, s in scores.items():
            margin = s[ch] - max(q for k, q in s.items() if k != ch)
            result[m][0] += margin > 0
            result[m][1] = min(result[m][1], margin)
    return result


def jpeg(img, q):
    return cv2.imdecode(cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])[1], cv2.IMREAD_COLOR)


def rescale(img, height):
    h, w = img.shape[:2]
    small = cv2.resize(img, (round(w * height / h), height), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)


def background(img, seed, alpha):
    """明るい部分（文字）を残し、それ以外にランダムな模様を混ぜる。"""
    h, w = img.shape[:2]
    noise = np.random.default_rng(seed).integers(0, 256, (34, 60, 3), dtype=np.uint8)
    noise = cv2.resize(noise, (w, h), interpolation=cv2.INTER_CUBIC)
    text = cv2.dilate((value(img) > 200).astype(np.uint8), np.ones((3, 3)))[..., None]
    return np.where(text > 0, img, (img * (1 - alpha) + noise * alpha).astype(np.uint8))


def gamma(img, g):
    return cv2.LUT(img, (255 * (np.arange(256) / 255) ** g).astype(np.uint8))


def limited(img):
    return (16 + img * (219 / 255)).astype(np.uint8)


def cases(im):
    return {
        'none': im,
        '+1': cv2.add(im, (1, 1, 1, 0)),
        'range16-235': limited(im),
        'range-expand': np.clip((im.astype(float) - 16) * 255 / 219, 0, 255).astype(np.uint8),
        'gamma0.7': gamma(im, .7),
        'gamma1.5': gamma(im, 1.5),
        'jpeg95': jpeg(im, 95),
        'jpeg50': jpeg(im, 50),
        'jpeg20': jpeg(im, 20),
        '720p': rescale(im, 720),
        '480p': rescale(im, 480),
        'shift1px': np.roll(im, 1, 1),
        'shift2px': np.roll(im, (2, 2), (0, 1)),
        'bg40%': background(im, 1, .4),
        'bg70%': background(im, 2, .7),
        'bg90%': background(im, 3, .9),
        '720p+jpeg50+range+bg70': limited(jpeg(rescale(background(im, 4, .7), 720), 50)),
    }


def run(title, im, images, layout, holdout):
    all_digits = digits(layout)
    first = {}
    for d in all_digits:
        first.setdefault(d[0], d)
    targets = [d for d in all_digits if not (holdout and d in first.values())]
    templates = {m: {k: crop(f, x, y, layout) for k, (_, x, y) in first.items()}
                 for m, f in features(im).items()}
    n = len(targets)
    print(f"\n{title}\n見本: {''.join(sorted(first))} / 対象: {n}桁 ({''.join(sorted(t[0] for t in targets))})")
    print(f"{'case':24}" + ''.join(f'{m:>16}' for m in METHODS))
    for name, img in images.items():
        r = evaluate(img, layout, targets, templates)
        print(f'{name:24}' + ''.join(
            f'{r[m][0]:>8}/{n}' + (' ' * 7 if m == 'exact' else f'{r[m][1]:+7.3f}') for m in METHODS))


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    im = cv2.imdecode(np.fromfile(sys.argv[1], dtype=np.uint8), cv2.IMREAD_COLOR)  # 日本語パス対応
    if im is None or im.shape != (1080, 1920, 3):
        sys.exit('1920x1080 の result_sample.png を指定してください')
    images = cases(im)
    run('実験A: スコア欄（見本と対象が重なる）', im, images, LARGE, holdout=False)
    run('実験B: 小さい数字（見本に使っていない数字だけ）', im, images, SMALL, holdout=True)


if __name__ == '__main__':
    main()

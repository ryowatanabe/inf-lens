"""選曲画面の読み取りを評価する。

使い方: python experiments/evaluate_select.py local/samples

画像を4組に分け、見本を作る画像と読む画像が重ならないようにして、劣化条件ごとに読む。
"""
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cross_image import jpeg, limited, rescale  # noqa: E402
from inf_lens.__main__ import song_finder  # noqa: E402
from inf_lens.reader import ScreenReader  # noqa: E402
from inf_lens.result import build_templates, load_layout, load_select_layouts  # noqa: E402
from inf_lens.samples import choose_images, load_image, load_labels  # noqa: E402
from inf_lens.select import build_select_templates  # noqa: E402

GROUPS = 4


def move(img, s, dx, dy):
    m = np.array([[s, 0, dx], [0, s, dy]], np.float64)
    return cv2.warpAffine(img, m, (1920, 1080), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)


CASES = {
    '元画像': lambda i: i,
    'ずれ (-20,+15)': lambda i: move(i, 1, -20, 15),
    'ずれ (+0.5,+0.5)': lambda i: move(i, 1, .5, .5),
    '倍率0.98': lambda i: move(i, .98, 19, 11),
    '1280x720の画像': lambda i: cv2.resize(i, (1280, 720), interpolation=cv2.INTER_AREA),
    'JPEG50': lambda i: jpeg(i, 50),
    '色範囲': limited,
    '720p+JPEG50+色範囲': lambda i: limited(jpeg(rescale(i, 720), 50)),
}


def work(args):
    root, group = args
    cv2.setNumThreads(1)
    labels, layout = load_labels(root, 'select_labels.csv'), load_layout()
    results = load_labels(root)
    templates = build_templates([(load_image(root / results[n]['file']), results[n])
                                 for n in choose_images(results, layout)])
    # 枚数の少ないフォルダの画像が、1つの組に偏らないように並べる
    order = np.array(sorted(np.random.default_rng(0).permutation(len(labels)), key=lambda n: labels[n]['title'] != ''))
    mine = set(order[group::GROUPS].tolist())
    templates['select'] = build_select_templates(
        ((load_image(root / r['file']), r) for n, r in enumerate(labels) if n not in mine), load_select_layouts())
    known = {(k, r[k]) for n, r in enumerate(labels) if n not in mine for k in r}
    reader = ScreenReader(templates, song_finder())
    out = []
    for n in sorted(mine):
        label, img = labels[n], load_image(root / labels[n]['file'])
        truth = {'item': 'song' if label['title'] else 'folder', **label}
        for case, f in CASES.items():
            r = reader.read(f(img))
            out.append((case, '画面', '正' if (r.kind, r.side) == ('select', label['side']) else '誤', n, ''))
            for k, v in r.values.items():
                got = '-' if v.note == 'absent' else str(v.value)
                state = '不明' if got == 'None' else ('正' if got == truth[k] else '誤') + \
                    ('確定' if v.status == 'confirmed' else '保留')
                if state == '不明' and k in ('difficulty', 'best_clear') and (k, truth[k]) not in known:
                    state = '見本なし'
                out.append((case, k, state, n, f'{truth[k]} -> {got}'))
    if group == 0:  # リザルトとプレー画面を選曲画面とみなさないか
        for p in [root / r['file'] for r in results[::4]] + sorted((root / 'play').glob('*.png')):
            r = reader.read(load_image(p, any_size=True))
            out.append(('選曲以外', p.parent.name, r.kind or '該当なし', 0, ''))
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with ProcessPoolExecutor(GROUPS) as pool:
        rows = [r for part in pool.map(work, [(Path(sys.argv[1]), g) for g in range(GROUPS)]) for r in part]
    for case in dict.fromkeys(r[0] for r in rows):
        print(f'[{case}]')
        for name in dict.fromkeys(r[1] for r in rows if r[0] == case):
            print(f'  {name:11}', dict(Counter(r[2] for r in rows if r[:2] == (case, name))))
    wrong = [r for r in rows if r[2].startswith('誤')]
    print(f'\n[誤り] {len(wrong)}件', *wrong, sep='\n  ')
    print('[元画像で読めなかったもの]', *sorted({r[1:] for r in rows if r[0] == '元画像' and r[2] in ('不明', '見本なし')}), sep='\n  ')


if __name__ == '__main__':
    main()

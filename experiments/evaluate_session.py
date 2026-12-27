"""連続した画面から確定した値が、正解と合うかを評価する。

使い方: python experiments/evaluate_session.py local/samples

各画像を、少しずつ違う劣化を加えながら2秒分（0.2秒ごとに10枚）見せる。
"""
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inf_lens.__main__ import TEMPLATES, song_finder  # noqa: E402
from inf_lens.reader import Screen, ScreenReader  # noqa: E402
from inf_lens.result import load_templates  # noqa: E402
from inf_lens.samples import load_image, load_labels  # noqa: E402
from inf_lens.screen import Location  # noqa: E402
from inf_lens.session import Session  # noqa: E402

WORKERS = 4


def noisy(img, n):
    rng = np.random.default_rng(n)
    out = cv2.convertScaleAbs(img, alpha=1 + 0.02 * (n % 3 - 1), beta=n % 4)
    noise = rng.normal(0, 3, (270, 480, 3))
    return np.clip(out + cv2.resize(noise, (img.shape[1], img.shape[0])), 0, 255).astype(np.uint8)


def work(args):
    root, part = args
    cv2.setNumThreads(1)
    labels = (load_labels(root) + load_labels(root, 'select_labels.csv'))[part::WORKERS]
    reader, session = ScreenReader(load_templates(TEMPLATES), song_finder()), Session()
    now, out = 0.0, []
    for label in labels:
        img = load_image(root / label['file'])
        for n in range(10):
            screen = session.update(reader.read(noisy(img, n)), now)
            now += 0.2
        for k, v in screen.values.items():
            if k == 'item':
                continue
            got = {'absent': '-', 'not_displayed': ''}.get(v.note, str(v.value))
            state = '不明' if v.value is None and not v.note else ('正' if got == label[k] else '誤') + \
                {'confirmed': '確定', 'pending': '保留', 'unknown': '（表示なし）'}[v.status]
            out.append((screen.kind, k, state, label['file'][-12:-4], f'{label[k]} -> {got}'))
        if screen.kind == 'result':  # 選曲画面は、間を空けずに次の曲へ移る
            for _ in range(5):
                session.update(Screen(Location(False)), now)
                now += 0.2
    return out


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with ProcessPoolExecutor(WORKERS) as pool:
        rows = [r for part in pool.map(work, [(Path(sys.argv[1]), p) for p in range(WORKERS)]) for r in part]
    for kind, name in dict.fromkeys(r[:2] for r in rows):
        print(f'{kind:7}{name:12}', dict(Counter(r[2] for r in rows if r[:2] == (kind, name))))
    print('\n[確定しなかったもの、誤り]')
    for r in rows:
        if r[2] not in ('正確定', '正（表示なし）'):
            print('  ', *r)


if __name__ == '__main__':
    main()

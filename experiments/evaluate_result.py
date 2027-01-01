"""inf_lens のリザルト読み取りを、見本に使っていない画像で評価する。

使い方: python experiments/evaluate_result.py local/samples

見本を取る画像の選び方を3通り試し、それぞれ残りの画像を劣化条件ごとに読む。
2P側の画像だけを使う。1P側は evaluate_screen.py で確かめる。
曲名は、読む画像自身を登録から外す。同じ曲の別の画像がなければ「未登録の曲」として扱い、
別の曲名を答えないかを確かめる。
"""
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cross_image import cases  # noqa: E402
from inf_lens.result import (ResultReader, build_templates, load_layout,  # noqa: E402
                             register_titles, roi_edges)
from inf_lens.samples import as_label, choose_images, load_image, load_labels  # noqa: E402

SEEDS = 3


def evaluate(args):
    root, seed = args
    cv2.setNumThreads(1)
    layout = load_layout()
    labels = [r for r in load_labels(root) if r['side'] == '2P']
    picked = choose_images(labels, layout, seed)
    reader = ResultReader(build_templates([(load_image(root / labels[n]['file']), labels[n]) for n in picked]))
    rois = [layout['roi'], layout['chart']['roi']]
    images = [load_image(root / r['file']) for r in labels]
    outcome, cells, errors = defaultdict(Counter), defaultdict(list), []
    for n, label in enumerate(labels):
        if n in picked:
            continue
        frame = images[n].copy()
        # 同じプレーを別々に保存した画像も、登録から外す
        others = [(im, r) for im, r in zip(images, labels)
                  if (r['title'], r['score'], r['pgreat']) != (label['title'], label['score'], label['pgreat'])]
        register_titles(reader.templates, others, layout)
        known = any(r['title'] == label['title'] for _, r in others)
        degraded = [cases(frame[y0:y1, x0:x1].copy()) for x0, y0, x1, y1 in rois]
        for case in degraded[0]:
            for (x0, y0, x1, y1), images_by_case in zip(rois, degraded):
                frame[y0:y1, x0:x1] = images_by_case[case]
            for name, r in reader.read(frame).items():
                truth = label[name]
                if name == 'title':
                    name = 'title(登録)' if known else 'title(未登録)'
                    if not known:
                        outcome[name, case]['unknown' if r.value is None else f'WRONG({r.status})'] += 1
                        if r.value is not None:
                            errors.append((seed, n, case, name, truth, r))
                        continue
                if name in ('option', 'play_speed') and truth == '':
                    ok = r.note == 'not_displayed'
                    kind = 'not_displayed' if ok else ('unknown' if r.value is None else 'WRONG')
                elif truth == '-':
                    kind = 'absent' if r.note == 'absent' else ('unknown' if r.value is None else 'WRONG')
                elif r.value is None:
                    kind = 'unknown' if not r.note else 'WRONG'
                elif as_label(name, r) == truth:
                    kind = r.status
                else:
                    kind = f'WRONG({r.status})'
                outcome[name, case][kind] += 1
                if kind.startswith('WRONG'):
                    errors.append((seed, n, case, name, truth, r))
            edges = roi_edges(frame, layout)
            for name, spec in layout['fields'].items():
                text = '' if label[name] == '-' else label[name]
                for i, ch in enumerate(text.rjust(spec['cells'])):
                    s = reader.cell_scores(edges, name, i)
                    if ch == ' ':
                        cells[name, case].append((None, float(s.max())))
                    else:
                        others = np.delete(s, int(ch)).max()
                        cells[name, case].append((float(s[int(ch)]), float(s[int(ch)] - others)))
                if 'dash' in spec:
                    cells[f'dash:{label[name] == "-"}', case].append((float(reader.dash_score(edges, name)),))
            cells[f'label:{bool(label["option"])}', case].append((reader.label_score(edges),))
    return picked, dict(outcome), dict(cells), errors


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    root = Path(sys.argv[1])
    outcome, cells, errors = defaultdict(Counter), defaultdict(list), []
    with ProcessPoolExecutor(SEEDS) as pool:
        for picked, o, c, e in pool.map(evaluate, [(root, s) for s in range(SEEDS)]):
            print('見本に使った画像:', len(picked), sorted(picked))
            for k, v in o.items():
                outcome[k] += v
            for k, v in c.items():
                cells[k] += v
            errors += e
    names = list(dict.fromkeys(k[0] for k in outcome))
    all_cases = list(dict.fromkeys(k[1] for k in outcome))
    for title, use in (('元画像', ['none']), ('全条件の合計', all_cases)):
        print(f'\n[{title}]')
        for name in names:
            total = sum((outcome[name, c] for c in use), Counter())
            print(f'  {name:12}', dict(sorted(total.items())))
    print('\n[条件ごと、全項目]')
    for case in all_cases:
        print(f'  {case:24}', dict(sorted(sum((outcome[n, case] for n in names), Counter()).items())))
    print('\n[一致度] 数字の最小 / 正解と2位の差の最小 / 空欄の最大（全条件、かっこ内は元画像）')
    for name in dict.fromkeys(k[0] for k in cells):
        def stats(use):
            v = [x for c in use for x in cells[name, c]]
            if len(v[0]) == 1:
                return f'{min(x[0] for x in v):.3f}〜{max(x[0] for x in v):.3f}'
            d, b = [x for x in v if x[0] is not None], [x[1] for x in v if x[0] is None]
            return f'{min(x[0] for x in d):.3f} / {min(x[1] for x in d):+.3f} / {max(b):.3f}' if b else str(min(d))
        print(f'  {name:12} {stats(all_cases)}  ({stats(["none"])})')
    print(f'\n[誤り] {len(errors)}件')
    for e in errors[:20]:
        print('  ', e)


if __name__ == '__main__':
    main()

"""同梱の見本 (data/templates.npz) の更新。

今ある見本は変えず、足りないものだけを足す。画像は公開しないので、ほかの開発者が足した見本は作り直せないため。
"""
from pathlib import Path

import numpy as np

from .matching import cut_like, least_similar, match
from .reader import ScreenReader
from .reading import CONFIRMED
from .result import (add_titles, build_templates, load_layout, load_select_layouts, load_templates, merge_templates,
                     pick_titles, register_titles, save_templates, split_titles)
from .samples import choose_images, load_image, load_labels
from .select import build_select_templates


def build(root, templates_path, song_finder, rebuild=False):
    """root の画像と正解から見本を足す。rebuild: 画像のあるものは作り直し、画像のないものだけを残す。"""
    root, layout = Path(root), load_layout()
    labels, select = load_labels(root), load_labels(root, 'select_labels.csv')
    if not labels and not select:
        raise ValueError(f'正解のCSVがありません: {root}')

    def samples(rows):
        return ((load_image(root / r['file']), r) for r in rows)
    old = load_templates(templates_path) if templates_path.exists() else {}
    new = build_templates(samples([labels[n] for n in choose_images(labels, layout)]), partial=bool(old))
    register_titles(new, samples(labels), layout)
    if select:
        new['select'] = build_select_templates(samples(select), load_select_layouts(), partial='select' in old)
    titles = split_titles(new)  # 画像のある全曲
    old_titles = split_titles(old) if old else {'titles': ([], None), 'charts': {}}
    if rebuild:
        templates = merge_templates(new, old)
        base = pick_titles(old_titles, *(set(_names(old_titles, k)) - set(_names(titles, k)) for k in SCREENS))
        kept = added_names(new, templates) + added_names({}, {k: base[k] for k in SCREENS if k in base})
        print(f'画像がないので、そのまま残した見本: {_join(kept)}')
    else:
        templates, base = merge_templates(old, new), old_titles
    add_titles(templates, base)

    # 同梱するのは、OCRでは確定できない曲の画像だけ
    reader = ScreenReader(templates, song_finder)
    wanted = []
    for key, rows in zip(SCREENS, (labels, select)):
        known = set(_names(base, key))
        # 登録済みの曲も、足りない譜面を足すために含める
        wanted.append(known | hard_titles(reader, samples([r for r in rows if r['title'] not in known])))
    picked = pick_titles(titles, *wanted)
    for key, box in zip(SCREENS, (layout['chart']['title'], load_layout('select')['title'])):
        if key in picked:
            picked[key], similar = drop_similar(base.get(key, ([], None)), picked[key], box)
            for name, other in similar:
                print(f'注意: 「{name}」は「{other}」と見分けにくいので、同梱しません ({key})')
    for chart, value in titles['charts'].items():
        if list(base['charts'].get(chart, value)) != list(value):
            print(f'注意: 登録済みの譜面と違います。登録済みの値を残します: {chart} '
                  f'登録済み {list(base["charts"][chart])}、今回 {list(value)}')
    add_titles(templates, picked)
    # ほかの人が足した別の難易度の譜面は、作り直すときも残す
    names = set(_names(templates, 'titles'))
    templates['charts'] = {k: v for k, v in {**old_titles['charts'], **templates['charts']}.items()
                           if k.rsplit('|', 2)[0] in names}

    before = load_templates(templates_path) if old else {}
    templates_path.parent.mkdir(parents=True, exist_ok=True)
    save_templates(templates_path, templates)
    print(f'足した見本: {_join(added_names(before, templates))}')
    print(f'同梱する見本: {templates_path}')


SCREENS = ('titles', 'select_titles')  # split_titles での、リザルトと選曲画面の曲名の画像


def _names(titles, key):
    return titles[key][0] if key in titles else []


def _join(names):
    return '、'.join(names) or 'なし'


def hard_titles(reader, samples):
    """今の見本では、曲名を正しく確定できない曲。samples は (画像, 正解) の並び。"""
    out = set()
    for frame, label in samples:
        title = reader.read(frame).values.get('title')
        if label['title'] and (title is None or title.status != CONFIRMED or title.value != label['title']):
            out.add(label['title'])
    return out


def drop_similar(base, extra, layout):
    """extra から、登録済みの曲と見分けにくい曲を除く。(残したもの, [(除いた曲, 似た曲)]) を返す。

    よく似た曲名を足すと、2位との差が足りなくなり、今まで読めていた曲が不明になるため。
    画像が劣化しても差が残るように、照合で必要な差の1.5倍を求める
    （見分けられている曲のうち、最も似ているのは選曲画面の「冥」と「禊」で、一致度0.82。必要な差は0.1）。
    layout に distinct_max があれば、全体が似ていても、最も似ていない範囲の一致度がそれ以下の曲は、別の曲と見分けられる
    とみなす（選曲画面の照合だけが、この範囲も使って次点を外す。照合での合格は part_min 以上なので、余裕を持たせる）。
    """
    w, h = layout['box'][2:]
    known = dict(zip(base[0], base[1])) if base[0] else {}
    kept, dropped = [], []
    for i, name in enumerate(extra[0]):
        if name in known:
            kept.append(i)
            continue
        if known:
            area = np.pad(extra[1][i].reshape(h, w), 2, mode='edge')
            scores = match(area, 2, 2, w, h, np.stack(list(known.values())))[0]
            similar = [i for i in np.argsort(-scores) if scores[i] > 1 - 1.5 * layout['margin_min']]
            if 'distinct_max' in layout:
                rows = list(known.values())
                similar = [i for i in similar if least_similar(
                    rows[i], cut_like(area, 2, 2, w, h, rows[i]), h) > layout['distinct_max']]
            if similar:
                dropped.append((name, list(known)[similar[0]]))
                continue
        known[name] = extra[1][i]
        kept.append(i)
    return ([extra[0][i] for i in kept], extra[1][kept]) if kept else ([], None), dropped


def added_names(before, after, prefix=''):
    """before になく after にある見本の名前。"""
    out = []
    for key, value in after.items():
        if isinstance(value, dict):
            out += added_names(before.get(key, {}), value, f'{prefix}{key}/')
        elif isinstance(value, (list, tuple)) and isinstance(value[0], list) and all(
                isinstance(n, str) for n in value[0]):
            known = before[key][0] if key in before else []
            out += [f'{prefix}{key}/{n}' for n in value[0] if n not in known]
        elif key not in before:
            out.append(prefix + key)
    return out

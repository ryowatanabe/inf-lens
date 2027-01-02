"""リザルト画面の「PLAY SPEED」（曲の速度を変えてプレーしたときだけ出る）の読み取り。

数字の形は判定数などと違うので、専用の見本を使う。見本のない数字は、似た数字と答えずに不明にする。
その境目が min。見本のある数字は元画像で0.98以上、見本どうしでは最も似た 3 と 8 でも0.85しかない。
"""
import numpy as np

from .matching import edge_image, match, template
from .reading import PENDING, Reading


def _edges(frame, spec):
    x0, y0, x1, y1 = spec['roi']
    return edge_image(frame[y0:y1, x0:x1])


def _match(edges, spec, x, y, size, rows):
    return match(edges, x - spec['roi'][0], y - spec['roi'][1], *size, rows)[0]


def read_speed(frame, templates, layout):
    """表示がなければ not_displayed、あるのに読めなければ不明。"""
    spec = layout['play_speed']
    (_, labels), (names, digits) = templates.get('speed_labels', ([], None)), templates.get('speed_digits', ([], None))
    if labels is None or digits is None:
        return Reading()
    edges, d = _edges(frame, spec), spec['digits']
    shown = _match(edges, spec, *spec['label'][:2], spec['label'][2:], labels).max()
    if shown < spec['label_absent_max']:
        return Reading(note='not_displayed')
    if shown < spec['label_min']:
        return Reading()
    text = ''
    for x in d['left']:
        scores = _match(edges, spec, x, d['top'], d['size'], digits)
        order = np.argsort(-scores)
        if scores[order[0]] < d['min'] or scores[order[0]] - scores[order[1]] < d['margin_min']:
            return Reading()
        text += names[order[0]]
    (low, high), value = spec['range'], int(text)
    if not low <= value <= high or value % spec['step']:
        return Reading()  # ゲームで選べない倍率。どれかの数字を読み違えている
    return Reading(value / 100, PENDING)


def speed_names(label):
    """この画像から作れる見本の名前。label は labels.csv の1行。"""
    text = label.get('play_speed') or ''
    return {('play_speed', ch) for ch in text if ch.isdigit()} | ({('play_speed', 'label')} if text else set())


def add_speed_templates(out, frame, label, layout):
    """out の speed_labels と speed_digits に、ない見本だけを足す。"""
    if not label.get('play_speed'):
        return
    spec = layout['play_speed']
    d, edges, (x0, y0) = spec['digits'], _edges(frame, spec), spec['roi'][:2]
    x, y, w, h = spec['label']
    # 板が青いものと灰色のものがあり、文字の大きさが違う
    plate = frame[y:y + h, x:x + w].reshape(-1, 3).astype(int)
    color = 'blue' if np.median(plate.max(1) - plate.min(1)) > spec['blue_min'] else 'gray'
    out['speed_labels'].setdefault(color, template(edges, x - x0, y - y0, w, h))
    for left, ch in zip(d['left'], label['play_speed'].replace('.', ''), strict=True):
        out['speed_digits'].setdefault(ch, template(edges, left - x0, d['top'] - y0, *d['size']))

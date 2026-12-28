"""CLEAR TYPE（自己ベストと今回）の読み取りと見本の作成。"""
import cv2
import numpy as np

from .chart import DP_BATTLE, hue_distance, text_mask
from .matching import match, template

NO_PLAY, FAILED, FULL_COMBO = 'NO PLAY', 'FAILED', 'F-COMBO'
# 灰色の文字と、点滅して色が変わる文字は、色を手がかりにしない
WITHOUT_COLOR = {NO_PLAY, FULL_COMBO}


def _box(layout, name):
    c = layout['clear']
    return c['left'][name] - layout['roi'][0], c['top'] - layout['roi'][1], *c['size']


def _hue(bgr, x, y, w, h):
    area = cv2.cvtColor(bgr[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)
    mask = text_mask(area)
    return float(np.median(area[..., 0][mask])) if mask.sum() >= 100 else None


def clear_scores(edges, templates, layout, name):
    words = list(templates['clears'])
    rows = np.stack([templates['clears'][w][0] for w in words])
    s = match(edges, *_box(layout, name), rows)[0]
    return sorted(zip(words, map(float, s)), key=lambda i: -i[1])


def read_clear(bgr, edges, templates, layout, name):
    """(CLEAR TYPE, 文字色が合うか) を返す。色を手がかりにしない種類では、後者は None。"""
    c = layout['clear']
    found = clear_scores(edges, templates, layout, name)
    if found[0][1] < c['min'] or found[0][1] - found[1][1] < c['margin_min']:
        return None, None
    word = found[0][0]
    if word in WITHOUT_COLOR:
        return word, None
    hue = _hue(bgr, *_box(layout, name))
    return word, hue is not None and hue_distance(hue, templates['clears'][word][1]) <= c['hue_max']


def add_clear_templates(out, bgr, edges, label, layout):
    for name in layout['clear']['left']:
        if label[name] not in out and label[name] != '-':
            x, y, w, h = _box(layout, name)
            hue = None if label[name] in WITHOUT_COLOR else _hue(bgr, x, y, w, h)
            out[label[name]] = (template(edges, x, y, w, h), hue)


def check_clears(readings):
    """ほかの項目と矛盾しないかを調べ、F-COMBOとNO PLAYはそれを確定の根拠にする。"""
    now, best = readings['clear'], readings['best_clear']
    breaks, score = readings['combo_break'], readings['best_score']
    if now.value is not None:
        if breaks.value is not None:
            if now.value == FULL_COMBO and breaks.value == 0:
                now.checks.append('no_break')
                breaks.checks.append('no_break')
            elif now.value == FULL_COMBO or (breaks.value == 0 and now.value != FAILED):
                now.failed.append('no_break')
                breaks.failed.append('no_break')
        # DP BATTLE では、完走してもミスカウントが「—」になる
        battle = 'play_mode' in readings and readings['play_mode'].value == DP_BATTLE
        if readings['miss'].note == 'absent' and now.value != FAILED and not battle:
            now.failed.append('stopped')
    # 段位認定・段位ゲージでのプレーや、公式CSVから取り込んだスコアは、点数があってもNO PLAYと表示される
    if best.value == NO_PLAY and score.value == 0 and readings['best_miss'].note == 'absent':
        best.checks.append('no_play')

"""画面の判定と、位置・倍率のずれの補正。

動かない見出し（目印）を広めに探し、同じずれ方で見つかった数が足りれば、その画面とみなす。
背景が透ける場所や、設定で変わる表示は目印にしない。
"""
from dataclasses import dataclass
from itertools import combinations

import cv2
import numpy as np

from .matching import edge_image, normalize, template


@dataclass
class Location:
    """本来の座標 (x, y) は、画像の中では (scale*x + dx, scale*y + dy) にある。"""
    found: bool
    votes: int = 0
    scale: float = 1.0
    dx: float = 0.0
    dy: float = 0.0


def add_anchor_templates(out, frame, layout):
    for name, (x, y, w, h) in layout['screen_check']['anchors'].items():
        if name in out:
            continue
        # 切り出しの端でも輪郭が変わらないように、少し広く取ってから作る
        out[name] = template(edge_image(frame[y - 4:y + h + 4, x - 4:x + w + 4]), 4, 4, w, h).reshape(h, w)


def fit_frame(frame, layout):
    """大きさの違う画像を、基準の大きさに直す。縦横比が違えば None。"""
    w, h = layout['frame']
    fh, fw = frame.shape[:2]
    if (fw, fh) == (w, h):
        return frame
    if abs(fw / fh - w / h) > 0.01:
        return None
    return cv2.resize(frame, (w, h), interpolation=cv2.INTER_AREA if fw > w else cv2.INTER_CUBIC)


def locate(frame, templates, layout):
    c = layout['screen_check']
    points = []
    for name, (x, y, w, h) in c['anchors'].items():
        hit = _search(frame, x, y, w, h, templates['anchors'][name], c['search'], c['score_min'])
        if hit is not None:
            cx, cy = x + w / 2, y + h / 2
            points.append((cx, cy, cx + hit[0], cy + hit[1]))
    if len(points) < c['votes_min']:
        return Location(False, len(points))
    points = np.array(points)
    best = max(_models(points, c['scale_range']), key=lambda m: _inliers(points, m, c['tolerance']).sum())
    ok = _inliers(points, best, c['tolerance'])
    if ok.sum() < c['votes_min']:
        return Location(False, int(ok.sum()))
    scale, dx, dy = _fit(points[ok])
    if abs(scale - 1) * layout['frame'][0] < 1.5:  # 測定の誤差とみなす
        scale = 1.0
        shift = np.median(points[ok, 2:] - points[ok, :2], axis=0)
        # 整数に近いずれは丸め、補間による劣化を避ける
        dx, dy = np.where(np.abs(shift - np.round(shift)) < 0.2, np.round(shift), shift)
    return Location(True, int(ok.sum()), float(scale), float(dx), float(dy))


def align(frame, location, layout):
    """見つかったずれを打ち消した画像を返す。"""
    s, dx, dy = location.scale, location.dx, location.dy
    if (s, dx, dy) == (1.0, 0.0, 0.0):
        return frame
    matrix = np.array([[s, 0, dx], [0, s, dy]], np.float64)
    whole = s == 1.0 and dx == round(dx) and dy == round(dy)  # 整数のずれなら補間しない
    return cv2.warpAffine(frame, matrix, tuple(layout['frame']), borderMode=cv2.BORDER_REPLICATE,
                          flags=(cv2.INTER_NEAREST if whole else cv2.INTER_CUBIC) | cv2.WARP_INVERSE_MAP)


def _search(frame, x, y, w, h, t, r, score_min):
    """目印を周囲 ±r px で探し、ずれ (dx, dy) を1px未満まで求めて返す。"""
    fh, fw = frame.shape[:2]
    x0, y0, x1, y1 = max(x - r, 0), max(y - r, 0), min(x + w + r, fw), min(y + h + r, fh)
    area = edge_image(frame[y0:y1, x0:x1])
    scores = cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED)
    _, _, _, (px, py) = cv2.minMaxLoc(np.nan_to_num(scores, nan=0, posinf=0, neginf=0))
    # 平らな場所では matchTemplate の値が信用できないので、計算し直す
    score = float(normalize(area[py:py + h, px:px + w].reshape(1, -1))[0] @ t.ravel())
    if score < score_min:
        return None
    return x0 + px + _peak(scores[py], px) - x, y0 + py + _peak(scores[:, px], py) - y


def _peak(line, i):
    if i == 0 or i == len(line) - 1:
        return 0.0
    a, b, c = map(float, line[i - 1:i + 2])
    d = a - 2 * b + c
    return float(np.clip((a - c) / (2 * d), -0.5, 0.5)) if d < 0 else 0.0


def _models(points, scale_range):
    for px, py, qx, qy in points:
        yield 1.0, qx - px, qy - py
    for a, b in combinations(points, 2):
        length = np.hypot(*(a[:2] - b[:2]))
        if length > 200:
            s = np.hypot(*(a[2:] - b[2:])) / length
            if scale_range[0] <= s <= scale_range[1]:
                yield s, *((a[2:] + b[2:]) / 2 - s * (a[:2] + b[:2]) / 2)


def _inliers(points, model, tolerance):
    s, dx, dy = model
    return np.hypot(points[:, 2] - s * points[:, 0] - dx, points[:, 3] - s * points[:, 1] - dy) <= tolerance


def _fit(points):
    p, q = points[:, :2], points[:, 2:]
    pc, qc = p.mean(0), q.mean(0)
    s = float(((p - pc) * (q - qc)).sum() / ((p - pc) ** 2).sum())
    return s, *(qc - s * pc)

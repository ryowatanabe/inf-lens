"""リザルト画面下部の、曲名・プレイモード・難易度・レベルの読み取りと見本の作成。"""
import cv2
import numpy as np

from .matching import chroma_edge_image, cut_like, least_similar, match, template


# 左右の両方でSPの譜面を弾くモード。リザルト画面の下部には「DP」と表示される
DP_BATTLE = 'DP BATTLE'


def shown_mode(label):
    """画面下部に表示されるプレイモード。"""
    return 'DP' if label['play_mode'] == DP_BATTLE else label['play_mode']


def text_mask(hsv_area):
    """色の濃い明るい文字（難易度とレベル）。"""
    return (hsv_area[..., 1] > 110) & (hsv_area[..., 2] > 150)


def hue_distance(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


class ChartReader:
    def __init__(self, layout, templates):
        self.c, self.templates = layout['chart'], templates

    def local(self, x, y):
        return x - self.c['roi'][0], y - self.c['roi'][1]

    def mode(self, edges):
        """見本のある表示とだけ照合する。値が足りなければ None。"""
        m = self.c['mode']
        x, y, w, h = m['box']
        names, rows = self.templates['modes']
        s = match(edges, *self.local(x, y), w, h, rows)[0]
        return names[int(s.argmax())] if s.max() >= m['min'] else None

    def difficulty(self, bgr, edges):
        """(難易度, 文字色が合うか, レベル) を返す。読めないものは None。"""
        d = self.c['difficulty']
        y = d['top'] - self.c['roi'][1]
        found = []
        for word, (left, rows, hue) in self.templates['difficulties'].items():
            w = rows.shape[1] // d['height']
            x = left - self.c['roi'][0]
            # 右寄せではなく中央寄せなので、レベルの桁数で左右に動く
            s, shift = match(edges, x, y, w, d['height'], rows, d['slide'], 2)
            found.append((float(s[0]), word, x + int(shift[0]), w, hue))
        found.sort(key=lambda f: -f[0])
        if found[0][0] < d['min'] or (len(found) > 1 and found[0][0] - found[1][0] < d['margin_min']):
            return None, False, None
        _, word, x, w, hue = found[0]
        area = cv2.cvtColor(bgr[y:y + d['height'], x:x + w], cv2.COLOR_BGR2HSV)
        mask = text_mask(area)
        same_color = bool(mask.sum() >= d['color_pixels']) and \
            hue_distance(float(np.median(area[..., 0][mask])), hue) <= d['hue_max']
        return word, same_color, self._level(chroma_edge_image(bgr), x + w, y)

    def level_scores(self, edges, x, y):
        d = self.c['difficulty']
        names, rows = self.templates['levels']
        s = match(edges, x + d['level_gap'], y, d['level_width'], d['height'], rows, 4, 2)[0]
        best = {}
        for name, v in zip(names, s):  # 見本は難易度ごとにあるので、レベルごとの最大値にまとめる
            level = name.split('|')[1]
            best[level] = max(best.get(level, -1.0), float(v))
        return sorted(best.items(), key=lambda i: -i[1])

    def _level(self, edges, x, y):
        d = self.c['difficulty']
        found = self.level_scores(edges, x, y)
        if found[0][1] < d['level_min'] or (len(found) > 1 and found[0][1] - found[1][1] < d['level_margin_min']):
            return None
        return int(found[0][0])

    def title_scores(self, edges):
        x, y, w, h = self.c['title']['box']
        names, rows = self.templates['titles']
        return names, match(edges, *self.local(x, y), w, h, rows)[0]

    def title(self, edges):
        """登録済みの曲名画像と照合する。登録のない曲は None。"""
        t = self.c['title']
        if not self.templates['titles'][0]:
            return None
        names, s = self.title_scores(edges)
        best = int(s.argmax())
        others = [v for n, v in zip(names, s) if n != names[best]]
        if s[best] < t['min'] or (others and s[best] - max(others) < t['margin_min']):
            return None
        x, y, w, h = t['box']
        x, y = self.local(x, y)
        row = self.templates['titles'][1][best]
        same = least_similar(row, cut_like(edges, x, y, w, h, row), h) >= t['part_min']
        return names[best] if same else None


# ---- 見本の作成 ----

def add_chart_templates(out, bgr, edges, label, layout):
    c = layout['chart']
    ox, oy = c['roi'][:2]
    mode = shown_mode(label)
    if mode not in out['modes']:
        x, y, w, h = c['mode']['box']
        out['modes'][mode] = template(edges, x - ox, y - oy, w, h)
    d = c['difficulty']
    level = f"{label['difficulty']}|{label['level']}"
    if level in out['levels']:
        return
    y = d['top'] - oy
    x0, x1 = d['area'][0] - ox, d['area'][1] - ox
    area = cv2.cvtColor(bgr[y:y + d['height'], x0:x1], cv2.COLOR_BGR2HSV)
    mask = text_mask(area)
    columns = np.flatnonzero(mask.any(0))
    # 難易度とレベルの間の、最初の広いすき間で分ける
    end = columns[np.flatnonzero(np.diff(columns) > d['word_gap'])[0]]
    left, right = x0 + int(columns[0]) - 2, x0 + int(end) + 2
    if label['difficulty'] not in out['difficulties']:
        hue = float(np.median(area[..., 0][:, :end + 1][mask[:, :end + 1]]))
        row = template(edges, left, y, right - left, d['height'])[None]
        out['difficulties'][label['difficulty']] = (left + ox, row, hue)
    out['levels'][level] = template(chroma_edge_image(bgr), right + d['level_gap'], y, d['level_width'], d['height'])


def title_template(edges, layout):
    c = layout['chart']
    x, y, w, h = c['title']['box']
    return template(edges, x - c['roi'][0], y - c['roi'][1], w, h)

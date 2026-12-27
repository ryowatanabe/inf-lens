"""選曲画面で選んでいる曲の、曲名・モード・難易度・レベル・自己ベストの読み取りと見本の作成。"""
import cv2
import numpy as np

from .chart import hue_distance, text_mask
from .clear import NO_PLAY, WITHOUT_COLOR
from .matching import cut_like, edge_image, least_similar, match, normalize, template
from .reading import PENDING, Reading, update_status
from .screen import add_anchor_templates

PAD = 6


def _edges(frame, x, y, w, h):
    return edge_image(frame[y - PAD:y + h + PAD, x - PAD:x + w + PAD])


def _row(frame, x, y, w, h):
    return template(_edges(frame, x, y, w, h), PAD, PAD, w, h)


def _score(frame, box, rows):
    x, y, w, h = box
    return match(_edges(frame, x, y, w, h), PAD, PAD, w, h, np.atleast_2d(rows))[0]


def _choose(scores, minimum, margin):
    """{名前: 一致度} から、十分に高く、次点とも離れているものを選ぶ。なければ None。"""
    found = sorted(scores.items(), key=lambda i: -i[1])
    if not found or found[0][1] < minimum or (len(found) > 1 and found[0][1] - found[1][1] < margin):
        return None
    return found[0][0]


class SelectReader:
    """templates: build_select_templates の戻り値。song_finder がなければ、曲名は「不明」にする。"""

    def __init__(self, templates, layout, song_finder=None):
        self.templates, self.layout, self.song_finder = templates, layout, song_finder

    def side(self, frame):
        s = self.layout['side']
        return '1P' if _score(frame, s['box'], self.templates['side'])[0] >= s['min'] else None

    def read(self, frame):
        """frame: 1920x1080 で、位置のずれがない BGR 画像。"""
        out = {'item': self._item(frame)}
        if out['item'].value != 'song':
            return out
        out['title'] = self._title(frame)
        out['play_mode'] = self._play_mode(frame)
        out['difficulty'], out['level'] = self._difficulty(frame)
        out['best_score'] = self._digits(frame, 'best_score')
        out['best_miss'] = self._digits(frame, 'best_miss')
        out['best_clear'] = self._clear(frame)
        if out['best_clear'].value == NO_PLAY and out['best_score'].value == 0 and out['best_miss'].note == 'absent':
            for name in ('best_clear', 'best_score', 'best_miss'):
                out[name].checks.append('no_play')
        update_status(out)
        return out

    def _item(self, frame):
        """選んでいるのが曲かフォルダか。どちらの目印もなければ不明。"""
        for name, value in (('score_data', 'song'), ('song_count', 'folder')):
            c = self.layout[name]
            if _score(frame, c['box'], self.templates[name])[0] >= c['min']:
                return Reading(value, PENDING)
        return Reading()

    def _title(self, frame):
        frame = hide_star(frame, self.layout)
        by_ocr = Reading()
        if self.song_finder is not None:
            title, artist = (frame[y:y + h, x:x + w] for x, y, w, h in
                             (self.layout['ocr'][k] for k in ('title', 'artist')))
            song, sure = self.song_finder.find(_trim(title), artist, _white(artist))
            if song is not None:
                by_ocr = Reading(song['title'], PENDING, ['artist'] if sure else [], note='ocr')
        if by_ocr.checks:
            return by_ocr
        # OCRで確定できない曲は、登録済みの曲名の画像と照合する
        name = self._title_by_image(frame)
        if name is None:
            return by_ocr
        # 曲名の画像だけでは確かめられないので、OCRで読んだアーティスト名か曲名も合えば確定する
        support = self.song_finder.support(name) if self.song_finder is not None else []
        if not support and by_ocr.value not in (None, name):
            return Reading()  # 画像とOCRが別の曲を指している。どちらとも決めない
        return Reading(name, PENDING, support)

    def _title_by_image(self, frame):
        c, (names, rows) = self.layout['title'], self.templates['titles']
        if not names:
            return None
        x, y, w, h = c['box']
        edges = _edges(frame, x, y, w, h)
        scores = match(edges, PAD, PAD, w, h, rows)[0]

        def same(i):
            return least_similar(rows[i], cut_like(edges, PAD, PAD, w, h, rows[i]), h) >= c['part_min']
        best = int(scores.argmax())
        if scores[best] < c['min'] or not same(best):
            return None
        # 短い曲名は余白が多く、別の曲とも全体の一致度が高い（「朧」と「檄」など）。
        # 次点との差が足りなくても、一部がはっきり違う曲なら、紛らわしいとはみなさない
        rivals = np.flatnonzero(scores > scores[best] - c['margin_min'])
        return None if any(i != best and same(i) for i in rivals) else names[best]

    def _play_mode(self, frame):
        c = self.layout['play_mode']
        scores = {k: float(_score(frame, c['box'], t)[0]) for k, t in self.templates['modes'].items()}
        return _reading(_choose(scores, c['min'], c['margin_min']))

    def _difficulty(self, frame):
        """難易度は「PLAYER」の札の位置、レベルは札の上の数字と、曲一覧の数字で読む。"""
        d, v = self.layout['difficulty'], self.layout['level']
        tag = d['tag']
        scores = {name: float(_score(frame, (x, tag['top'], tag['width'], tag['height']), self.templates['tag'])[0])
                  for name, x in d['left'].items()}
        name = _choose(scores, tag['min'], tag['margin_min'])
        if name is None:
            return Reading(), Reading()
        difficulty = Reading(name, PENDING)
        level = _choose(self.level_scores(frame, name), v['min'], v['margin_min'])
        if level is None:
            return difficulty, Reading()
        # 選んでいる難易度の数字だけが大きいので、大きい見本に合えば難易度の裏付けになる
        difficulty.checks.append('size')
        level = Reading(int(level), PENDING)
        same = self._in_list(frame, name, level.value)
        if same is not None:
            (level.checks if same else level.failed).append('list')
        return difficulty, level

    def level_scores(self, frame, difficulty):
        dx, y, w, h = self.layout['level']['area']
        x = self.layout['difficulty']['left'][difficulty] + dx
        area = edge_image(frame[y:y + h, x:x + w])
        scores = {}
        for level, templates in self.templates['levels'].items():
            for t, left, top in templates:
                th, tw = t.shape
                s = match(area, left, top, tw, th, t.reshape(1, -1), 3, 3)[0][0]
                scores[level] = max(scores.get(level, -1.0), float(s))
        return scores

    def _in_list(self, frame, difficulty, level):
        """曲一覧の数字も同じか。その難易度とレベルの見本がなければ None。"""
        c = self.layout['list_level']
        known = {k.split('|')[1]: t for k, t in self.templates['list_levels'].items() if k.startswith(difficulty + '|')}
        if str(level) not in known:
            return None
        scores = {k: float(_score(frame, c['box'], t)[0]) for k, t in known.items()}
        return _choose(scores, c['min'], c['margin_min']) == str(level)

    def _digits(self, frame, name):
        c = self.layout['digits']
        if name == 'best_miss' and _score(frame, self.layout['dash']['box'], self.templates['dash'])[0] \
                >= self.layout['dash']['min']:
            return Reading(None, PENDING, note='absent')
        names, rows = self.templates['digits']
        text = ''
        for i in range(c['cells']):
            s = _score(frame, _cell(c, name, i), rows)
            digit = _choose(dict(zip(names, map(float, s))), c['min'], c['margin_min'])
            if digit is None:
                return Reading()
            text += digit
        return Reading(int(text), PENDING)

    def _clear(self, frame):
        c = self.layout['clear']
        scores = {w: float(_score(frame, _word_box(c, w), t)[0]) for w, (t, _) in self.templates['clears'].items()}
        word = _choose(scores, c['min'], c['margin_min'])
        if word is None:
            return Reading()
        reading = Reading(word, PENDING)
        if word not in WITHOUT_COLOR:
            hue, expected = _hue(frame, _word_box(c, word)), self.templates['clears'][word][1]
            same = hue is not None and hue_distance(hue, expected) <= c['hue_max']
            (reading.checks if same else reading.failed).append('color')
        return reading


def _reading(value):
    return Reading() if value is None else Reading(value, PENDING)


def hide_star(frame, layout):
    """曲名に重なる、お気に入りの☆印を消した画像。印がなければ、元の画像をそのまま返す。"""
    c = layout['star']
    x, y, w, h = c['box']
    hue, saturation, value = cv2.split(cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2HSV))
    if ((abs(hue.astype(int) - c['hue']) < 10) & (saturation > 150) & (value > 150)).sum() < c['pixels_min']:
        return frame
    out = frame.copy()
    # 左右の端の色をつないで埋める
    ratio = np.linspace(0, 1, w)[None, :, None]
    out[y:y + h, x:x + w] = frame[y:y + h, x - 1:x] * (1 - ratio) + frame[y:y + h, x + w:x + w + 1] * ratio
    return out


def _trim(bgr):
    """右側の余白を除く。短い曲名は、余白が長いとOCRで読めない。"""
    columns = np.flatnonzero((bgr.max(2) > 140).sum(0) >= 2)
    return bgr[:, :columns[-1] + 12] if len(columns) else bgr


def _white(bgr):
    """白い文字だけを、白地に黒で残す。"""
    text = np.clip((bgr.min(2).astype(np.float32) - 170) * 4, 0, 255).astype(np.uint8)
    return cv2.cvtColor(255 - text, cv2.COLOR_GRAY2BGR)


def _cell(c, name, i):
    return c['left'] + i * c['pitch'], c['top'][name], c['width'], c['height']


def _word_box(c, word):
    return c['left'], c['top'], c['widths'][word], c['height']


def _hue(frame, box):
    x, y, w, h = box
    area = cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)
    mask = text_mask(area)
    return float(np.median(area[..., 0][mask])) if mask.sum() >= 100 else None


# ---- 見本の作成 ----

def build_select_templates(samples, layout, partial=False):
    """samples: (画像, 正解) の並び。正解の levels は、左の難易度から順に '-/5/9/11/-' の形。

    partial: result.build_templates と同じ。
    """
    out = {'anchors': {}, 'modes': {}, 'clears': {}, 'list_levels': {}, 'levels': {}}
    digits, small, large, titles = {}, {}, {}, {}
    names = list(layout['difficulty']['left'])
    for frame, label in samples:
        add_anchor_templates(out['anchors'], frame, layout)
        out.setdefault('side', _row(frame, *layout['side']['box']))
        if not label['title']:
            out.setdefault('song_count', _row(frame, *layout['song_count']['box']))
            continue
        out.setdefault('score_data', _row(frame, *layout['score_data']['box']))
        titles.setdefault(label['title'], _row(hide_star(frame, layout), *layout['title']['box']))
        d, tag = label['difficulty'], layout['difficulty']['tag']
        x = layout['difficulty']['left'][d]
        out.setdefault('tag', _row(frame, x, tag['top'], tag['width'], tag['height']))
        out['modes'].setdefault(label['play_mode'], _row(frame, *layout['play_mode']['box']))
        out['list_levels'].setdefault(f"{d}|{label['level']}", _row(frame, *layout['list_level']['box']))
        clear = layout['clear']
        if label['best_clear'] not in out['clears']:
            box = _word_box(clear, label['best_clear'])
            hue = None if label['best_clear'] in WITHOUT_COLOR else _hue(frame, box)
            out['clears'][label['best_clear']] = (_row(frame, *box), hue)
        if label['best_miss'] == '-':
            out.setdefault('dash', _row(frame, *layout['dash']['box']))
        for name in ('best_score', 'best_miss'):
            if label[name] != '-':
                for i, ch in enumerate(label[name].zfill(layout['digits']['cells'])):
                    digits.setdefault(ch, []).append(_row(frame, *_cell(layout['digits'], name, i)))
        for name, level in zip(names, label['levels'].split('/')):
            if level != '-':
                (large if name == d else small).setdefault(level, []).append(_level_image(frame, name, level, layout, name == d))
    missing = [k for k in ('side', 'score_data', 'song_count', 'tag', 'dash') if k not in out]
    if missing and not partial:
        raise ValueError(f'選曲画面の見本が足りません: {missing}')
    out['titles'] = (list(titles), np.stack(list(titles.values()))) if titles else ([], None)
    order = sorted(digits)
    out['digits'] = (order, normalize(np.stack([np.mean(digits[k], 0) for k in order]))) if order else ([], None)
    # 選んでいない難易度の数字を拡大したものと、選んでいる数字そのものの、両方を見本にする
    for group in (small, large):
        for level, images in group.items():
            _, left, top = images[0]
            mean = np.mean([normalize(t.reshape(1, -1))[0] for t, _, _ in images], 0)
            t = normalize(mean[None])[0].reshape(images[0][0].shape).astype(np.float32)
            out['levels'].setdefault(level, []).append((t, left, top))
    return out


def _level_image(frame, difficulty, level, layout, selected):
    """(レベルの数字の輪郭, level.area の中での左, 上)。選んでいない数字は、選んだときの大きさに拡大する。"""
    v = layout['level']
    dx, w = v['small_box'][str(len(level))]
    x, y, h, s = layout['difficulty']['left'][difficulty] + dx, v['small_top'], v['small_height'], v['scale']
    # 拡大した数字は、選んでいるときの位置と右下がほぼそろう
    left, top = v['large_at'][str(len(level))]
    tw, th = round(w * s), round((h - 12) * s)
    if selected:
        ax, ay = x - dx + v['area'][0] + left, v['area'][1] + top
        return _edges(frame, ax, ay, tw, th)[PAD:PAD + th, PAD:PAD + tw], left, top
    big = cv2.resize(frame[y:y + h, x - 6:x + w + 6], None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    e = edge_image(big)
    oy, ox = round(6 * s), round(6 * s)
    return e[oy:oy + th, ox:ox + tw], left, top

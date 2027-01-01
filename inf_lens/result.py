"""リザルト画面の読み取り。画像1枚を受け取り、項目ごとの結果を返す。"""
import json
from pathlib import Path

import numpy as np

from .chart import DP_BATTLE, ChartReader, add_chart_templates, shown_mode, title_template
from .clear import add_clear_templates, check_clears, read_clear
from .matching import edge_image, match, template, white_text
from .reading import PENDING, Reading, update_status
from .screen import add_anchor_templates
from .speed import add_speed_templates, read_speed, speed_names


# 検算: 名前 -> (使う項目, 成立条件)
CHECKS = {
    'pg_gr_sum': (('score', 'pgreat', 'great'), lambda s, pg, gr: s == pg * 2 + gr),
    'bad_poor_sum': (('miss', 'bad', 'poor'), lambda m, b, p: m == b + p),
    # POORには空打ちが含まれるため、範囲だけを確かめる。確定の根拠にはしない
    'notes_range': (('notes', 'pgreat', 'great', 'good', 'bad'), lambda n, *judged: sum(judged) <= n),
    'fast_slow_sum': (('fast', 'slow', 'great', 'good'), lambda f, s, gr, gd: f + s == gr + gd),
}
BOUNDS = {'notes_range'}  # 成立しても確定の根拠にしない検算


LAYOUTS = {'2P': 'result_2p', '1P': 'result_1p'}
SELECT_LAYOUTS = {'1P': 'select', '2P': 'select_2p'}
# 1P側への移動量が、ほかの部品と違うもの
SHIFT_GROUPS = {**dict.fromkeys(('pgreat', 'great', 'good', 'bad', 'poor', 'judges'), 'judge'),
                **dict.fromkeys(('fast', 'slow', 'fast_slow'), 'timing')}


def load_layout(name='result_2p'):
    path = Path(__file__).parent / 'data' / f'{name}.json'
    layout = json.loads(path.read_text(encoding='utf-8'))
    if 'base' not in layout:
        return layout
    shifted = _shifted_select if layout['base'] == 'select' else _shifted
    return shifted(load_layout(layout['base']), layout)


def load_layouts():
    return {side: load_layout(name) for side, name in LAYOUTS.items()}


def load_select_layouts():
    return {side: load_layout(name) for side, name in SELECT_LAYOUTS.items()}


def _shifted_select(layout, change):
    """1P側の選曲画面の配置から、下端の表示だけを動かして、2P側の配置を作る。"""
    anchors = layout['screen_check']['anchors']
    layout['side']['name'] = change['side']
    for box, (dx, dy) in ((layout['side']['box'], change['shift']['side']),
                          *((anchors[name], shift) for name, shift in change['shift']['anchors'].items())):
        box[0] += dx
        box[1] += dy
    return layout


def _shifted(layout, change):
    """2P側の配置を部品ごとに横へ動かして、1P側の配置を作る。下部の曲名欄は動かない。"""
    def shift(name):
        return change['shift'][SHIFT_GROUPS.get(name, 'panel')]
    layout['side'], layout['roi'] = change['side'], change['roi']
    for name, f in layout['fields'].items():
        f['right'] += shift(name)
        if 'dash' in f:
            f['dash'][0] += shift(name)
    for name in layout['clear']['left']:
        layout['clear']['left'][name] += shift(name)
    anchors = layout['screen_check']['anchors']
    for name in change['without_anchors']:
        del anchors[name]
    for name, box in anchors.items():
        if name != 'notes':
            box[0] += shift(name)
    option = layout['option']
    option['label'][0] += change['shift']['option']
    option['text_left'] += change['shift']['option']
    option['text_right'] += change['shift']['option']
    return layout


def cell_origin(layout, name, index):
    """欄の左から index 番目の桁の左上の座標。"""
    f = layout['fields'][name]
    font = layout['fonts'][f['font']]
    x = f['right'] - (f['cells'] - 1 - index) * font['pitch'] - font['width'] // 2
    return x, f['top'] - font['top_margin']


class ResultReader:
    """templates: build_templates の戻り値、または load_templates で読んだもの。

    song_finder: 画像で登録していない曲を探すもの (songs.SongFinder)。なければ「不明」にする。
    """

    def __init__(self, templates, layout=None, song_finder=None):
        self.song_finder = song_finder
        self.layout = layout or load_layout()
        self.templates = templates

    def side(self, frame):
        return self.layout['side']

    def read(self, frame):
        """frame: 1920x1080 で、位置のずれがない BGR 画像。"""
        w, h = self.layout['frame']
        if frame.shape != (h, w, 3):
            raise ValueError(f'{w}x{h} の BGR 画像が必要です: {frame.shape}')
        edges = roi_edges(frame, self.layout)
        out = {name: self._number(edges, name) for name in self.layout['fields']}
        c = self.layout['chart']
        x0, y0, x1, y1 = c['roi']
        out['notes'] = self._digits(edge_image(frame[y0:y1, x0:x1]), c['notes'], c['roi'], padded=True)
        apply_checks(out)
        out['option'] = self._option(edges)
        out['play_speed'] = read_speed(frame, self.templates, self.layout)
        self._chart(frame, edges, out)
        self._clear(frame, edges, out)
        update_status(out)
        return out

    def _clear(self, frame, edges, out):
        x0, y0, x1, y1 = self.layout['roi']
        for name in self.layout['clear']['left']:
            word, same_color = read_clear(frame[y0:y1, x0:x1], edges, self.templates, self.layout, name)
            out[name] = Reading() if word is None else Reading(word, PENDING)
            if same_color is not None:
                (out[name].checks if same_color else out[name].failed).append('color')
        check_clears(out)

    def _chart(self, frame, option_edges, out):
        c = self.layout['chart']
        x0, y0, x1, y1 = c['roi']
        bgr = frame[y0:y1, x0:x1]
        edges = edge_image(bgr)
        reader = ChartReader(self.layout, self.templates)

        def reading(value):
            return Reading() if value is None else Reading(value, PENDING)
        out['title'] = reading(reader.title(edges))
        if out['title'].value is None:
            out['title'] = self._title_by_ocr(bgr)
        out['play_mode'] = reading(self._play_mode(reader.mode(edges), option_edges))
        word, same_color, level = reader.difficulty(bgr, edges)
        out['difficulty'], out['level'] = reading(word), reading(level)
        if word is not None:
            (out['difficulty'].checks if same_color else out['difficulty'].failed).append('color')
        check_charts(out, self.templates['charts'])
        if 'chart_db' in out['title'].failed:
            self._resolve_title(bgr, out)
        elif out['title'].value is not None and out['title'].note != 'ocr' and not out['title'].checks:
            self._confirm_by_ocr(bgr, out)

    def _play_mode(self, shown, edges):
        """画面下部の表示は、DP BATTLE でも「DP」なので、オプション欄の先頭の「BATTLE」で見分ける。

        ノーツ数がDPの譜面と違うので、どちらか決められなければ、DPと答えずに None にする。
        """
        if shown != 'DP' or 'BATTLE' not in self.templates['words']:
            return shown
        score = self.battle_score(edges)
        if score < self.layout['option']['battle_absent_max']:
            return shown
        sure = score >= self.layout['option']['word_min'] and self.label_score(edges) >= self.layout['option']['label_min']
        return DP_BATTLE if sure else None

    def _title_by_ocr(self, bgr):
        if self.song_finder is None:
            return Reading()
        title, artist = song_images(bgr, self.layout)
        song, sure = self.song_finder.find(title, artist, white_text(artist))
        # 曲名とアーティスト名は別々に読むので、同じ曲を指せば検算になる
        return Reading() if song is None else Reading(song['title'], PENDING, ['artist'] if sure else [], note='ocr')

    def _confirm_by_ocr(self, bgr, out):
        """画像で決めた曲名を、譜面が未登録で確かめられないとき、OCRで読んだアーティスト名か曲名で確かめる。"""
        if self.song_finder is None:
            return
        again, title = self._title_by_ocr(bgr), out['title'].value
        if 'artist' in again.checks and again.value != title:
            out['title'] = Reading()  # OCRは別の曲を指している。どちらとも決めない
        else:
            out['title'].checks += self.song_finder.support(title)

    def _resolve_title(self, bgr, out):
        """登録済みの譜面と合わないとき、曲名とそれ以外のどちらが誤りかを、OCRで確かめる。"""
        title = out['title']
        again = title if title.note == 'ocr' else self._title_by_ocr(bgr)
        if 'artist' not in again.checks:
            # 決め手がない。別の曲を答えないように不明とし、ほかの値も確定しないまま残す
            out['title'] = Reading()
        elif again.value != title.value:
            # 曲名の誤りだった。ほかの値に付いた矛盾の印を外し、正しい曲名で調べ直す
            out['title'] = again
            for r in out.values():
                if 'chart_db' in r.failed:
                    r.failed.remove('chart_db')
            check_charts(out, self.templates['charts'])

    def cell_scores(self, edges, name, index):
        """1桁について、数字0〜9それぞれとの一致度を返す。"""
        font_name = self.layout['fields'][name]['font']
        x, y = self._local(*cell_origin(self.layout, name, index))
        return self._match_digit(edges, x, y, font_name)

    def _match_digit(self, edges, x, y, font_name):
        font, s = self.layout['fonts'][font_name], self.layout['search']
        return match(edges, x, y, font['width'], font['height'], self.templates[font_name], s, s)[0]

    def dash_score(self, edges, name):
        x, y = self._local(*self.layout['fields'][name]['dash'])
        return float(match(edges, x, y, *self.layout['dash']['size'], self.templates['dash'])[0][0])

    def label_score(self, edges):
        x, y, w, h = self.layout['option']['label']
        return float(match(edges, *self._local(x, y), w, h, self.templates['label'])[0][0])

    def battle_score(self, edges):
        o = self.layout['option']
        w, t = self.templates['words']['BATTLE']
        return float(match(edges, *self._local(o['text_left'], o['top']), w, o['height'], t[None], 3, 2)[0][0])

    def _local(self, x, y):
        return x - self.layout['roi'][0], y - self.layout['roi'][1]

    def _number(self, edges, name):
        spec = self.layout['fields'][name]
        reading = self._digits(edges, spec, self.layout['roi'])
        if reading.note == 'blank':
            if 'dash' in spec and self.dash_score(edges, name) >= self.layout['dash']['min']:
                return Reading(None, PENDING, note='absent')
            return Reading()
        return reading

    def _digits(self, edges, spec, roi, padded=False):
        """右詰めの数字を読む。padded: 足りない桁が0で埋まる欄。"""
        font = self.layout['fonts'][spec['font']]
        text, ink = '', []
        for i in range(spec['cells']):
            x = spec['right'] - (spec['cells'] - 1 - i) * font['pitch'] - font['width'] // 2 - roi[0]
            y = spec['top'] - font['top_margin'] - roi[1]
            ink.append(float(edges[y:y + font['height'], x:x + font['width']].mean()))
            s = self._match_digit(edges, x, y, spec['font'])
            second, first = np.sort(s)[-2:]
            if first < font['blank_max']:
                text += ' '
            elif first >= font['digit_min'] and first - second >= font['margin_min']:
                text += str(int(s.argmax()))
            else:
                return Reading()  # 数字か空欄か、どの数字かを決められない
        digits = text.lstrip()
        # 空欄のはずの桁に線が残っていれば、つぶれた数字かもしれない
        limit = font.get('blank_ink_max', float('inf')) * max(ink)
        if any(ch == ' ' and v > limit for ch, v in zip(text, ink)):
            return Reading()
        if digits:
            # 途中の空欄や、2桁以上で先頭が0の値は、読み落としとみなす
            if ' ' in digits or (len(digits) > 1 and digits[0] == '0' and not padded):
                return Reading()
            return Reading(int(digits), PENDING)
        return Reading(note='blank')

    def _option(self, edges):
        o = self.layout['option']
        label = self.label_score(edges)
        if label < o['label_absent_max']:
            return Reading(note='not_displayed')
        if label < o['label_min']:
            return Reading()
        x, y = self._local(o['text_left'], o['top'])
        end = self._local(o['text_right'], 0)[0]
        words, separators = self.templates['words'], self.templates['separators']
        text, reference = '', None
        while True:
            hit = self._pick(edges, x, y, words, o['word_min'], o['margin_min'])
            if hit is None:
                return Reading()  # 見本にない語。推測しない
            word, x, w = hit
            reference = reference or self._ink(edges, x, y, w)
            text, x = text + word, x + w + o['gap']
            if self._ink(edges, x, y, min(12, end - x)) < o['end_max'] * reference:
                return Reading(text, PENDING)
            hit = self._pick(edges, x, y, separators, o['separator_min'], 0)
            if hit is None:
                return Reading()
            text, x = text + hit[0], hit[1] + hit[2] + o['gap']

    def _pick(self, edges, x, y, items, minimum, margin):
        """位置xから始まる語を1つ選び、(語, 実際の左端, 幅) を返す。"""
        h = self.layout['option']['height']
        found = []
        for word, (w, t) in items.items():
            if x + w + 3 > edges.shape[1]:
                continue
            score, shift = match(edges, x, y, w, h, t[None], 3, 2)
            found.append((float(score[0]), word, x + int(shift[0]), w))
        # MIR と MIRROR のように書き出しが同じ語は、長いほうも同じくらい合えば長いほうを選ぶ
        near = self.layout['option']['prefix_margin']
        found = [f for f in found if not any(
            g[1] != f[1] and g[1].startswith(f[1]) and g[0] >= max(minimum, f[0] - near) for g in found)]
        found.sort(reverse=True)
        if not found or found[0][0] < minimum:
            return None
        if len(found) > 1 and found[0][0] - found[1][0] < margin:
            return None
        return found[0][1:]

    def _ink(self, edges, x, y, w):
        """文字の輪郭の量。文字の終わりを判断するために使う。"""
        return float(edges[y:y + self.layout['option']['height'], x:x + w].mean()) if w > 0 else 0.0


def apply_checks(readings):
    for name, (fields, holds) in CHECKS.items():
        values = [readings[f].value for f in fields]
        if any(v is None for v in values):
            continue
        ok = holds(*values)
        for f in fields:
            if not ok:
                readings[f].failed.append(name)
            elif name not in BOUNDS:
                readings[f].checks.append(name)
    update_status(readings)


def check_charts(readings, charts):
    """曲名の画像照合と、別々に読んだレベル・ノーツ数が、登録済みの譜面と合うかを調べる。"""
    names = ('title', 'play_mode', 'difficulty', 'level', 'notes')
    values = [readings[n].value for n in names]
    if any(v is None for v in values):
        return
    known = charts.get('|'.join(values[:3]))
    if known is None:
        return
    ok = list(known) == values[3:]
    for n in names:
        (readings[n].checks if ok else readings[n].failed).append('chart_db')


def song_images(chart_area, layout):
    """画面下部の画像から、OCRに渡す曲名とアーティスト名の部分を切り出す。"""
    ox, oy = layout['chart']['roi'][:2]
    boxes = layout['chart']['ocr']
    return [chart_area[y - oy:y - oy + h, x - ox:x - ox + w] for x, y, w, h in (boxes['title'], boxes['artist'])]


def roi_edges(frame, layout):
    x0, y0, x1, y1 = layout['roi']
    return edge_image(frame[y0:y1, x0:x1])


# ---- 見本の作成 ----

def split_option(text):
    """'OFF/MIR,FLIP' -> ['OFF', '/', 'MIR', ',', 'FLIP']"""
    return text.replace('/', ' / ').replace(',', ' , ').split()


def required_templates(layout, label):
    """この画像から作れる見本の名前。label は labels.csv の1行。"""
    names = {(font, d) for font, fields in layout['template_fields'].items()
             for f in fields for d in label[f] if d.isdigit()}
    names |= {('option', w) for w in split_option(label.get('option', ''))}
    if label.get('option'):
        names.add(('option', 'label'))
    if label['best_miss'] == '-':
        names.add(('dash', '-'))
    names |= {('notes', d) for d in label['notes']}
    names |= {('clear', label[name]) for name in layout['clear']['left'] if label[name] != '-'}
    names |= {('play_mode', shown_mode(label)), ('difficulty', label['difficulty'])}
    # 文字色が難易度ごとに違うので、同じレベルでも難易度ごとに見本を作る
    names.add(('level', f"{label['difficulty']}|{label['level']}"))
    return names | speed_names(label)


def build_templates(samples, partial=False):
    """samples: (画像, 正解) の並び。同じ見本は最初に現れたものを使う。両サイドで共通に使える。

    partial: 足りない見本があっても、そろったものだけを返す（merge_templates で、今ある見本に足すとき）。
    """
    layouts = load_layouts()
    layout = layouts['2P']
    digits = {font: {} for font in (*layout['template_fields'], 'notes')}
    out = {'words': {}, 'separators': {}, 'modes': {}, 'difficulties': {}, 'levels': {}, 'clears': {}, 'anchors': {},
           'speed_labels': {}, 'speed_digits': {}}
    c = layout['chart']
    cx0, cy0, cx1, cy1 = c['roi']
    for frame, label in samples:
        layout = layouts[label['side']]
        ox, oy = layout['roi'][:2]
        edges = roi_edges(frame, layout)
        for font_name, fields in layout['template_fields'].items():
            font = layout['fonts'][font_name]
            for name in fields:
                cells = layout['fields'][name]['cells']
                for i, ch in enumerate(label[name].rjust(cells)):
                    if ch.isdigit() and ch not in digits[font_name]:
                        x, y = cell_origin(layout, name, i)
                        digits[font_name][ch] = template(edges, x - ox, y - oy, font['width'], font['height'])
        if label['best_miss'] == '-' and 'dash' not in out:
            x, y = layout['fields']['best_miss']['dash']
            out['dash'] = template(edges, x - ox, y - oy, *layout['dash']['size'])[None]
        if label.get('option'):
            _option_templates(edges, label['option'], layout, out)
        add_clear_templates(out['clears'], frame[oy:, ox:], edges, label, layout)
        add_anchor_templates(out['anchors'], frame, layout)
        add_speed_templates(out, frame, label, layout)
        bgr = frame[cy0:cy1, cx0:cx1]
        edges = edge_image(bgr)
        add_chart_templates(out, bgr, edges, label, layout)
        font, spec = layout['fonts']['notes'], c['notes']
        for i, ch in enumerate(label['notes'].rjust(spec['cells'])):
            if ch.isdigit() and ch not in digits['notes']:
                x = spec['right'] - (spec['cells'] - 1 - i) * font['pitch'] - font['width'] // 2
                digits['notes'][ch] = template(edges, x - cx0, spec['top'] - font['top_margin'] - cy0,
                                               font['width'], font['height'])
    for font, found in digits.items():
        if len(found) != 10:
            if partial:
                continue
            raise ValueError(f'{font}: 見本が足りません: {sorted(set("0123456789") - set(found))}')
        out[font] = np.stack([found[str(d)] for d in range(10)])
    for name in ('dash', 'label'):
        if name not in out and not partial:
            raise ValueError(f'見本が足りません: {name}')
    for name in ('modes', 'levels', 'speed_labels', 'speed_digits'):
        out[name] = named_rows(out[name])
    out['titles'], out['charts'] = ([], None), {}
    return out


def named_rows(rows):
    """{名前: 行} を (名前の一覧, 行を並べた配列) にする。"""
    return (list(rows), np.stack(list(rows.values()))) if rows else ([], None)


def merge_named(base, extra):
    """(名前の一覧, 行を並べた配列) に、ない名前だけを足す。"""
    if not base[0]:
        return extra
    new = [i for i, name in enumerate(extra[0]) if name not in base[0]]
    return ([*base[0], *(extra[0][i] for i in new)], np.concatenate([base[1], extra[1][new]])) if new else base


def merge_templates(base, extra):
    """base にない見本だけを extra から足したもの。base にある見本は変えない。"""
    out = dict(base)
    for key, value in extra.items():
        if key not in out:
            out[key] = value
        elif isinstance(value, dict):
            out[key] = merge_templates(out[key], value)
        elif isinstance(value, (list, tuple)) and len(value) == 2 and isinstance(value[0], list) \
                and (value[1] is None or isinstance(value[1], np.ndarray)):
            out[key] = merge_named(out[key], value)
    return out


def register_titles(templates, samples, layout=None):
    """曲名の画像と、譜面ごとのレベル・ノーツ数を登録する。samples は確認済みの正解だけを渡す。"""
    layout = layout or load_layout()
    x0, y0, x1, y1 = layout['chart']['roi']
    rows, charts = {}, {}
    for frame, label in samples:
        if label['title'] not in rows:
            rows[label['title']] = title_template(edge_image(frame[y0:y1, x0:x1]), layout)
        charts['|'.join(label[k] for k in ('title', 'play_mode', 'difficulty'))] = \
            (int(label['level']), int(label['notes']))
    templates['titles'], templates['charts'] = named_rows(rows), charts


def split_titles(templates):
    """曲名の画像と、登録した譜面を templates から取り除いて返す。"""
    out = {'titles': templates['titles'], 'charts': templates['charts']}
    templates['titles'], templates['charts'] = ([], None), {}
    if 'select' in templates:
        out['select_titles'] = templates['select']['titles']
        templates['select']['titles'] = ([], None)
    return out


def pick_titles(titles, result, select):
    """split_titles で分けたものから、指定した曲だけを取り出す。result と select は、画面ごとの曲名の集合。"""
    def pick(images, wanted):
        rows = [i for i, name in enumerate(images[0]) if name in wanted]
        return ([images[0][i] for i in rows], images[1][rows]) if rows else ([], None)
    out = {'titles': pick(titles['titles'], result),
           'charts': {k: v for k, v in titles['charts'].items() if k.rsplit('|', 2)[0] in result}}
    if 'select_titles' in titles:
        out['select_titles'] = pick(titles['select_titles'], select)
    return out


def add_titles(templates, titles):
    """split_titles で分けたものを足す。すでにある曲と譜面は変えない。"""
    templates['titles'] = merge_named(templates['titles'], titles['titles'])
    templates['charts'] = merge_templates(templates['charts'], titles['charts'])
    if 'select' in templates and 'select_titles' in titles:
        templates['select']['titles'] = merge_named(templates['select']['titles'], titles['select_titles'])


def _option_templates(edges, text, layout, out):
    o = layout['option']
    ox, oy = layout['roi'][:2]
    y = o['top'] - oy
    if 'label' not in out:
        x, ly, w, h = o['label']
        out['label'] = template(edges, x - ox, ly - oy, w, h)[None]
    x = o['text_left'] - ox
    for token in split_option(text):
        w = WORD_WIDTHS[token]
        group = out['separators' if token in '/,' else 'words']
        if token not in group:
            group[token] = (w, template(edges, x, y, w, o['height']))
        x += w + (2 if token == ',' else o['gap'])


# 語の幅 (px)。手元の画像で測った値。新しい語はここに追加して見本を作る。
WORD_WIDTHS = {'OFF': 48, 'MIR': 43, 'RAN': 51, 'FLIP': 53, 'MIRROR': 96, 'A-SCR': 75, '/': 11, ',': 4,
               'BATTLE': 98, 'SYMM-RAN': 136, 'R-RAN': 76, 'S-RAN': 75, 'LEGACY': 103,
               'RANDOM': 109, 'R-RANDOM': 134, 'S-RANDOM': 133}


def save_templates(path, templates):
    """配列はそのまま、それ以外はJSONにして1つのファイルに保存する。

    小数は半分の精度にして、ファイルを小さくする。一致度の誤差は0.0001未満。
    """
    arrays = {}

    def pack(v):
        if isinstance(v, np.ndarray):
            arrays[f'a{len(arrays)}'] = v.astype(np.float16) if v.dtype == np.float32 else v
            return {'array': f'a{len(arrays) - 1}'}
        if isinstance(v, dict):
            return {'dict': [[k, pack(x)] for k, x in v.items()]}
        if isinstance(v, (list, tuple)):
            return {'list': [pack(x) for x in v]}
        return {'value': v}
    index = json.dumps(pack(templates), ensure_ascii=False)
    np.savez_compressed(path, index=np.array(index), **arrays)


def load_templates(path):
    with np.load(path) as data:
        def unpack(v):
            if 'array' in v:
                a = data[v['array']]
                return a.astype(np.float32) if a.dtype == np.float16 else a
            if 'dict' in v:
                return {k: unpack(x) for k, x in v['dict']}
            if 'list' in v:
                return [unpack(x) for x in v['list']]
            return v['value']
        return unpack(json.loads(str(data['index'])))

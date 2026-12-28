"""曲名マスタと、OCRで読んだ曲名・アーティスト名のあいまい照合。"""
import csv
import json
import unicodedata

import numpy as np
from rapidfuzz import fuzz, process

from .matching import edge_image, normalize

# OCRが取り違えやすい文字を同じものとして扱う
CONFUSABLE = {ch: group[0] for group in ('l1i|!ー一c', '0oqd', '5s', '2z', 'yg', '」j', '丁t') for ch in group}

# 字形が同じ、または左右が逆なだけの文字。OCRはアルファベットとして読む（ＴЁЯＲＡ、ΕΛΠΙΣ など）
LOOKALIKE = str.maketrans('авекмнорстухіѕјяиєαβεηικμνορτυχζσλπ兔', 'abekmhopctyxisjrneabenikmvoptuxzsan兎')

# アーティスト名で無視する記号の違い。OCRは引用符をほとんど読めず、☆を「*」、×を「X」と読む。区別すると、
# 「Ryu☆」が「Ryu*」に、「"HuΣeR" feat.…」が引用符のない別表記に負ける。曲の区別は曲名が受け持つ
ARTIST_SYMBOLS = str.maketrans({**dict.fromkeys('"“”'), '☆': '*', '★': '*', '×': 'x'})

# 点数は0〜100。別の曲を答えないことを優先して決めた（experiments/evaluate_ocr.py）
CONFIRM = {'title': 80, 'artist': 80, 'margin': 25}
CANDIDATE = {'title': 75, 'artist': 70, 'margin': 25}
# 曲名がほぼ完全に合い、2番目に似た曲名とこれだけ離れていれば、アーティスト名が同じ曲（連作など）があっても選ぶ
NEARLY_EXACT = {'title': 95, 'margin': 12}
# 確定には、読んだ文字数と曲名の文字数の差がこの割合以内であること。マスタにない「曲名 (○○ Ver.)」を
# 「曲名」と確定しないため
LENGTH_GAP = 0.15
# 長い曲名は、アーティスト名が読めなくても、ほかの曲と大きく離れていれば保留で答える
LONG_TITLE = {'length': 12, 'title': 85, 'margin': 25}
# これ以下の文字数の曲名は、すべての読み方で同じ文字が読めたときだけ確定する。1文字落ちただけで、
# 別の曲と完全に一致することがあるため（「V2」が「V」になる。どちらも TAKA の曲）
SHORT_TITLE = 3


def fold(text):
    text = unicodedata.normalize('NFKD', unicodedata.normalize('NFKC', text).casefold())
    # アクセント記号だけを除く（濁点・半濁点は残す）
    text = unicodedata.normalize('NFC', ''.join(ch for ch in text if not '\u0300' <= ch <= '\u036f'))
    text = ''.join(text.split()).translate(LOOKALIKE)
    return ''.join(CONFUSABLE.get(ch, ch) for ch in text)


def fold_artist(text):
    # 濁点・半濁点は、小さい文字ではOCRが落としやすい（「弁士カンタビレオ」が「井士カンタヒレオ」になる）
    text = unicodedata.normalize('NFKD', text.translate(ARTIST_SYMBOLS))
    return fold(text.replace('\u3099', '').replace('\u309a', ''))


def import_official_csv(path):
    """公式のスコアCSVから曲の情報だけを取り出す。スコアや日時は読み捨てる。"""
    with open(path, encoding='utf-8-sig', newline='') as f:
        return [{'title': r['タイトル'].strip(), 'artist': r['アーティスト'].strip()}
                for r in csv.DictReader(f)]


def save_songs(path, songs):
    path.write_text(json.dumps(songs, ensure_ascii=False, indent=0), encoding='utf-8')


def load_songs(path):
    return json.loads(path.read_text(encoding='utf-8'))


class SongMaster:
    def __init__(self, songs):
        self.songs = songs
        self._titles = [fold(s['title']) for s in songs]
        self._artists = [fold_artist(s['artist']) for s in songs]

    def find(self, title_texts, artist_texts):
        """OCRの候補から曲を選び、(曲, 確定してよいか) を返す。決められなければ (None, False)。"""
        texts = [fold(t) for t in title_texts]
        title, artist = _score(texts, self._titles), _score([fold_artist(t) for t in artist_texts], self._artists)
        total = title + artist
        first, second = np.argsort(-total)[:2]
        margin = total[first] - total[second]

        # 曲名が1曲だけと完全に一致したときは、似た名前の曲があっても選ぶ
        exact = title[first] == 100 and (title == 100).sum() == 1

        best, runner_up = np.argsort(-title)[:2]
        gap = title[best] - title[runner_up]
        nearly = first == best and title[best] >= NEARLY_EXACT['title'] and gap >= NEARLY_EXACT['margin']

        def meets(c):
            return (title[first] >= c['title'] and artist[first] >= c['artist'] and
                    (exact or nearly or margin >= c['margin']))
        if meets(CANDIDATE):
            return self.songs[first], bool(meets(CONFIRM) and self._same_length(texts, first))
        if (len(self._titles[best]) >= LONG_TITLE['length'] and title[best] >= LONG_TITLE['title'] and
                gap >= LONG_TITLE['margin'] and
                # 曲名より長く読めた文字があれば、マスタにない「曲名 -○○ REMIX-」かもしれない
                max(map(len, texts)) <= len(self._titles[best]) * (1 + LENGTH_GAP)):
            return self.songs[best], False
        return None, False

    def artist_matches(self, title, artist_texts):
        """曲名の分かっている曲のアーティスト名が、OCRの候補と合うか。もっとよく合う別のアーティストがいれば合わないとする。

        ただし、「RoughSkreamZ feat.楽天斎」に対する「RoughSkreamZ」のように、名前の一部だけのアーティストは、
        途中までしか読めなかった候補によく合ってしまう。より長く読めた候補でこのアーティストが勝てば、合うとする。
        """
        index = next((i for i, s in enumerate(self.songs) if s['title'] == title), None)
        if index is None:
            return False
        own = self._artists[index]
        rows = [_score([fold_artist(t)], self._artists) for t in artist_texts]
        if not rows:
            return False
        best = np.max(rows, 0)
        rivals = [i for i in np.flatnonzero(best >= best[index]) if self._artists[i] != own]
        return all(self._artists[i] in own for i in rivals) and \
            any(r[index] >= CONFIRM['artist'] and all(r[i] < r[index] for i in rivals) for r in rows)

    def title_matches(self, title, title_texts):
        """OCRの候補だけでも、曲名が title に最も近いといえるか。"""
        texts = [fold(t) for t in title_texts]
        scores = _score(texts, self._titles)
        first, second = np.argsort(-scores)[:2]
        return bool(self.songs[first]['title'] == title and scores[first] >= CONFIRM['title'] and
                    scores[first] - scores[second] >= NEARLY_EXACT['margin'] and self._same_length(texts, first))

    def may_have_lost_a_letter(self, song):
        """同じアーティストの別の曲名から、1文字落ちただけの曲名か（「V2」に対する「V」）。

        どの読み方でも同じ文字が落ちることがあるので、OCRだけでは見分けられない。
        """
        title, artist = fold(song['title']), fold_artist(song['artist'])
        return any(a == artist and title in (t[:i] + t[i + 1:] for i in range(len(t)))
                   for t, a in zip(self._titles, self._artists) if len(t) == len(title) + 1)

    def _same_length(self, texts, index):
        key = self._titles[index]
        read = max(texts, key=lambda t: fuzz.ratio(t, key))
        return abs(len(read) - len(key)) <= LENGTH_GAP * max(len(read), len(key))


def _score(texts, keys):
    """texts と keys は fold() か fold_artist() 済みのもの。"""
    if not texts:
        return np.zeros(len(keys))
    return process.cdist(texts, keys, scorer=fuzz.ratio).max(0)


def same_text(a, b, width=24, minimum=0.9):
    """2つの画像の文字が同じか。1文字だけ違う曲名もあるので、狭い範囲ごとに比べて、すべて一致するかを見る。"""
    if a.shape[0] != b.shape[0] or abs(a.shape[1] - b.shape[1]) > 4:
        return False
    a, b = edge_image(a), edge_image(b)
    for x in range(0, min(a.shape[1], b.shape[1]) - width + 1, width // 2):
        p, q = a[:, x:x + width].reshape(1, -1), b[:, x:x + width].reshape(1, -1)
        # 平らで文字のない範囲は比べない
        if max(p.std(), q.std()) >= 25 and (normalize(p) @ normalize(q).T)[0, 0] < minimum:
            return False
    return True


class SongFinder:
    """曲名とアーティスト名の画像から曲を探す。"""

    # 確定できない曲を、同じ画像のまま読み直す回。表示の途中（アーティスト名が後から出るなど）で
    # 読んだときに備えて、少しずつ間を空ける
    TRY_AT = (1, 2, 4, 8, 16)
    # OCRに渡す画像の作り方。元のままと、文字の左右の余白を除いたもの
    TIGHT = (False, True)

    def __init__(self, master, ocr):
        self.master, self.ocr = master, ocr
        self._image, self._found, self._tries = None, (None, False), 0
        self._reads = []  # 読み直した回ごとの、(曲名の候補, アーティスト名の候補)

    def find(self, title_image, *artist_images):
        """artist_images: 同じアーティスト名の画像。前処理の違うものを複数渡せる。"""
        # 連続した画面で同じ曲が続く間は、時間のかかるOCRを省く
        if self._image is None or not same_text(self._image, title_image):
            self._image, self._found, self._tries = title_image.copy(), (None, False), 0
            self._reads = []
        self._tries += 1
        if not self._found[1] and self._tries in self.TRY_AT:
            found = self._read(title_image, artist_images)
            if found[0] is not None:
                self._found = found
        return self._found

    def support(self, title):
        """画像照合で決めた曲名 title の裏付け。直前の find で読んだアーティスト名か曲名が合えば、その検査の名前を返す。"""
        # 表示の途中では前の曲のアーティスト名が混ざりうるので、回ごとに確かめる
        if any(self.master.artist_matches(title, artists) for _, artists in self._reads):
            return ['artist']
        # 「xi」「朱雀」のように、アーティスト名が短くて読めないとき
        if any(self.master.title_matches(title, titles) for titles, _ in self._reads):
            return ['title_ocr']
        return []

    def _read(self, title_image, artist_images):
        """確定できるまで、画像の作り方を変えて読み足す。"""
        titles, artists, best = [], [], (None, False)
        for tight in self.TIGHT:
            titles += self.ocr.read(title_image, tight)
            artists += [text for image in artist_images for text in self.ocr.read(image, tight)]
            found = self.master.find(titles, artists)
            if found[0] is not None:
                best = found
            if found[1] and not self._is_short(found[0]):
                break
        self._reads.append((titles, artists))
        if best[0] is not None and self._is_short(best[0]):
            key = fold(best[0]['title'])
            if any(fold(t) != key for t in titles):
                return None, False  # 読み方によって違う文字になった。どれとも決めない
            return best[0], bool(best[1] and len(titles) == len(self.TIGHT) and
                                 not self.master.may_have_lost_a_letter(best[0]))
        return best

    @staticmethod
    def _is_short(song):
        return len(fold(song['title'])) <= SHORT_TITLE

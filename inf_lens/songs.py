"""曲名マスタと、OCRで読んだ曲名・アーティスト名のあいまい照合。"""
import csv
import json
import unicodedata

import numpy as np
from rapidfuzz import fuzz, process

from .matching import edge_image, normalize

# OCRが取り違えやすい文字を同じものとして扱う
CONFUSABLE = {ch: group[0] for group in ('l1i|!ー一c', '0oqd', '5s', '2z', 'yg', '」j', '丁t') for ch in group}

# 点数は0〜100。別の曲を答えないことを優先して決めた（experiments/evaluate_ocr.py）
CONFIRM = {'title': 80, 'artist': 80, 'margin': 25}
CANDIDATE = {'title': 75, 'artist': 70, 'margin': 25}


def fold(text):
    text = ''.join(unicodedata.normalize('NFKC', text).casefold().split())
    return ''.join(CONFUSABLE.get(ch, ch) for ch in text)


def import_official_csv(path):
    """公式のスコアCSVから曲の情報だけを取り出す。スコアや日時は読み捨てる。"""
    with open(path, encoding='utf-8-sig', newline='') as f:
        return [{'title': r['タイトル'].strip(), 'artist': r['アーティスト'].strip(), 'version': r['バージョン'].strip()}
                for r in csv.DictReader(f)]


def save_songs(path, songs):
    path.write_text(json.dumps(songs, ensure_ascii=False, indent=0), encoding='utf-8')


def load_songs(path):
    return json.loads(path.read_text(encoding='utf-8'))


class SongMaster:
    def __init__(self, songs):
        self.songs = songs
        self._titles = [fold(s['title']) for s in songs]
        self._artists = [fold(s['artist']) for s in songs]

    def find(self, title_texts, artist_texts):
        """OCRの候補から曲を選び、(曲, 確定してよいか) を返す。決められなければ (None, False)。"""
        title, artist = _score(title_texts, self._titles), _score(artist_texts, self._artists)
        total = title + artist
        first, second = np.argsort(-total)[:2]
        margin = total[first] - total[second]

        # 曲名が1曲だけと完全に一致したときは、似た名前の曲があっても選ぶ
        exact = title[first] == 100 and (title == 100).sum() == 1

        def meets(c):
            return title[first] >= c['title'] and artist[first] >= c['artist'] and (exact or margin >= c['margin'])
        if not meets(CANDIDATE):
            return None, False
        return self.songs[first], meets(CONFIRM)


def _score(texts, keys):
    if not texts:
        return np.zeros(len(keys))
    return process.cdist([fold(t) for t in texts], keys, scorer=fuzz.ratio).max(0)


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
    # OCRに渡すときの拡大率。漢字1、2文字の曲名は、大きくすると読めないことがある（「海神」が「毎」になる）
    SCALES = (3, 2, 1.5)

    def __init__(self, master, ocr):
        self.master, self.ocr = master, ocr
        self._image, self._found, self._tries = None, (None, False), 0

    def find(self, title_image, *artist_images):
        """artist_images: 同じアーティスト名の画像。前処理の違うものを複数渡せる。"""
        # 連続した画面で同じ曲が続く間は、時間のかかるOCRを省く
        if self._image is None or not same_text(self._image, title_image):
            self._image, self._found, self._tries = title_image.copy(), (None, False), 0
        self._tries += 1
        if not self._found[1] and self._tries in self.TRY_AT:
            found = self._read(title_image, artist_images)
            if found[0] is not None:
                self._found = found
        return self._found

    def _read(self, title_image, artist_images):
        """確定できるまで、拡大率を変えて読み足す。"""
        titles, artists, best = [], [], (None, False)
        for scale in self.SCALES:
            titles += self.ocr.read(title_image, scale)
            artists += [text for image in artist_images for text in self.ocr.read(image, scale)]
            found = self.master.find(titles, artists)
            if found[0] is not None:
                best = found
            if found[1]:
                break
        return best

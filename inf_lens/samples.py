"""手元のサンプル画像と正解 (labels*.csv) の読み込み、見本に使う画像の選択。"""
import csv
from pathlib import Path

import cv2
import numpy as np

from .result import required_templates


def load_labels(root, pattern='labels*.csv'):
    """正解のCSV（リザルトは labels*.csv、選曲画面は select_labels.csv）を file 列で結合する。"""
    rows = {}
    for path in sorted(Path(root).glob(pattern)):
        with open(path, encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                rows.setdefault(r['file'], {}).update(r)
    for r in rows.values():
        r.setdefault('play_speed', '')  # 列のない古い正解。速度を変えていないので、表示もない
    return list(rows.values())


def as_label(name, reading):
    """読んだ値を、正解のCSVの書き方に直す。評価で比べるため。"""
    if reading.value is None:
        return {'absent': '-', 'not_displayed': ''}.get(reading.note, 'None')
    return f'{reading.value:.2f}' if name == 'play_speed' else str(reading.value)


def load_image(path, any_size=False):
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)  # 日本語パス対応
    if img is None:
        raise ValueError(f'画像を読めません: {path}')
    if not any_size and img.shape != (1080, 1920, 3):
        raise ValueError(f'1920x1080 の画像ではありません: {path}')
    return img


def choose_images(labels, layout, seed=0):
    """全種類の見本がそろうように、無作為な順番で画像を選ぶ。"""
    need = set().union(*(required_templates(layout, r) for r in labels))
    picked = []
    for n in np.random.default_rng(seed).permutation(len(labels)):
        new = need & required_templates(layout, labels[n])
        if new:
            picked.append(int(n))
            need -= new
    return picked

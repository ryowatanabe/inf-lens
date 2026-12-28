"""PP-OCRv6 small（data/ocr/）による、1行の文字の読み取り。"""
from pathlib import Path

import cv2
import numpy as np
import onnxruntime

MODEL = Path(__file__).resolve().parent.parent / 'data' / 'ocr'
THREADS = 4
HEIGHT, MIN_WIDTH = 48, 320  # モデルに渡す画像の大きさ
GAP = 45   # 文字のない列がこれより続けば、別のまとまりとみなす
MARGIN = 6
RARE_KANJI = '焱'  # CP932にないが、曲名に使われる漢字（焱影）


class PaddleOcr:
    def __init__(self, folder=MODEL, threads=THREADS):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        # 読まない間も次の仕事を待ってCPUを使い続ける動作を止める。ゲームと同時に動かすため
        options.add_session_config_entry('session.intra_op.allow_spinning', '0')
        self.session = onnxruntime.InferenceSession(
            str(folder / 'PP-OCRv6_small_rec.onnx'), options, providers=['CPUExecutionProvider'])
        self.input = self.session.get_inputs()[0].name
        # 0番は「文字なし」、最後は空白
        self.characters = ['', *(folder / 'characters.txt').read_text(encoding='utf-8').split('\n')[:-1], ' ']
        self.unused = np.array([is_foreign_kanji(c) for c in self.characters])

    def read(self, bgr, tight=False):
        """1行の文字を読み、候補の文字列を返す。読めなければ空。tight: 文字の左右の余白を除いてから読む。"""
        scores = self.session.run(None, {self.input: model_input(trim(bgr) if tight else bgr)})[0][0]
        text = decode(np.where(self.unused, 0, scores).argmax(1), self.characters).strip()
        return [text] if text else []


def is_foreign_kanji(character):
    """日本語の文字コード（CP932）にない漢字か。「縁」を「緣」、「団」を「团」と読まないように、候補から外す。"""
    if not '\u3400' <= character <= '\u9fff' or character in RARE_KANJI:
        return False
    try:
        character.encode('cp932')
        return False
    except UnicodeEncodeError:
        return True


def model_input(bgr):
    h, w = bgr.shape[:2]
    line = cv2.resize(bgr, (max(1, round(HEIGHT * w / h)), HEIGHT)).astype(np.float32) / 127.5 - 1
    out = np.zeros((HEIGHT, max(MIN_WIDTH, line.shape[1]), 3), np.float32)
    out[:, :line.shape[1]] = line
    return out.transpose(2, 0, 1)[None]


def decode(indices, characters):
    """列ごとの文字の番号を文字列にする。続けて出た同じ番号は1文字とみなす。"""
    return ''.join(characters[i] for n, i in enumerate(indices) if i and (n == 0 or indices[n - 1] != i))


def trim(bgr):
    """背景より明るい文字のうち、いちばん幅の広いまとまりだけを残す。見つからなければそのまま返す。"""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    text = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, np.ones((15, 15), np.uint8))
    columns = np.flatnonzero((text > 60).sum(0) >= 2)
    if not len(columns):
        return bgr
    group = max(np.split(columns, np.flatnonzero(np.diff(columns) > GAP) + 1), key=lambda g: g[-1] - g[0])
    return bgr[:, max(0, group[0] - MARGIN):group[-1] + MARGIN + 1]

"""実際のゲームで試した内容を、あとで照合できるように保存する。

log.jsonl に配信した内容を、同じフォルダにリザルトと選曲の画像を残す。log.jsonl は模擬サーバーでそのまま再生できる。
画像にはプレーヤー名やスコアが写るので、local/recordings/ など公開しない場所に置く。
"""
import json
import time
from pathlib import Path

import cv2


class Recorder:
    MAX_IMAGES = 2000      # 1枚 2〜3MB（全部で約5GB）。置き忘れてもディスクを使い切らないようにする
    OTHER_INTERVAL = 15.0  # others=True のとき、種類の分からない画面を残す間隔 (秒)

    def __init__(self, parent, others=False, clock=time.monotonic):
        """others: リザルトでも選曲でもない画面（プレー中など）も残す。リザルトの見逃しを調べるときに使う。"""
        self.folder = Path(parent) / time.strftime('play_%Y%m%d_%H%M%S')
        self.folder.mkdir(parents=True)
        self.others, self.clock, self.images = others, clock, 0
        self.last = self.other_at = clock()

    def add(self, frame, messages):
        """frame: 読んだ画像（なければ None）。messages: その画像を読んで配信したメッセージ。"""
        now = self.clock()
        name = None
        if frame is not None:
            reasons = [m['type'] for m in messages if _worth_image(m)]
            if self.others and not reasons and now - self.other_at >= self.OTHER_INTERVAL:
                reasons = ['other']
            if reasons:
                self.other_at = now
                name = self._save(frame, reasons[0])
        with open(self.folder / 'log.jsonl', 'a', encoding='utf-8', newline='\n') as f:
            for n, m in enumerate(messages):
                row = {'after_ms': 0 if n else round((now - self.last) * 1000), 'type': m['type'], 'data': m['data'],
                       'time': time.strftime('%H:%M:%S'), 'image': name}
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
        if messages:
            self.last = now

    def _save(self, frame, reason):
        if self.images >= self.MAX_IMAGES:
            return None
        self.images += 1
        name = f'{self.images:04d}_{reason}.png'
        ok, data = cv2.imencode('.png', frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            return None
        (self.folder / name).write_bytes(data.tobytes())  # 日本語のパスでも書ける
        return name


def _worth_image(message):
    d = message['data']
    if message['type'] == 'result':
        return d['active']
    # 選曲中は次々に変わるので、値が落ち着いたときだけ残す
    return message['type'] == 'select' and d['active'] and bool(d['best']) and d['best']['score']['status'] == 'confirmed'

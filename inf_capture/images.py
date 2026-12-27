"""画像ファイルを順番に見せる取得元。ゲームなしで、全体の動きを確かめるために使う。"""
import time

from inf_lens.samples import load_image


class ImageSource:
    def __init__(self, paths, seconds=3.0, clock=time.monotonic):
        self.paths, self.seconds, self.clock = list(paths), seconds, clock
        self.start = self.shown = self.image = None

    def read(self):
        now = self.clock()
        if self.start is None:
            self.start = now
        n = int((now - self.start) / self.seconds) % len(self.paths)
        if n != self.shown:
            self.shown, self.image = n, load_image(self.paths[n], any_size=True)
        return self.image

    def close(self):
        pass

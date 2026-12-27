"""連続した画面から、値を確定する。

1枚の画面だけでは、表示の途中（数字が出そろう前、画面の切り替わり）を読んでいるかもしれない。
そこで、どの値も同じ読みが続くまでは確定しない。続いたあとの扱いは次のとおり。

- 検算が成立している値は確定する。
- 検算のない値も、見本との照合で読んだものは STABLE の印を付けて確定する。
  ただし、曲名は確定しない（マスタにない曲を、似た名前の曲と読み続けることがあるため）。
  元の画像が小さいときも確定しない（480p相当の画像で、数字の読み誤りがあったため）。
"""
from dataclasses import dataclass, replace

from .reader import Screen
from .reading import CONFIRMED, PENDING, Reading
from .screen import Location

STABLE = 'stable'
NOT_BY_STABILITY = {'title', 'item'}


@dataclass
class Settings:
    settle: float = 1.0        # 同じ読みがこの秒数続いたら、落ち着いたとみなす
    frames: int = 3            # そのために必要な回数
    leave: float = 0.6         # 画面を見失ってから、離れたとみなすまでの秒数
    lost: float = 2.0          # 映像が途切れてから、取得できていないとみなすまでの秒数
    min_height: int = 720      # 続いた値だけで確定してよい、元の画像の高さ


class _Value:
    """1つの項目の、いま続いている読みと、落ち着いた読み。"""

    def __init__(self):
        self.current = self.settled = self.missing = None
        self.since = self.count = 0

    def add(self, reading, now, settings, hold):
        if reading.value is None and reading.note not in ('absent', 'not_displayed'):
            # hold なら、一瞬読めなかっただけとみなして前の読みを残す。ただし、確定する前の値は、
            # 読めないまま時間がたったら捨てる（表示の途中で読み違えた曲名などが残り続けないように）
            if self.missing is None:
                self.missing = now
            if not hold or (now - self.missing >= settings.settle and
                            (self.settled is None or self.settled.status != CONFIRMED)):
                self.__init__()
            return
        self.missing = None
        if self.current is None or _key(reading) != _key(self.current):
            self.since, self.count = now, 0
        self.current = reading
        self.count += 1
        if self.count >= settings.frames and now - self.since >= settings.settle:
            # 一度成立した検算は、同じ値が続く間は有効とする
            if self.settled is not None and _key(self.settled) == _key(reading) and self.settled.status == CONFIRMED:
                return
            self.settled = reading


class Session:
    """update() に、読んだ画面 (Screen) を時刻と一緒に順に渡す。映像がなければ None を渡す。"""

    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.now_showing = None  # 最後に認めた画面
        self.context = None
        self.values = {}
        self.seen_at = self.frame_at = None

    def update(self, screen, now):
        """配信してよい状態の Screen を返す。映像を取得できていなければ None。"""
        s = self.settings
        if screen is not None:
            self.frame_at = now
        elif self.frame_at is None or now - self.frame_at >= s.lost:
            self._leave()
            return None
        if screen is None or screen.kind is None:
            if self.now_showing is not None and now - self.seen_at < s.leave:
                return self.now_showing
            self._leave()
            return Screen(Location(False))
        self.seen_at = now
        context = _context(screen)
        if context != self.context:
            self.context, self.values = context, {}
        # 選曲画面で曲名が分からないと、別の曲へ移ったことに気づけない。前の曲の値が残らないようにする
        title = screen.values.get('title')
        hold = screen.kind == 'result' or (title is not None and title.value is not None)
        for name, reading in screen.values.items():
            self.values.setdefault(name, _Value()).add(reading, now, s, hold)
        self.now_showing = replace(screen, values=self._decide(screen, now))
        return self.now_showing

    def _leave(self):
        self.now_showing = self.context = None
        self.values = {}

    def _decide(self, screen, now):
        s = self.settings
        # リザルトでは、どれかの数字がまだ動いているうちは、どの値も新しく確定しない
        moving = screen.kind == 'result' and any(
            v.current is not None and now - v.since < s.settle for v in self.values.values())
        out = {}
        for name, v in self.values.items():
            if v.current is None:
                out[name] = Reading()
            elif v.settled is None:
                out[name] = _pending(v.current)
            elif v.settled.status == CONFIRMED and STABLE in v.settled.checks:
                out[name] = v.settled  # 確定済み。一瞬の読み違いでは変えない
            else:
                out[name] = self._settle(name, v, screen.height) if not moving else _pending(v.settled)
        return out

    def _settle(self, name, value, height):
        r = value.settled
        if r.failed or r.note == 'not_displayed':
            return r if r.status != CONFIRMED else _pending(r)
        by_stability = name not in NOT_BY_STABILITY and height >= self.settings.min_height
        if r.status == CONFIRMED or by_stability:
            value.settled = replace(r, status=CONFIRMED, checks=[*r.checks, STABLE])
        return value.settled


def _key(reading):
    return reading.value, reading.note


def _context(screen):
    """これが変わったら、別のものを見ている。前の曲の値を、次の曲に持ち越さない。"""
    if screen.kind == 'result':
        return screen.kind, screen.side
    return (screen.kind, screen.side, *(getattr(screen.values.get(k), 'value', None)
                                        for k in ('item', 'title', 'play_mode', 'difficulty', 'level')))


def _pending(reading):
    return replace(reading, status=PENDING) if reading.status == CONFIRMED else reading

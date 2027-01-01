"""ゲーム画面を読み、結果を配信する本物のサーバー。

python -m inf_api.live                       INFINITASのウィンドウを読む
python -m inf_api.live --save               読み取り結果とリザルト・選曲の画像を local/recordings/play_日時/ に残す
python -m inf_api.live --images 画像 [画像…]   画像ファイルを順番に読む（動作の確認用。模擬データとして配信する）

"""
import argparse
import asyncio
import ctypes
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2

from inf_lens.__main__ import RECORDINGS, TEMPLATES, song_finder
from inf_lens.reader import ScreenReader
from inf_lens.result import load_layout, load_templates
from inf_lens.session import Session

from .events import Publisher, screen_events
from .mock import positive, summary
from .recorder import Recorder
from .server import HOST, PATH, PORT, ApiServer

BELOW_NORMAL_PRIORITY_CLASS = 0x4000
PLAYING_AFTER = 3.0  # リザルトでも選曲でもない画面がこの秒数続いたら、プレー中とみなす


MARK = {'confirmed': '', 'pending': '?', 'unknown': ''}


def detail(message):
    """コンソールに出す内容。? は保留、[不明] は読めなかった値。"""
    d = message['data']
    head = f"{time.strftime('%H:%M:%S')} "
    if message['type'] == 'screen' or not d['active'] or not d['chart']:
        return head + summary(message)

    def t(f):
        if f['value'] is None:
            return {'no_value': '—', 'not_displayed': 'なし'}.get(f['reason'], '[不明]') + MARK[f['status']]
        return f"{f['value']}{MARK[f['status']]}"
    c, b = d['chart'], d['best']
    lines = [f"{head}{message['type']} #{message['sequence']}  {t(c['title'])}  "
             f"{t(c['style'])} {t(c['difficulty'])} {t(c['level'])}"]
    if message['type'] == 'result':
        j, tm = d['judge'], d['timing']
        lines.append(f"    今回 スコア {t(d['score'])}  ミス {t(d['miss_count'])}  {t(d['clear_type'])}  "
                     f"オプション {t(d['option'])}  速度 {t(d['play_speed'])}  ノーツ {t(c['notes'])}")
        lines.append('    判定 ' + ' / '.join(t(j[k]) for k in ('pgreat', 'great', 'good', 'bad', 'poor')) +
                     f"  FAST {t(tm['fast'])}  SLOW {t(tm['slow'])}  COMBO BREAK {t(d['combo_break'])}")
    lines.append(f"    ベスト スコア {t(b['score'])}  ミス {t(b['miss_count'])}  {t(b['clear_type'])}")
    return '\n'.join(lines)


class Recognizer:
    """取得、認識、確定までをまとめて行う。決まった1つのスレッドから使う。"""

    def __init__(self, make_source, reader, session=None, clock=time.monotonic):
        self.make_source, self.reader, self.session, self.clock = make_source, reader, session or Session(), clock
        self.source = self.frame = self.screen = None
        self.other_since = None  # リザルトでも選曲でもない画面が始まった時刻

    def step(self):
        """画面を1回読み、配信してよい状態の Screen（取得できていなければ None）を返す。"""
        if self.source is None:
            self.source = self.make_source()
        frame = self.source.read()
        if frame is None:
            self.screen = None
        elif frame is not self.frame:
            self.screen = self.reader.read(frame)
        self.frame = frame  # 画面に変化がなければ、前の結果をそのまま使う
        now = self.clock()
        if self.screen is None or self.screen.kind is not None:
            self.other_since = None
        elif self.other_since is None:
            self.other_since = now
        return self.session.update(self.screen, now)

    @property
    def playing(self):
        """プレー中とみなすか。読み込み中やメニューなど、読むもののない画面も含む。"""
        return self.other_since is not None and self.clock() - self.other_since >= PLAYING_AFTER

    def close(self):
        if self.source is not None:
            self.source.close()
            self.source = None


async def run(recognizer, server, interval, log=None, recorder=None, play_interval=0):
    """読み取りを繰り返し、変化を配信する。プレー中は play_interval まで間隔を広げる。"""
    loop = asyncio.get_running_loop()
    with ThreadPoolExecutor(1) as thread:  # 認識の間も、配信は止めない
        try:
            while True:
                started = loop.time()
                try:
                    screen = await loop.run_in_executor(thread, recognizer.step)
                except (OSError, cv2.error) as e:
                    # ウィンドウを閉じた瞬間など。取得元を作り直して続ける
                    print(f'画面の取得に失敗しました。やり直します: {e}', file=sys.stderr, flush=True)
                    await loop.run_in_executor(thread, recognizer.close)
                    await asyncio.sleep(1)
                    continue
                messages = [m for m in (server.publish(topic, data) for topic, data in screen_events(screen)) if m]
                for message in messages if log else ():
                    log(message)
                if recorder:
                    await loop.run_in_executor(thread, recorder.add, recognizer.frame, messages)
                wait = max(interval, play_interval) if recognizer.playing else interval
                await asyncio.sleep(max(0.01, wait - (loop.time() - started)))
        finally:
            await asyncio.shield(loop.run_in_executor(thread, recognizer.close))


async def serve(args):
    if args.images:
        from inf_capture.images import ImageSource
        def make_source():
            return ImageSource(args.images, args.seconds)
    else:
        from inf_capture.window import WindowSource
        def make_source():
            return WindowSource(args.window) if args.window else WindowSource()
    finder = song_finder()
    if finder is None:
        print('曲名の一覧 (data/songs.json) がないので、曲名は不明になります', file=sys.stderr)
    recognizer = Recognizer(make_source, ScreenReader(load_templates(TEMPLATES), finder))
    publisher = Publisher('mock' if args.images else 'live', load_layout()['layout_version'])
    async with ApiServer(publisher, args.port, args.allow_origin) as server:
        print(f'ws://{HOST}:{server.port}{PATH} で配信中（表示の確認: http://{HOST}:{server.port}/ 、終了: Ctrl+C）', flush=True)
        recorder = Recorder(args.save, args.save_others) if args.save else None
        if recorder:
            print(f'読み取り結果と画像の保存先: {recorder.folder.resolve()}', flush=True)
        await run(recognizer, server, args.interval, lambda m: print(detail(m), flush=True), recorder,
                  args.play_interval)


def main():
    p = argparse.ArgumentParser(prog='python -m inf_api.live', description='ゲーム画面を読み、結果を配信する')
    p.add_argument('--images', nargs='+', metavar='画像', help='ゲームの代わりに、画像ファイルを順番に読む')
    p.add_argument('--seconds', type=positive, default=3.0, help='--images で、1枚を見せる秒数')
    p.add_argument('--save', nargs='?', const=RECORDINGS, metavar='フォルダ',
                   help='読み取り結果と、リザルト・選曲の画像を残す。場所を省略すると local/recordings')
    p.add_argument('--save-others', action='store_true',
                   help='--save で、プレー中などほかの画面も15秒ごとに残す（リザルトの見逃しを調べるとき）')
    p.add_argument('--window', help='読むウィンドウのタイトル（完全一致）。省略するとINFINITAS')
    p.add_argument('--interval', type=positive, default=0.2, help='画面を読む間隔（秒）。既定は0.2')
    p.add_argument('--play-interval', type=positive, default=1.0,
                   help='プレー中に画面を読む間隔（秒）。既定は1。--interval より短くはならない')
    p.add_argument('--port', type=int, default=PORT)
    p.add_argument('--allow-origin', action='append', default=[], metavar='ORIGIN',
                   help='接続を許すWebページ（例 http://localhost:5173）。複数指定できる')
    args = p.parse_args()
    if args.save_others and not args.save:
        p.error('--save-others は --save と一緒に使ってください')
    # ゲームの邪魔をしないように、優先度を下げ、同時に使うCPUを1つに抑える
    cv2.setNumThreads(1)
    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), BELOW_NORMAL_PRIORITY_CLASS)
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as e:
        p.exit(1, f'{e}\n')


if __name__ == '__main__':
    main()

"""記録した結果を再生する模擬サーバー。ゲームも認識部分もなしで、連携ツールを作るために使う。

python -m inf_api.mock [記録.jsonl]    省略すると、付属の架空の記録を繰り返し再生する

記録は1行に1つの {"after_ms": 前の行からの待ち時間, "type": トピック, "data": 内容} 。
"""
import argparse
import asyncio
import json
from pathlib import Path

from .events import TOPICS, Publisher
from .server import HOST, PATH, PORT, ApiServer

SAMPLE = Path(__file__).parent / 'sample.jsonl'


def load_recording(path):
    rows = []
    for n, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        if line.strip():
            try:
                row = json.loads(line)
                rows.append((float(row['after_ms']), row['type'], row['data']))
                if row['type'] not in TOPICS or not isinstance(row['data'], dict) or rows[-1][0] < 0:
                    raise ValueError(row['type'])
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(f'{path} の{n}行目を読めません: {e!r}') from e
    if not rows:
        raise ValueError(f'{path} に記録がありません')
    return rows


async def play(server, rows, speed=1.0, log=None):
    for after_ms, topic, data in rows:
        await asyncio.sleep(after_ms / 1000 / speed)
        message = server.publish(topic, data)
        if message and log:
            log(message)


def summary(message):
    d = message['data']
    if message['type'] == 'screen':
        text = f"kind={d['kind']} capture_ready={d['capture_ready']}"
    elif not d['active']:
        text = 'inactive'
    elif not d['chart']:
        text = str(d['item'])
    else:
        score = d.get('score') or d['best']['score']
        text = f"{d['chart']['title']['value']} score={score['value']} ({score['status']})"
    return f"{message['type']:7} #{message['sequence']:<4} {text}"


async def run(args):
    rows = load_recording(args.recording)
    async with ApiServer(Publisher('mock', 'mock'), args.port, args.allow_origin) as server:
        print(f'ws://{HOST}:{server.port}{PATH} で配信中（表示の確認: http://{HOST}:{server.port}/ 、終了: Ctrl+C）', flush=True)
        while True:
            await play(server, rows, args.speed, lambda m: print(summary(m), flush=True))
            if args.once:
                await asyncio.Event().wait()  # 最後の状態のまま待つ
            await asyncio.sleep(1 / args.speed)


def positive(text):
    value = float(text)
    if not 0 < value < float('inf'):
        raise argparse.ArgumentTypeError('0より大きい数を指定してください')
    return value


def main():
    p = argparse.ArgumentParser(prog='python -m inf_api.mock', description='記録した結果を再生する模擬サーバー')
    p.add_argument('recording', nargs='?', default=SAMPLE, help='記録 (JSON Lines)。省略すると付属の架空の記録')
    p.add_argument('--port', type=int, default=PORT)
    p.add_argument('--speed', type=positive, default=1.0, help='再生の速さ。2で2倍')
    p.add_argument('--once', action='store_true', help='1回だけ再生し、最後の状態で待つ')
    p.add_argument('--allow-origin', action='append', default=[], metavar='ORIGIN',
                   help='接続を許すWebページ（例 http://localhost:5173）。複数指定できる')
    try:
        asyncio.run(run(p.parse_args()))
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as e:
        p.exit(1, f'{e}\n')


if __name__ == '__main__':
    main()

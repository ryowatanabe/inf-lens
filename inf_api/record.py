"""画像を読んだ結果から、模擬サーバー用の記録を作る。

python -m inf_api.record 出力.jsonl 画像.png [画像.png …]

自分のスコアが入るので、出力は local/recordings/ など公開しない場所に置く。
"""
import json
import sys

from inf_lens.__main__ import TEMPLATES, song_finder
from inf_lens.reader import ScreenReader
from inf_lens.result import load_templates
from inf_lens.samples import load_image

from .events import screen_events

INTERVAL_MS = 2000


def main(args):
    if len(args) < 2 or not args[0].endswith('.jsonl'):
        sys.exit(__doc__)
    reader = ScreenReader(load_templates(TEMPLATES), song_finder())
    with open(args[0], 'w', encoding='utf-8', newline='\n') as f:
        for path in args[1:]:
            for n, (topic, data) in enumerate(screen_events(reader.read(load_image(path, any_size=True)))):
                f.write(json.dumps({'after_ms': 0 if n else INTERVAL_MS, 'type': topic, 'data': data},
                                   ensure_ascii=False) + '\n')
    print(f'{len(args) - 1}枚から記録を作りました: {args[0]}')


if __name__ == '__main__':
    main(sys.argv[1:])

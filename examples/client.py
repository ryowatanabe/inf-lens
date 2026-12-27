"""受信の例。確定したスコアだけを表示する。

先に python -m inf_api.mock を動かしておく。必要なライブラリは websockets だけ。
"""
import json

from websockets.sync.client import connect

with connect('ws://127.0.0.1:8790/api/v0?topics=result') as ws:
    for text in ws:
        message = json.loads(text)
        data = message['data']
        if not data['active']:
            continue
        score, title = data['score'], data['chart']['title']
        if score['status'] == 'confirmed':
            print(f"{title['value'] or '（曲名不明）'}: {score['value']}")
        else:
            print('スコアの確定を待っています')

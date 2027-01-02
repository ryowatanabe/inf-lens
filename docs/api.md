# ローカルAPI（v0、開発中）

INFINITASの画面を読んだ結果を、同じPCのツールへWebSocketで配信する。**v0の間は、予告なく形が変わることがある。**

- **本物のサーバー** `python -m inf_api.live`: INFINITASのウィンドウを読んで配信する。
- **模擬サーバー** `python -m inf_api.mock`: 記録を再生する。連携ツールの開発用。

どちらも形式と接続方法は同じ。同じポートを使うので、同時に動かすときは片方に `--port` を付ける。

コマンドの `python` は、仮想環境の `.venv\Scripts\python` を指す（用意のしかたは [README](../README.md)）。

## 模擬サーバーで試す

ゲーム、認識用のデータ、OpenCVは要らない。必要なライブラリは `websockets` だけ（`inf_api/requirements.txt`）。

```powershell
python -m inf_api.mock
```

- 付属の架空の記録（約50秒）を繰り返し再生する。http://127.0.0.1:8790/ を開くと、届いた値を確認できる。
- `--speed 2`（2倍速）、`--once`（1回だけ再生し、最後の状態で待つ。終了はCtrl+C）、`--port 8791`、`--allow-origin http://localhost:5173`（自作のWebページから接続）を指定できる。
- 受信の例は `examples/client.py`。
- 付属の記録には、選曲、フォルダ、確定までの保留、途中落ち、曲名が不明、検算の不成立、映像の取得失敗が入っている。

自分の画像から記録を作ることもできる（認識部分の準備が必要）。自分のスコアが入るので `local/recordings/` に置く。

```powershell
python -m inf_api.record local/recordings/session.jsonl 画像1.png 画像2.png
python -m inf_api.mock local/recordings/session.jsonl
```

## 本物のサーバーを使う

`python -m inf_api.live` で起動する。必要なデータは付属する。ゲームは後から起動してもよい。

- ゲームのウィンドウがほかのウィンドウに隠れていても読める。**最小化している間は読めない**（`capture_ready` が `false` になる）。
- 画面の縦横比は16:9。高さ720以上を推奨（それより小さいと、検算できない値は確定しない）。
- `--images 画像1.png 画像2.png` を付けると、ゲームの代わりに画像を順番に読む。このときの `source` は `mock`。

## 接続

`ws://127.0.0.1:8790/api/v0`

- `?topics=result` や `?topics=screen,result` で受け取る種類を選べる。省略するとすべて。
- 接続した直後に各トピックの現在の状態が届き、その後は変化したときだけ届く。
- `{"type":"request_snapshot"}` を送ると、現在の状態をもう一度受け取れる（0.5秒に1回まで。それより早い要求は無視する）。ほかの内容を送ると切断される。書き込みの命令はない。
- 同じPCからだけ接続できる。ブラウザーからの接続は、サーバー自身のページと `--allow-origin` で許可したページだけ。

## メッセージ

```json
{"type": "result", "event_id": "8f0c1d2e3a4b-result-3", "session_id": "8f0c1d2e3a4b", "sequence": 3,
 "timestamp_ms": 1798340000000, "schema_version": "0.1", "source": "mock", "game": "beatmania IIDX INFINITAS",
 "game_version": null, "data_version": "mock", "data": {}}
```

| 項目 | 意味 |
|---|---|
| `type` | `screen`、`select`、`result` |
| `event_id` | 通知のID。つなぎ直すと同じ通知が届くことがあるので、これで重複を除く |
| `session_id`、`sequence` | サーバーを起動するたびに変わるIDと、その中でのトピックごとの連番 |
| `timestamp_ms` | 状態が変わった時刻（Unixミリ秒） |
| `source` | `live`（本物）か `mock`（模擬）。**スコアを保存するツールは `mock` を保存しないこと** |
| `game_version`、`data_version` | ゲームの版（分からなければ `null`）と、認識用データの版 |

すべての項目の定義は `inf_api/event.schema.json`（サーバーの `/event.schema.json` でも取得できる）。知らない項目は無視すること。

## 値の読み方

画面から読んだ値は、どれも次の形をしている。

```json
{"value": 2219, "status": "confirmed", "reason": null, "checks": ["pg_gr_sum"], "failed_checks": []}
```

| `status` | 意味 |
|---|---|
| `confirmed` | 同じ読みが1秒以上続き、検算などの裏付けがあるか、画像の照合で読み続けられた。保存してよい |
| `pending` | 読めたが、裏付けがない。表示するなら確定と区別する |
| `unknown` | 読めなかった。`value` は必ず `null` |

`checks` は確定の根拠。`stable` は、同じ読みが続いたこと。根拠が `stable` だけの値は、検算で裏付けた値より弱い。
曲名は `stable` だけでは確定しない。画面に入ってから約1秒は、すべての値が `pending` になる。
確定した値も、まれに後から訂正が届くことがある。記録するツールは、同じリザルトの間は最後に届いた値を使う。

`value` が `null` のときの `reason`:

| `reason` | 意味 |
|---|---|
| `no_value` | 画面に「—」と表示されている（途中落ちや、A-SCRで完走したときのミスカウントなど）。`confirmed` にもなる |
| `not_displayed` | 表示そのものがない（オプションの欄がないなど） |
| `null` | 読めなかった |

**`null` を0として扱わないこと。** `not_displayed` も「オプションなし」とは限らない。
項目ごとに確定するので、スコアが確定でも曲名が不明のことがある。記録するツールは、使う項目がすべて `confirmed` かを確かめる。

## トピック

### `screen`

`capture_ready`（映像を取得できているか）、`kind`（`select`、`result`、どちらでもなければ `null`）、`play_side`（`1P`、`2P`、`null`）。
プレー中の画面はまだ判定しないので `null` になる。

### `select`

選曲画面でなければ `{"active": false}`。選曲画面では:

- `item`: `song`、`folder`、不明なら `null`。`song` 以外では `chart` と `best` が `null`
- `chart`: 選んでいる譜面。ノーツ数は選曲画面に出ないので、常に不明
- `best`: 自己ベスト（`score`、`miss_count`、`clear_type`）

### `result`

リザルト画面でなければ `{"active": false}`。リザルト画面では:

- `chart`、`best`: 選曲と同じ形。`best` は画面の「ベストスコア」の列
- `score`、`miss_count`、`clear_type`: 今回の結果
- `judge`: `pgreat`、`great`、`good`、`bad`、`poor`
- `timing`: `fast`、`slow`
- `combo_break`、`option`（画面の表示のまま。例 `RAN/RAN`、`MIR/OFF,FLIP`）
- `play_speed`: 曲の速度を変えたときの倍率（画面の「PLAY SPEED」。例 `0.9`）。表示がなければ `value` は `null`、`reason` は `not_displayed`

**速度を変えたプレーのスコアを、通常のスコアと混ぜないこと。** `play_speed` に値があれば、速度を変えたプレー。
`not_displayed` は、ふつうは通常の速度だが、表示が出る前の可能性もあるので、`unknown` のまま確定しない。
`reason` も `null` なら、表示はあるらしいが読めていない。通常の速度とみなさないこと。

同じリザルトでも、値が確定するたびに届く。同じ曲を続けてプレーしたかどうかは、間に `{"active": false}` が入ることで見分ける。

### 譜面 `chart`

| 項目 | 値 |
|---|---|
| `song_id` | 曲名から計算したID。曲名が不明なら `null` |
| `title` | 曲名（公式CSVの表記） |
| `style` | `SP`、`DP`、`DP BATTLE`。`DP BATTLE` になるのはリザルトだけで、選曲では `DP` のまま |
| `difficulty` | `BEGINNER`、`NORMAL`、`HYPER`、`ANOTHER`、`LEGGENDARIA` |
| `level`、`notes` | レベル（1〜12）とノーツ数 |

譜面は `song_id`、`style`、`difficulty` の組で区別する。`song_id` は `title` が保留なら確定ではない。
空白と全角・半角の違いでは変わらないが、曲名そのものが変われば `song_id` も変わる。

`clear_type` は `NO_PLAY`、`FAILED`、`ASSIST_CLEAR`、`EASY_CLEAR`、`CLEAR`、`HARD_CLEAR`、`EX_HARD_CLEAR`、`FULL_COMBO`。

## 記録の形式

模擬サーバーが読むファイルは、1行に1つのJSON。`data` は上の各トピックの内容と同じ。

```json
{"after_ms": 1500, "type": "screen", "data": {"capture_ready": true, "kind": null, "play_side": null}}
```

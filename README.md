# inf-lens

beatmania IIDX INFINITAS の画面を読み取り、結果を同じPCのツールへ配信するプログラム。**開発中**で、形式や使い方は予告なく変わる。

- リザルト画面: 曲名、譜面、スコア、判定数、FAST/SLOW、ミスカウント、クリアタイプ、オプション、自己ベスト
- 選曲画面: 曲名、譜面、自己ベスト
- 値ごとに「確定・保留・不明」を付ける。間違った値を確定しないことを、読める割合より優先する
- ゲームのメモリは参照せず、画面だけを読む

非公式のツールで、株式会社コナミアミューズメントとは関係がない。

## すぐ試す（ゲーム不要）

付属の架空の記録を配信する模擬サーバーは、これだけで動く。

```powershell
python -m pip install -r inf_api/requirements.txt
python -m inf_api.mock
```

http://127.0.0.1:8790/ を開くと、届いた値を確認できる。連携ツールの作り方は [docs/api.md](docs/api.md)。

## ゲーム画面を読む

**文字の見本は付属しない。** 自分のゲーム画面の画像と、その正解から作る必要がある。
環境と画像の用意は [docs/development.md](docs/development.md) を参照。

```powershell
python -m inf_lens build local/samples   # 文字の見本を作る
python -m inf_lens songs 公式CSV          # 曲名マスタを作る
python -m inf_api.live                   # INFINITASのウィンドウを読んで配信する
```

## フォルダ構成

| 場所 | 内容 |
|---|---|
| `inf_lens/` | 認識。画像を受け取り、結果を返す。画面の取得や通信を含まない |
| `inf_capture/` | ゲーム画面の取得 |
| `inf_api/` | 結果の配信、模擬サーバー、メッセージの形式 |
| `examples/` | 受信する側の例 |
| `tests/` | 画像なしで動くテスト |
| `experiments/` | 認識の評価と実験。手元の画像が必要 |
| `docs/` | 資料 |
| `local/` | 手元だけに置くデータ。コミットされない |

## 資料

- [ローカルAPI](docs/api.md)
- [設計](docs/design.md)
- [認識の仕組みと評価](docs/recognition.md)
- [数字の照合方式の比較](docs/digit-matching.md)
- [開発の手引き](docs/development.md)
- [依存ライブラリのライセンス](docs/licenses.md)

## ライセンス

コードと資料は [MIT License](LICENSE)。依存ライブラリのライセンスは [docs/licenses.md](docs/licenses.md)。

ゲームの画面、名称、曲名などの権利は、それぞれの権利者にある。このライセンスの対象ではない。
自分のゲーム画面から作った文字の見本も、ゲームの画像を含むので、配布しないこと。

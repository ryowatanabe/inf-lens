# inf-lens

beatmania IIDX INFINITAS の画面を読み取り、結果を同じPCのツールへ配信するプログラム。**開発中**で、形式や使い方は予告なく変わる。

- リザルト画面: 曲名、譜面、スコア、判定数、FAST/SLOW、ミスカウント、クリアタイプ、オプション、速度変更（PLAY SPEED）、自己ベスト
- 選曲画面: 曲名、譜面、自己ベスト
- 値ごとに「確定・保留・不明」を付ける。間違った値を確定しないことを、読める割合より優先する
- ゲームのメモリは参照せず、画面だけを読む

非公式のツールで、株式会社コナミアーケードゲームスとは関係がない。

## 準備

Windows 11とPython 3.13を推奨（Python 3.12以上が必要）。ほかのPython環境に影響しないように、仮想環境（`.venv`）を作り、その中で実行する。
PowerShellで、このリポジトリのフォルダを開いて、最初に1回だけ行う。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install pip==26.3.1
Copy-Item pip.ini .venv\pip.ini
.venv\Scripts\python -m pip install -r requirements.txt
```

- `pip.ini` は、公開から7日たっていない版のライブラリを入れないための設定（理由は [開発の手引き](docs/development.md)）。
- 以後のコマンドは、`python` の代わりに `.venv\Scripts\python` を使う。仮想環境を有効にする操作（activate）は要らない。
- ほかの資料に `python …` と書いてあるコマンドも、同じように読み替える。
- `.venv` はコミットされない。フォルダを移動したときや、うまく動かないときは、`.venv` を消して作り直す。

## すぐ試す（ゲーム不要）

付属の架空の記録を配信する模擬サーバーを動かす。

```powershell
.venv\Scripts\python -m inf_api.mock
```

http://127.0.0.1:8790/ を開くと、届いた値を確認できる。連携ツールの作り方は [docs/api.md](docs/api.md)。

## ゲーム画面を読む

```powershell
.venv\Scripts\python -m inf_api.live
```

INFINITASのウィンドウを読んで配信する。ゲームは後から起動してもよい。
必要なデータ（文字の見本、曲名の一覧、OCRのモデル）は [data/](data/README.md) に付属する。

## フォルダ構成

| 場所 | 内容 |
|---|---|
| `inf_lens/` | 認識。画像を受け取り、結果を返す。画面の取得や通信を含まない |
| `inf_capture/` | ゲーム画面の取得 |
| `inf_api/` | 結果の配信、模擬サーバー、メッセージの形式 |
| `data/` | 実行に必要なデータ |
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

コードと資料は [MIT License](LICENSE)。依存ライブラリと同梱のOCRモデルのライセンスは [docs/licenses.md](docs/licenses.md)。

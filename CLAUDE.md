# inf-lens

beatmania IIDX INFINITAS の画面を読み取り、結果を同じPCのツールへ配信する。公開リポジトリ。
会話、資料、コミットメッセージは日本語で書く。

## 必ず守ること

- 間違った値を確定しないことを、読める割合より優先する。
- 認識には、利用者と同じ同梱の `data/` だけを使う。手元だけのデータで良くする仕組みは作らない。
- ゲーム画面、個人のスコア、公式CSVは `local/` に置き、コミットしない。
- 正解データは人が確認する。認識結果をそのまま正解にしない。
- ライブラリは公開から7日以上たった版だけを入れる。GPLのものは使わない。
- コミット、プッシュ、PRの作成は、指示を受けてから行う。マージは利用者が行う。

## 作業場所

Claude Codeのクラウドセッション（Linux。`CLAUDE_CODE_REMOTE` が `true`）では、この節と「片付け」の代わりに「クラウドセッション」に従う。

ファイルを変える作業は、1件ごとに、最新の `origin/main` から作ったワークツリーで行う。
本体のフォルダでは、ブランチの切り替えも編集もしない。調べるだけなら本体でよい。

最初に、ワークツリーの中に専用の `.venv` を作る。ほかの場所の `.venv` は使わない。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install pip==26.3.1
Copy-Item pip.ini .venv\pip.ini
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

`local/` は本体にしかない。大きいのでコピーせず、本体のものをパスで渡す。

```powershell
$main = Split-Path (git rev-parse --path-format=absolute --git-common-dir)
.venv\Scripts\python experiments/evaluate_result.py "$main\local\samples"
.venv\Scripts\python -m inf_api.live --save "$main\local\recordings"
```

- 残したい記録や画像は本体の `local/` に置く。ワークツリーの中のものは、片付けると消える。

## クラウドセッション

PowerShellは要らない。bashを使い、資料の `.venv\Scripts\python` は `.venv/bin/python` に読み替える。
セッションごとに専用のクローンがあるので、ワークツリーは作らず、指定されたブランチでそのまま作業する。

最初に、リポジトリのフォルダで次を実行する。`.venv` がすでにあっても、そのまま実行してよい。

```bash
[ -x .venv/bin/python ] || python3.13 -m venv .venv
.venv/bin/python -m pip install -q pip==26.3.1
cp pip.ini .venv/pip.conf   # Linuxでは pip.conf という名前でないと効かない
.venv/bin/python -m pip install -q -r requirements-dev.txt
.venv/bin/python -m unittest discover tests
```

- `local/` とゲームがないので、`experiments/`、`build`、`rebuild`、`inf_api.live`、実機での確認はできない。画像を送ってもらったり、コミットしたりして補わない。
- 認識を変えたときは、評価が済んでいないことを報告し、利用者のPCで動かすコマンドを示す。評価が済むまで完了としない。
- コンテナは消える。作業が終わったら、未コミットの変更があることを伝え、コミットとプッシュの指示を求める。

## 片付け

PRのマージを確認したら、そのセッションで作ったワークツリーと手元のブランチを、確認なしで削除してよい。

- 先に `git status --ignored` を見て、残したい記録や画像があれば本体の `local/` に移す。
- `git worktree remove` と `git branch -d` を使う。拒否されたら強制（`--force`、`-D`）せず、理由を報告する。
- 未マージのもの、ほかのセッションが作ったものは、指示なしに削除しない。

## 並行作業で気をつけること

- 次の作業は、同時に1つだけにする。
  - `data/templates.npz` の更新（`build`、`rebuild`）
  - `local/samples/` の正解CSVの編集
  - 実機での確認
- `templates.npz` が競合したら、`main` の版を採用して `build` をやり直す。
- サーバーを同時に動かすときは `--port` を変える（既定は8790）。
- 評価は複数のプロセスを使うので、同時に動かさない。
- 高負荷のときにテストが失敗したら、単独でもう一度動かす。結果は両方報告する。

## 完了の条件

- テストが通る（`.venv\Scripts\python -m unittest discover tests`。クラウドでは `.venv/bin/python`）。
- 認識を変えたら、関係する `experiments/evaluate_*.py` で誤った確定が0件である。
- 見本を足したら、目的のものだけが増え、余計なものが写っていない。
- 動作、形式、評価結果が変わったら、同じPRで資料も直す。
- 実機で確かめていないことは、そう報告する。

## 資料（必要なときに読む）

- 環境、見本の更新、評価: `docs/development.md`
- 設計の方針: `docs/design.md`
- 認識の仕組みと評価結果: `docs/recognition.md`
- APIの形式: `docs/api.md`（変えるときは `inf_api/event.schema.json` も）
- ライセンス: `docs/licenses.md`

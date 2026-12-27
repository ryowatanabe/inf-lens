# 開発の手引き

## 環境の用意

Windows 11、Python 3.13を推奨。曲名を読むには、Windowsに日本語のOCR機能が必要。
模擬サーバーだけなら `inf_api/requirements.txt` で足りる。

仮想環境の作り方は [README](../README.md) の「準備」のとおり。この資料の `python` は、仮想環境の `.venv\Scripts\python` を指す。

テストも動かすなら、`requirements.txt` の代わりに `requirements-dev.txt` を入れる。

### ライブラリの版（クールダウン）

公開直後の版は入れない。**公開から7日以上たった版だけ**を対象にする（依存先のライブラリとpip自身も同じ）。
設定は `pip.ini` にあり、`.venv\pip.ini` にコピーすると効く。古いpipはこの設定を無視するため、先にpipを更新する。

緊急の脆弱性修正などで7日を待てない場合は、理由を確認してから個別に例外とする。

## 手元のデータ（`local/`）

ゲーム画面、個人のスコア、公式CSV、曲名の画像は**公開しない**。すべて `local/` に置く。`local/` はコミットされない。
公開するのは、実行に必要な `data/` の2つのファイルだけ（次の節）。

```text
local/
  samples/
    result/  select/  play/     ゲーム画面（1920×1080の無劣化PNG）
    labels.csv                  リザルト画面の正解
    select_labels.csv           選曲画面の正解
    *_score.csv                 公式サイトのスコアCSV
  data/
    titles.npz                  登録した曲名の画像と譜面（なくても動く）
  recordings/                   本物のゲームを読んだ記録
```

- 画像は無加工のものを使う。切り抜いた画像や、チャット・SNSを通した画像は使えない。
- 正解は人が確認する。認識結果をそのまま正解にしない。
- 表示のない項目は空欄、「—」と表示された項目は `-` と書く。CSVの列は次のとおり（`side` は `1P` か `2P`、`play_mode` は `SP` か `DP`）。

```text
labels.csv         file,side,background,capture,game_version,title,difficulty,level,notes,best_score,score,best_miss,miss,pgreat,great,good,bad,poor,fast,slow,combo_break,option,play_mode,best_clear,clear
select_labels.csv  file,side,title,play_mode,difficulty,level,levels,best_score,best_miss,best_clear
```

## 同梱データ（`data/`）の更新

```powershell
python -m inf_lens songs 公式CSV          # data/songs.json を作る
python -m inf_lens build local/samples   # data/templates.npz と local/data/titles.npz を作る（約20秒。songs の後に行う）
```

- `data/templates.npz` に入るのは、数字、固定の語、画面の見出しと、**OCRで曲名を確定できなかった曲だけ**の曲名の輪郭と譜面。`build` が画像を実際に読んで選ぶ。
- 登録した全曲の分は、公開しない `local/data/titles.npz` に入る。あれば使い、登録した曲を速く読める。
- 見本の種類を足したら、コミットする前に `data/templates.npz` の中身を見て、DJ NAMEなど余計なものが写っていないことを確かめる。

## テストと評価

```powershell
python -m unittest discover tests                    # 画像もゲームも不要
python experiments/evaluate_result.py local/samples   # リザルトの評価。ほかの evaluate_*.py も同じ使い方
```

認識を変えたら、テストに加えて `experiments/evaluate_*.py` を動かし、**誤った値を確定した例が0件**であることを確かめる。

## 公開するときに守ること

- `local/` の中身と、ゲーム画面の切り抜きをコミットしない。例外は `data/` の2つのファイルだけ。あとで消しても履歴に残る。
- ほかのツールのコード・辞書・見本を取り込まない。必要なら、ライセンスを確かめるか、作者に許可を得る。
- ライブラリを足したら、ライセンスを確かめて [licenses.md](licenses.md) に書く。GPLのものは使わない。

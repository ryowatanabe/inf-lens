# 開発の手引き

## 環境の用意

Windows 11、Python 3.13を推奨。曲名を読むには、Windowsに日本語のOCR機能が必要。
模擬サーバーだけなら `inf_api/requirements.txt` で足りる。

公開直後の版は入れない。**公開から7日以上たった版だけ**を対象にする（依存先のライブラリとpip自身も同じ）。
設定は `pip.ini` にある。仮想環境を作ったら、ライブラリを入れる前に反映する。古いpipはこの設定を無視するため、先に更新する。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install pip==26.3.1
Copy-Item pip.ini .venv\pip.ini
.venv\Scripts\python -m pip install -r requirements.txt
```

テストも動かすなら、`requirements.txt` の代わりに `requirements-dev.txt` を入れる。

緊急の脆弱性修正などで7日を待てない場合は、理由を確認してから個別に例外とする。

## 手元のデータ（`local/`）

ゲーム画面と個人のスコア、そこから作ったデータは**公開しない**。すべて `local/` に置く。`local/` はコミットされない。

```text
local/
  samples/
    result/  select/  play/     ゲーム画面（1920×1080の無劣化PNG）
    labels.csv                  リザルト画面の正解
    select_labels.csv           選曲画面の正解
    *_score.csv                 公式サイトのスコアCSV
  data/
    templates.npz               文字の見本。python -m inf_lens build local/samples で作る
    songs.json                  曲名マスタ。python -m inf_lens songs 公式CSV で作る
  recordings/                   本物のゲームを読んだ記録
```

- 画像は無加工のものを使う。切り抜いた画像や、チャット・SNSを通した画像は使えない。
- 正解は人が確認する。認識結果をそのまま正解にしない。
- 表示のない項目は空欄、「—」と表示された項目は `-` と書く。CSVの列は次のとおり（`side` は `1P` か `2P`、`play_mode` は `SP` か `DP`）。

```text
labels.csv         file,side,background,capture,game_version,title,difficulty,level,notes,best_score,score,best_miss,miss,pgreat,great,good,bad,poor,fast,slow,combo_break,option,play_mode,best_clear,clear
select_labels.csv  file,side,title,play_mode,difficulty,level,levels,best_score,best_miss,best_clear
```

## テストと評価

```powershell
python -m unittest discover tests                    # 画像もゲームも不要
python experiments/evaluate_result.py local/samples   # リザルトの評価。ほかの evaluate_*.py も同じ使い方
```

認識を変えたら、テストに加えて `experiments/evaluate_*.py` を動かし、**誤った値を確定した例が0件**であることを確かめる。

## 公開するときに守ること

- `local/` の中身と、ゲーム画面の切り抜きをコミットしない。あとで消しても履歴に残る。
- ほかのツールのコード・辞書・見本を取り込まない。必要なら、ライセンスを確かめるか、作者に許可を得る。
- ライブラリを足したら、ライセンスを確かめて [licenses.md](licenses.md) に書く。GPLのものは使わない。

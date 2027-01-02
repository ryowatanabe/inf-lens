# 開発の手引き

## 環境の用意

Windows 11、Python 3.13を推奨。固定したライブラリの版は、Python 3.12以上を必要とする。
模擬サーバーだけなら `inf_api/requirements.txt` で足りる。

仮想環境の作り方は [README](../README.md) の「準備」のとおり。この資料の `python` は、仮想環境の `.venv\Scripts\python` を指す。

テストも動かすなら、`requirements.txt` の代わりに `requirements-dev.txt` を入れる。

Claude Codeのクラウドセッション（Linux）でも、認識とAPIのコードの変更とテストはできる。手順と、できないことは [CLAUDE.md](../CLAUDE.md) の「クラウドセッション」。

### ライブラリの版

どの環境でも同じ結果になるように、`requirements*.txt` で**依存先も含めて版を固定する**（`==`）。

版を上げるときや、ライブラリを足すときは、次の順に行う。

1. `requirements-dev.txt` を入れた `.venv` で `python -m pip install --upgrade 名前` を実行する。
2. `python -m pip check` で、依存関係に矛盾がないことを確かめる。
3. `python -m pip freeze` の版を `requirements*.txt` に写す。新しく入った依存先も書き、`sys_platform` の条件は残す。
4. `.venv` を作り直し、テストと評価を行う。
5. pip自身の版を上げるときは、README、`CLAUDE.md`、`.github/workflows/test.yml` の版もそろえる。
6. [licenses.md](licenses.md) の版とライセンスを直す。

#### クールダウン

公開直後の版は入れない。**公開から7日以上たった版だけ**を対象にする（依存先のライブラリとpip自身も同じ）。
設定は `pip.ini` にあり、`.venv\pip.ini`（Linuxでは `.venv/pip.conf`）にコピーすると効く。古いpipはこの設定を無視するため、先にpipを更新する。

緊急の脆弱性修正などで7日を待てない場合は、理由を確認してから個別に例外とする。

## 手元のデータ（`local/`）

ゲーム画面、個人のスコア、公式CSVは**公開しない**。すべて `local/` に置く。`local/` はコミットされない。
公開するのは、実行に必要な `data/` のファイルだけ（次の節）。
ワークツリーには `local/` がない。この資料の `local/…` は、本体のフォルダのパスに読み替える（[CLAUDE.md](../CLAUDE.md) の「作業場所」）。

```text
local/
  samples/
    result/  select/  play/     ゲーム画面（1920×1080の無劣化PNG）
    labels.csv                  リザルト画面の正解
    select_labels.csv           選曲画面の正解
    *_score.csv                 公式サイトのスコアCSV
  recordings/                   本物のゲームを読んだ記録
```

- 画像は無加工のものを使う。切り抜いた画像や、チャット・SNSを通した画像は使えない。
- 正解は人が確認する。認識結果をそのまま正解にしない。
- オプションの先頭が `BATTLE` なら、画面の表示が「DP」でも `play_mode` は `DP BATTLE` と書く。ノーツ数がDPの譜面と違うため。
- `play_speed` は「PLAY SPEED」の表示（`0.90` のように小数2桁）。表示がなければ空欄。列がないCSVも使える。
- 表示のない項目は空欄、「—」と表示された項目は `-` と書く。CSVの列は次のとおり（`side` は `1P` か `2P`、`play_mode` は `SP`、`DP`、`DP BATTLE`）。

```text
labels.csv         file,side,background,capture,game_version,title,difficulty,level,notes,best_score,score,best_miss,miss,pgreat,great,good,bad,poor,fast,slow,combo_break,option,play_mode,best_clear,clear,play_speed
select_labels.csv  file,side,title,play_mode,difficulty,level,levels,best_score,best_miss,best_clear
```

## 同梱データ（`data/`）の更新

```powershell
python -m inf_lens songs 公式CSV          # data/songs.json を作る
python -m inf_lens build local/samples   # 足りない見本を data/templates.npz に足す（songs の後に行う）
```

- 未プレーの曲はCSVに載らない。載っていない曲は、曲名が不明になる。プレーしてからCSVを出力し直す。
- `build` は**今ある見本を変えず、足りないものだけを足す**。手元の画像が1枚だけでもよく、リザルトと選曲画面の片方だけでもよい。
- `data/templates.npz` に入るのは、数字、固定の語、画面の見出しと、**OCRで曲名を確定できなかった曲だけ**の曲名の輪郭と譜面。`build` が画像を実際に読んで選ぶ。
- 見本の種類を足したら、コミットする前に `data/templates.npz` の中身を見て、DJ NAMEなど余計なものが写っていないことを確かめる。

### 読めない曲を足す手順

1. 最新の `main` を取り込む。
2. 読めなかった画面の画像と正解を `local/samples/` に置く（上の「手元のデータ」）。
3. `build` を実行し、「足した見本」に目的の曲だけがあることを確かめる。「注意」が出たら、次の表のとおりにする。
4. テストと評価（次の節）を行い、`data/templates.npz` をコミットする。

| 注意の表示 | 意味と対応 |
|---|---|
| 見分けにくいので、同梱しません | 登録済みの曲と輪郭が似すぎていて、足すと両方とも読めなくなるおそれがある。その曲は足されない |
| 登録済みの譜面と違います | レベルかノーツ数が登録済みの値と違い、登録済みの値が残る。まず手元の正解を見直す。登録済みのほうが誤りなら `rebuild` で直す |

見分けにくさを調べるのは曲名だけ。レベルやオプションの語などを足したときは、今まで読めていた画像が読めることを評価で確かめる。

**`templates.npz` が競合したとき:** バイナリなので、gitでは統合できない。`main` の版を採用してから、`build` をやり直す。

```powershell
git checkout origin/main -- data/templates.npz
```

### 見本を作り直す

見本の形式を変えたときや、登録の誤りを直すとき、OCRで読めるようになった曲を外すときは、`build` の代わりに `rebuild` を使う。

```powershell
python -m inf_lens rebuild local/samples
```

- 手元に画像のある見本を作り直し、**画像のない見本（ほかの人が足した曲など）はそのまま残す**。残したものは画面に表示する。
- 既存の見本が変わるので、画像を多く持つ人が行い、評価で確かめる。形式を変えるときは、残した見本が新しい形式に合うかも確かめる。

## テストと評価

```powershell
python -m unittest discover tests                    # 画像もゲームも不要
python experiments/evaluate_result.py local/samples   # リザルトの評価。ほかの evaluate_*.py も同じ使い方
```

PRと `main` へのプッシュでは、GitHub Actions（`.github/workflows/test.yml`）がWindowsとLinuxでテストを動かす。
画像を使う評価と、本物のウィンドウの取得は含まれない。

認識を変えたら、テストに加えて `experiments/evaluate_*.py` を動かし、**誤った値を確定した例が0件**であることを確かめる。

## 公開するときに守ること

- `local/` の中身と、ゲーム画面の切り抜きをコミットしない。例外は `data/` のファイルだけ。あとで消しても履歴に残る。
- ほかのツールのコード・辞書・見本を取り込まない。必要なら、ライセンスを確かめるか、作者に許可を得る。
- ライブラリを足したら、ライセンスを確かめて [licenses.md](licenses.md) に書く。GPLのものは使わない。

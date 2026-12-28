# 同梱データ

実行に必要なデータ。更新のしかたは [開発の手引き](../docs/development.md) を参照。

| ファイル | 内容 | 作り方 |
|---|---|---|
| `templates.npz` | 数字、固定の語（CLEAR TYPE、ANOTHER など）、画面の見出しの輪郭。OCRでは確定できない一部の曲だけ、曲名の輪郭と譜面（レベル、ノーツ数）も含む | 自分のゲーム画面から `python -m inf_lens build` で追加。今ある見本は変わらない |
| `songs.json` | 収録曲の曲名とアーティスト名 | 公式サイトのスコアCSVから、`python -m inf_lens songs` でこの2つだけを取り出したもの |
| `ocr/` | 文字を読むモデル PP-OCRv6 small（`PP-OCRv6_small_rec.onnx`）と、その文字の一覧（`characters.txt`）、ライセンス文 | [PaddlePaddle の配布物](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx)の `inference.onnx` と、`inference.yml` の `character_dict` を1行1文字にしたもの |

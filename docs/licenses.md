# 依存ライブラリのライセンス

inf-lens のコードと資料は [MIT License](../LICENSE)。依存ライブラリはこのリポジトリに含まず、利用者が pip で入れる。
下の表は、2026-12-27に、導入した版のパッケージに書かれた内容で確認した。ライブラリを足したり更新したりしたら、この表も直す。

## 実行に必要なもの（`requirements.txt`）

| ライブラリ | 確認した版 | ライセンス | 用途 |
|---|---|---|---|
| numpy | 2.5.5 | BSD-3-Clause ほか（0BSD、MIT、Zlib、CC0-1.0） | 画像の計算 |
| opencv-python-headless | 5.1.0.95 | Apache-2.0（FFmpegを同梱。下記） | 画像処理 |
| RapidFuzz | 4.0.1 | MIT | 曲名のあいまい照合 |
| websockets | 17.4 | BSD-3-Clause | 結果の配信 |
| winrt-runtime | 4.2.1 | MIT | Windowsの機能の呼び出し |
| winrt-Windows.*（12個） | 4!10.0.28000.3231 ほか | MIT | OCRと画面の取得 |
| typing_extensions | 4.16.0 | PSF-2.0 | winrt-runtime の依存 |

## テストだけに必要なもの（`requirements-dev.txt`）

| ライブラリ | 確認した版 | ライセンス |
|---|---|---|
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| referencing | 0.37.0 | MIT |
| rpds-py | 2026.9.1 | MIT |
| attrs | 26.1.0 | MIT |

## exeなどにまとめて配るとき

今はソースだけを公開している。ライブラリごと配るときは、次を確かめる。

- 同梱するすべてのライブラリの、著作権表示とライセンス文を付ける。NumPyに入っているOpenBLASなども含む。
- opencv-python-headless には、LGPLのFFmpeg（`opencv_videoio_ffmpeg*.dll`）が入っている。動画の機能は使っていないので、外せるかを試す。外せなければLGPLの条件に従う。
- exe化のツール自体のライセンスを確かめる。PyInstallerはGPLだが、作ったexeには及ばない例外が付いている。

## ライブラリを足すとき

- MIT、BSD、Apache-2.0 などの、条件のゆるいものを選ぶ。
- GPLのライブラリ（PyQt6、obsws-python など）は使わない。組み込んで配ると、配布物全体にGPLの条件がかかる。
- LGPLのもの（PySide6 など）は、配るときの条件を確かめてから使う。

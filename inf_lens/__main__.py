"""コマンドラインから使う。

python -m inf_lens read 画像.png [画像.png …]   リザルト画面と選曲画面を読み、JSONで表示する

同梱のデータ（data/）を更新するとき:
python -m inf_lens build local/samples         足りない文字の見本を足す。今ある見本は変えない
python -m inf_lens rebuild local/samples       画像のある見本を作り直す。画像のない見本は残す
python -m inf_lens songs 公式CSV                曲名の一覧を作る
"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .reader import ScreenReader
from .result import load_templates
from .samples import load_image

ROOT = Path(__file__).resolve().parent.parent
# 実行に必要なデータ。リポジトリに同梱する（data/README.md）
TEMPLATES = ROOT / 'data' / 'templates.npz'
SONGS = ROOT / 'data' / 'songs.json'
# 公開しないものは、すべて local/ に置く（.gitignore の対象）
LOCAL = ROOT / 'local'
RECORDINGS = LOCAL / 'recordings'


def song_finder():
    """曲名マスタがなければ None。OCRを使う部分は、必要になるまで読み込まない。"""
    if not SONGS.exists():
        return None
    from .ocr import WindowsOcr
    from .songs import SongFinder, SongMaster, load_songs
    return SongFinder(SongMaster(load_songs(SONGS)), WindowsOcr())


def main(args):
    if len(args) == 2 and args[0] in ('build', 'rebuild'):
        if not SONGS.exists():
            sys.exit('先に songs で曲名の一覧を作ってください')
        from .build import build
        build(args[1], TEMPLATES, song_finder(), rebuild=args[0] == 'rebuild')
    elif len(args) == 2 and args[0] == 'songs':
        from .songs import import_official_csv, save_songs
        songs = import_official_csv(args[1])
        SONGS.parent.mkdir(parents=True, exist_ok=True)
        save_songs(SONGS, songs)
        print(f'{len(songs)}曲のマスタを作りました: {SONGS}')
    elif len(args) >= 2 and args[0] == 'read':
        reader = ScreenReader(load_templates(TEMPLATES), song_finder=song_finder())
        for path in args[1:]:
            print(json.dumps({'file': str(path), **asdict(reader.read(load_image(path, any_size=True)))},
                             ensure_ascii=False, indent=2))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])

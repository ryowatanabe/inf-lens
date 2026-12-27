"""コマンドラインから使う。

python -m inf_lens read 画像.png [画像.png …]   リザルト画面と選曲画面を読み、JSONで表示する

同梱のデータ（data/）を作り直すとき:
python -m inf_lens build local/samples         文字の見本を作る。曲名の画像は local/data/titles.npz に分ける
python -m inf_lens songs 公式CSV                曲名の一覧を作る
"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .reader import ScreenReader
from .result import (add_titles, build_templates, load_layout, load_templates, register_titles,
                     save_templates, split_titles)
from .samples import choose_images, load_image, load_labels
from .select import build_select_templates

ROOT = Path(__file__).resolve().parent.parent
# 実行に必要なデータ。リポジトリに同梱する（data/README.md）
TEMPLATES = ROOT / 'data' / 'templates.npz'
SONGS = ROOT / 'data' / 'songs.json'
# 公開しないものは、すべて local/ に置く（.gitignore の対象）
LOCAL = ROOT / 'local'
TITLES = LOCAL / 'data' / 'titles.npz'
RECORDINGS = LOCAL / 'recordings'


def recognition_templates():
    """同梱の見本に、手元で登録した曲名の画像と譜面を（あれば）足したもの。"""
    templates = load_templates(TEMPLATES)
    if TITLES.exists():
        add_titles(templates, load_templates(TITLES))
    return templates


def song_finder():
    """曲名マスタがなければ None。OCRを使う部分は、必要になるまで読み込まない。"""
    if not SONGS.exists():
        return None
    from .ocr import WindowsOcr
    from .songs import SongFinder, SongMaster, load_songs
    return SongFinder(SongMaster(load_songs(SONGS)), WindowsOcr())


def main(args):
    if len(args) == 2 and args[0] == 'build':
        root, layout = Path(args[1]), load_layout()
        labels = load_labels(root)
        picked = choose_images(labels, layout)
        def samples(numbers):
            return ((load_image(root / labels[n]['file']), labels[n]) for n in numbers)
        templates = build_templates(samples(picked))
        register_titles(templates, samples(range(len(labels))), layout)
        select = load_labels(root, 'select_labels.csv')
        if select:
            templates['select'] = build_select_templates(
                ((load_image(root / r['file']), r) for r in select), load_layout('select'))
        titles = split_titles(templates)
        for path, content in ((TEMPLATES, templates), (TITLES, titles)):
            path.parent.mkdir(parents=True, exist_ok=True)
            save_templates(path, content)
        print(f'{len(picked)}枚から文字の見本を作りました: {TEMPLATES}')
        print(f'{len(titles["titles"][0])}曲の曲名の画像を登録しました（公開しない）: {TITLES}')
        print(f'選曲画面の見本に{len(select)}枚を使いました')
    elif len(args) == 2 and args[0] == 'songs':
        from .songs import import_official_csv, save_songs
        songs = import_official_csv(args[1])
        SONGS.parent.mkdir(parents=True, exist_ok=True)
        save_songs(SONGS, songs)
        print(f'{len(songs)}曲のマスタを作りました: {SONGS}')
    elif len(args) >= 2 and args[0] == 'read':
        reader = ScreenReader(recognition_templates(), song_finder=song_finder())
        for path in args[1:]:
            print(json.dumps({'file': str(path), **asdict(reader.read(load_image(path, any_size=True)))},
                             ensure_ascii=False, indent=2))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])

"""コマンドラインから使う。

python -m inf_lens read 画像.png [画像.png …]   リザルト画面と選曲画面を読み、JSONで表示する

同梱のデータ（data/）を作り直すとき:
python -m inf_lens build local/samples         文字の見本を作る。先に songs を実行しておく
python -m inf_lens songs 公式CSV                曲名の一覧を作る
"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .reader import ScreenReader
from .reading import CONFIRMED
from .result import (add_titles, build_templates, load_layout, load_templates, pick_titles,
                     register_titles, save_templates, split_titles)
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


def hard_titles(templates, samples):
    """曲名の画像がないと、曲名を確定できない曲。samples は (画像, 正解) の並び。"""
    reader = ScreenReader(templates, song_finder())
    out = set()
    for frame, label in samples:
        title = reader.read(frame).values.get('title')
        if label['title'] and (title is None or title.status != CONFIRMED):
            out.add(label['title'])
    return out


def main(args):
    if len(args) == 2 and args[0] == 'build':
        if not SONGS.exists():
            sys.exit('先に songs で曲名の一覧を作ってください')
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
        # 同梱するのは、OCRでは確定できない曲の画像だけ。全曲分は手元に残す
        hard = pick_titles(titles, hard_titles(templates, samples(range(len(labels)))), hard_titles(
            templates, ((load_image(root / r['file']), r) for r in select)))
        add_titles(templates, hard)
        for path, content in ((TEMPLATES, templates), (TITLES, titles)):
            path.parent.mkdir(parents=True, exist_ok=True)
            save_templates(path, content)
        print(f'{len(picked)}枚から文字の見本を作りました: {TEMPLATES}')
        print(f'  曲名の画像も入れた曲: リザルト {hard["titles"][0]}、選曲 {hard.get("select_titles", [[]])[0]}')
        print(f'手元の全曲の曲名の画像（公開しない）: {TITLES}')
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

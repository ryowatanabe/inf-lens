"""コマンドラインから使う。

python -m inf_lens build local/samples              見本を作る（local/data/templates.npz）
python -m inf_lens songs 公式CSV              曲名マスタを作る（local/data/songs.json）
python -m inf_lens read 画像.png [画像.png …]   リザルト画面と選曲画面を読み、JSONで表示する
"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .reader import ScreenReader
from .result import (build_templates, load_layout, load_templates, register_titles,
                     save_templates)
from .samples import choose_images, load_image, load_labels
from .select import build_select_templates

# 公開しないものは、すべて local/ に置く（.gitignore の対象）
LOCAL = Path(__file__).resolve().parent.parent / 'local'
TEMPLATES = LOCAL / 'data' / 'templates.npz'
SONGS = LOCAL / 'data' / 'songs.json'
RECORDINGS = LOCAL / 'recordings'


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
        TEMPLATES.parent.mkdir(parents=True, exist_ok=True)
        def samples(numbers):
            return ((load_image(root / labels[n]['file']), labels[n]) for n in numbers)
        templates = build_templates(samples(picked))
        register_titles(templates, samples(range(len(labels))), layout)
        select = load_labels(root, 'select_labels.csv')
        if select:
            templates['select'] = build_select_templates(
                ((load_image(root / r['file']), r) for r in select), load_layout('select'))
        save_templates(TEMPLATES, templates)
        print(f'{len(picked)}枚から文字の見本を作り、{len(templates["titles"][0])}曲を登録しました: {TEMPLATES}')
        print(f'選曲画面の見本に{len(select)}枚を使いました')
    elif len(args) == 2 and args[0] == 'songs':
        from .songs import import_official_csv, save_songs
        songs = import_official_csv(args[1])
        CROPS.mkdir(exist_ok=True)
        save_songs(SONGS, songs)
        print(f'{len(songs)}曲のマスタを作りました: {SONGS}')
    elif len(args) >= 2 and args[0] == 'read':
        if not TEMPLATES.exists():
            sys.exit('先に build で見本を作ってください')
        reader = ScreenReader(load_templates(TEMPLATES), song_finder=song_finder())
        for path in args[1:]:
            print(json.dumps({'file': str(path), **asdict(reader.read(load_image(path, any_size=True)))},
                             ensure_ascii=False, indent=2))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1:])

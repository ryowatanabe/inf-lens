"""画面の種類を判定し、位置のずれを補正してから読む。"""
from dataclasses import dataclass, field

from .result import ResultReader, load_layouts, load_select_layouts
from .screen import Location, align, fit_frame, locate
from .select import SelectReader


@dataclass
class Screen:
    location: Location
    kind: str = None  # 'result' か 'select'。どちらでもなければ None
    side: str = None
    values: dict = field(default_factory=dict)
    height: int = 0  # 元の画像の高さ


class ScreenReader:
    """templates: build_templates の戻り値。選曲画面の見本 (templates['select']) がなければ、リザルトだけを読む。"""

    def __init__(self, templates, song_finder=None):
        self.readers = [('result', ResultReader(templates, layout, song_finder)) for layout in load_layouts().values()]
        if templates.get('select'):
            self.readers += [('select', SelectReader(templates['select'], layout, song_finder))
                             for layout in load_select_layouts().values()]

    def read(self, frame):
        height = frame.shape[0]
        frame = fit_frame(frame, self.readers[0][1].layout)
        if frame is None:
            return Screen(Location(False), height=height)
        votes = 0
        for kind, reader in self.readers:
            location = locate(frame, reader.templates, reader.layout)
            if location.found:
                # 同じ画面が続くことが多いので、次は先に試す
                self.readers.sort(key=lambda r: r[1] is not reader)
                frame = align(frame, location, reader.layout)
                return Screen(location, kind, reader.side(frame), reader.read(frame), height)
            votes = max(votes, location.votes)
        return Screen(Location(False, votes), height=height)

"""認識結果をAPIのメッセージに変える。形式の説明は docs/api.md、機械で読める定義は event.schema.json。"""
import hashlib
import json
import time
import unicodedata
import uuid

SCHEMA_VERSION = '0.1'
GAME = 'beatmania IIDX INFINITAS'
TOPICS = ('screen', 'select', 'result')
INACTIVE = {'active': False}

CLEAR_TYPES = {'NO PLAY': 'NO_PLAY', 'FAILED': 'FAILED', 'A-CLEAR': 'ASSIST_CLEAR', 'E-CLEAR': 'EASY_CLEAR',
               'CLEAR': 'CLEAR', 'H-CLEAR': 'HARD_CLEAR', 'EXH-CLEAR': 'EX_HARD_CLEAR', 'F-COMBO': 'FULL_COMBO'}
# 値がないのに「読めなかった」わけではないときの理由
REASONS = {'absent': 'no_value', 'not_displayed': 'not_displayed'}


def song_id(title):
    """曲名から決まるID。空白と全角・半角の違いは無視する。大文字と小文字だけが違う別の曲があるので、そこは区別する。"""
    text = ''.join(unicodedata.normalize('NFKC', title).split())
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def field(reading, convert=lambda v: v):
    """inf_lens の Reading を、APIの項目に変える。"""
    if reading is None:
        return {'value': None, 'status': 'unknown', 'reason': None, 'checks': [], 'failed_checks': []}
    return {'value': None if reading.value is None else convert(reading.value), 'status': reading.status,
            'reason': REASONS.get(reading.note), 'checks': list(reading.checks), 'failed_checks': list(reading.failed)}


def chart(values):
    title = values.get('title')
    known = title is not None and title.value is not None
    return {'song_id': song_id(title.value) if known else None, 'title': field(title),
            'style': field(values.get('play_mode')), 'difficulty': field(values.get('difficulty')),
            'level': field(values.get('level')), 'notes': field(values.get('notes'))}


def select_data(side, values):
    item = values['item'].value
    data = {'active': True, 'play_side': side, 'item': item, 'chart': None, 'best': None}
    if item == 'song':
        data['chart'] = chart(values)
        data['best'] = _best(values)
    return data


def result_data(side, values):
    def f(name, *convert):
        return field(values.get(name), *convert)
    return {'active': True, 'play_side': side, 'chart': chart(values), 'score': f('score'), 'miss_count': f('miss'),
            'clear_type': f('clear', CLEAR_TYPES.__getitem__),
            'judge': {name: f(name) for name in ('pgreat', 'great', 'good', 'bad', 'poor')},
            'timing': {'fast': f('fast'), 'slow': f('slow')}, 'combo_break': f('combo_break'), 'option': f('option'),
            'play_speed': f('play_speed'),
            'best': _best(values)}


def _best(values):
    return {'score': field(values.get('best_score')), 'miss_count': field(values.get('best_miss')),
            'clear_type': field(values.get('best_clear'), CLEAR_TYPES.__getitem__)}


def screen_events(screen):
    """inf_lens の Screen 1つから、全トピックの (type, data) を作る。None は映像を取得できていないことを表す。"""
    kind = screen and screen.kind
    yield 'screen', {'capture_ready': screen is not None, 'kind': kind, 'play_side': screen.side if kind else None}
    yield 'select', select_data(screen.side, screen.values) if kind == 'select' else INACTIVE
    yield 'result', result_data(screen.side, screen.values) if kind == 'result' else INACTIVE


class Publisher:
    """トピックごとの最新の状態を持ち、変化したときだけメッセージを作る。"""

    def __init__(self, source, data_version, game_version=None, clock=time.time):
        self.session_id = uuid.uuid4().hex[:12]
        self.clock = clock
        self.common = {'schema_version': SCHEMA_VERSION, 'source': source, 'game': GAME,
                       'game_version': game_version, 'data_version': data_version}
        self.latest = {}
        self.publish('screen', {'capture_ready': False, 'kind': None, 'play_side': None})
        self.publish('select', INACTIVE)
        self.publish('result', INACTIVE)

    def publish(self, topic, data):
        """メッセージ (dict) を返す。前回と同じ内容なら None。"""
        if topic not in TOPICS:
            raise ValueError(f'未知のトピックです: {topic}')
        last = self.latest.get(topic)
        if last and last['data'] == data:
            return None
        sequence = last['sequence'] + 1 if last else 1
        self.latest[topic] = {'type': topic, 'event_id': f'{self.session_id}-{topic}-{sequence}',
                              'session_id': self.session_id, 'sequence': sequence,
                              'timestamp_ms': int(self.clock() * 1000), **self.common, 'data': data}
        return self.latest[topic]

    def snapshot(self, topics=TOPICS):
        return [self.latest[t] for t in TOPICS if t in topics]


def dumps(message):
    return json.dumps(message, ensure_ascii=False, separators=(',', ':'))

"""読み取った値と、その状態。"""
from dataclasses import dataclass, field

CONFIRMED, PENDING, UNKNOWN = 'confirmed', 'pending', 'unknown'


@dataclass
class Reading:
    value: object = None
    status: str = UNKNOWN
    checks: list = field(default_factory=list)   # 成立した検算
    failed: list = field(default_factory=list)   # 成立しなかった検算
    note: str = ''                               # absent: 「—」, not_displayed: 表示そのものがない, ocr: OCRで読んだ


def update_status(readings):
    for r in readings.values():
        if r.value is not None:
            r.status = CONFIRMED if r.checks and not r.failed else PENDING

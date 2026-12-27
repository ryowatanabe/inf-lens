"""Windows標準のOCRによる文字の読み取り。Windows以外や、必要な部品がない環境では使えない。"""
import cv2
import numpy as np
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

LANGUAGES = ('ja', 'en-US')


class WindowsOcr:
    def __init__(self):
        engines = [OcrEngine.try_create_from_language(Language(tag)) for tag in LANGUAGES]
        self.engines = [e for e in engines if e is not None]
        if not self.engines:
            raise RuntimeError('OCRの言語機能（日本語または英語）がWindowsに入っていません')

    def read(self, bgr, scale=3):
        """1行の文字を、前処理と言語を変えて読み、候補の文字列を返す。"""
        texts = []
        for image in variants(bgr, scale):
            bitmap = to_bitmap(image)
            for engine in self.engines:
                text = engine.recognize_async(bitmap).get().text
                if text:
                    texts.append(text)
        return list(dict.fromkeys(texts))


def variants(bgr, scale):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    big = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    big = cv2.copyMakeBorder(big, 30, 30, 30, 30, cv2.BORDER_REPLICATE)
    yield big
    # 背景の濃淡を除き、明るい文字だけを黒で残す
    text = cv2.morphologyEx(big, cv2.MORPH_TOPHAT, np.ones((41, 41), np.uint8))
    yield 255 - cv2.normalize(text, None, 0, 255, cv2.NORM_MINMAX)


def to_bitmap(gray):
    writer = DataWriter()
    writer.write_bytes(np.ascontiguousarray(gray).tobytes())
    h, w = gray.shape
    return SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.GRAY8, w, h)

"""Windows標準の機能 (Windows.Graphics.Capture) による、ウィンドウの取得。

ほかのウィンドウに隠れていても取得できる。最小化している間は取得できない。
"""
import ctypes
import time
from ctypes import wintypes

import numpy as np
from winrt.windows.graphics.capture import Direct3D11CaptureFramePool, GraphicsCaptureSession
from winrt.windows.graphics.capture.interop import create_for_window
from winrt.windows.graphics.directx import DirectXPixelFormat
from winrt.windows.graphics.directx.direct3d11.interop import create_direct3d11_device
from winrt.windows.graphics.imaging import BitmapAlphaMode, SoftwareBitmap
from winrt.windows.storage.streams import Buffer

TITLE = 'beatmania IIDX INFINITAS'
DWMWA_EXTENDED_FRAME_BOUNDS = 9
MIN_SIZE = (640, 360)  # これより小さいウィンドウは、起動直後や最小化とみなす

# たまっている画像は、前に受け取った直後のもの（枠が2枚で、受け取るまで次が入らない）。
# 前回からこの秒数を超えていたら古いので、捨てて次の画像を待つ。画面に変化がなければ届かないので、待つ時間は限る。
STALE_AFTER = 0.5
FRESH_WAIT = 0.05

user32 = ctypes.WinDLL('user32', use_last_error=True)
dwmapi = ctypes.WinDLL('dwmapi')
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
for name in ('IsWindow', 'IsIconic', 'IsWindowVisible'):
    getattr(user32, name).argtypes = [wintypes.HWND]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


class WindowSource:
    """タイトルが完全に一致するウィンドウを取得する。閉じたり開き直したりしても、自動でつなぎ直す。"""

    def __init__(self, title=TITLE):
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # 表示の拡大率に関係なく、実際の画素数で扱う
        if not GraphicsCaptureSession.is_supported():
            raise RuntimeError('このWindowsでは、ウィンドウの取得を使えません')
        self.title = title
        self.device = create_direct3d11_device()
        self.hwnd = self.pool = self.session = self.item = self.latest = None
        self.read_at = time.monotonic()

    def read(self):
        """最新の画像。画面に変化がなければ、前回と同じ配列をそのまま返す。"""
        if self.hwnd is None or not user32.IsWindow(self.hwnd):
            self.close()
            hwnd = user32.FindWindowW(None, self.title)
            if not hwnd or not _capturable(hwnd):
                return None
            self._open(hwnd)
        if not _capturable(self.hwnd):
            self.latest = None  # 元に戻ったときに、古い画像を今の画面とみなさない
            self._newest_frame()
            return None
        frame = self._newest_frame()
        if frame is not None and time.monotonic() - self.read_at > STALE_AFTER:
            frame = self._fresh_frame(frame)
        self.read_at = time.monotonic()
        if frame is not None:
            image = self._to_array(frame)
            if image is not None:
                self.latest = image
        return self.latest

    def close(self):
        for part in (self.session, self.pool):
            if part is not None:
                part.close()
        self.hwnd = self.pool = self.session = self.item = self.latest = None

    def _open(self, hwnd):
        self.item = create_for_window(hwnd)
        self.size = self.item.size
        self.pool = Direct3D11CaptureFramePool.create_free_threaded(
            self.device, DirectXPixelFormat.B8_G8_R8_A8_UINT_NORMALIZED, 2, self.size)
        self.session = self.pool.create_capture_session(self.item)
        self.session.is_cursor_capture_enabled = False
        try:
            self.session.is_border_required = False  # 取得中の黄色い枠を出さない。対応していないWindowsもある
        except (OSError, AttributeError):
            pass
        self.session.start_capture()
        self.hwnd = hwnd

    def _newest_frame(self):
        newest = None
        while (frame := self.pool.try_get_next_frame()) is not None:
            if newest is not None:
                newest.close()
            newest = frame
        return newest

    def _fresh_frame(self, old):
        """次に届く画像。届かなければ、画面に変化がないので old のまま。"""
        deadline = time.monotonic() + FRESH_WAIT
        while time.monotonic() < deadline:
            time.sleep(0.005)
            frame = self._newest_frame()
            if frame is not None:
                old.close()
                return frame
        return old

    def _to_array(self, frame):
        with frame:
            size = frame.content_size
            if (size.width, size.height) != (self.size.width, self.size.height):
                # 大きさが変わった。次の画像から、新しい大きさで受け取る
                self.size = size
                self.pool.recreate(self.device, DirectXPixelFormat.B8_G8_R8_A8_UINT_NORMALIZED, 2, size)
                return None
            bitmap = SoftwareBitmap.create_copy_with_alpha_from_surface_async(
                frame.surface, BitmapAlphaMode.IGNORE).get()
        with bitmap:
            w, h = bitmap.pixel_width, bitmap.pixel_height
            buffer = Buffer(w * h * 4)
            bitmap.copy_to_buffer(buffer)
        image = np.frombuffer(buffer, np.uint8).reshape(h, w, 4)
        box = _client_box(self.hwnd)
        if box is None:
            return None
        x, y, cw, ch = box
        if x < 0 or y < 0 or x + cw > w or y + ch > h:
            return None  # 移動や大きさの変更の途中
        return image[y:y + ch, x:x + cw, :3].copy()


def _capturable(hwnd):
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    return rect.right >= MIN_SIZE[0] and rect.bottom >= MIN_SIZE[1]


def _client_box(hwnd):
    """取得した画像の中で、タイトルバーと枠を除いた部分 (x, y, 幅, 高さ)。"""
    frame, client, origin = wintypes.RECT(), wintypes.RECT(), wintypes.POINT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(frame), ctypes.sizeof(frame)):
        return None
    if not user32.GetClientRect(hwnd, ctypes.byref(client)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    return origin.x - frame.left, origin.y - frame.top, client.right, client.bottom

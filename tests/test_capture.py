"""画面の取得のテスト。Windowsの部品は偽物に差し替えるので、どのOSでも、ゲームなしで動く。"""
import ctypes
import importlib.util
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from inf_capture.images import ImageSource  # noqa: E402

BORDER, TITLE_BAR = 1, 30


def picture(value, w=640, h=360):
    """枠とタイトルバーの付いたウィンドウ全体 (BGRA)。中身は value、枠は255。"""
    image = np.full((h + TITLE_BAR + BORDER, w + 2 * BORDER, 4), 255, np.uint8)
    image[TITLE_BAR:TITLE_BAR + h, BORDER:BORDER + w, :3] = value
    return image


class Desktop:
    """偽物のWindows。ウィンドウは1つだけで、frames に入れた画像が順に届く。"""

    def __init__(self):
        self.hwnd, self.title, self.minimized = 7, 'game', False
        self.client, self.origin = (640, 360), (100 + BORDER, 200 + TITLE_BAR)
        self.frames, self.opened, self.closed, self.recreated, self.now = [], 0, 0, [], 0.0

    def push(self, image):
        self.frames.append(image)

    def sleep(self, seconds):
        self.now += seconds

    def modules(self):
        """window.py が読み込む winrt の部品。"""
        d = self

        def size_of(image):
            return types.SimpleNamespace(width=image.shape[1], height=image.shape[0])

        class Frame:
            def __init__(self, image):
                self.surface, self.content_size, self.is_closed = image, size_of(image), False

            def close(self):
                self.is_closed = True

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.close()

        class Pool:
            @staticmethod
            def create_free_threaded(*_):
                d.opened += 1
                return Pool()

            def create_capture_session(self, item):
                return mock.Mock()

            def try_get_next_frame(self):
                return Frame(d.frames.pop(0)) if d.frames else None

            def recreate(self, device, pixel_format, count, size):
                d.recreated.append((size.width, size.height))

            def close(self):
                d.closed += 1

        class Bitmap:
            def __init__(self, image):
                self.image, self.pixel_width, self.pixel_height = image, image.shape[1], image.shape[0]

            @staticmethod
            def create_copy_with_alpha_from_surface_async(surface, alpha):
                return types.SimpleNamespace(get=lambda: Bitmap(surface))

            def copy_to_buffer(self, buffer):
                buffer[:] = self.image.tobytes()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

        w, h = self.client
        item = types.SimpleNamespace(size=types.SimpleNamespace(width=w + 2 * BORDER, height=h + TITLE_BAR + BORDER))
        content = {
            'graphics.capture': {'Direct3D11CaptureFramePool': Pool, 'GraphicsCaptureSession': mock.Mock()},
            'graphics.capture.interop': {'create_for_window': lambda hwnd: item},
            'graphics.directx': {'DirectXPixelFormat': mock.Mock()},
            'graphics.directx.direct3d11.interop': {'create_direct3d11_device': mock.Mock()},
            'graphics.imaging': {'BitmapAlphaMode': mock.Mock(), 'SoftwareBitmap': Bitmap},
            'storage.streams': {'Buffer': bytearray},
        }
        out = {}
        for name, values in content.items():
            module = types.ModuleType(f'winrt.windows.{name}')
            vars(module).update(values)
            out[module.__name__] = module
        return out

    def dll(self, name, **_):
        """user32 と dwmapi の代わり。"""
        d, dll = self, mock.Mock()

        def client_rect(hwnd, ref):
            ref._obj.right, ref._obj.bottom = d.client
            return 1

        def client_origin(hwnd, ref):
            ref._obj.x, ref._obj.y = d.origin
            return 1

        def frame_bounds(hwnd, attribute, ref, size):
            ref._obj.left, ref._obj.top = 100, 200
            return 0
        dll.FindWindowW.side_effect = lambda cls, title: d.hwnd if title == d.title else None
        dll.IsWindow.side_effect = lambda hwnd: hwnd == d.hwnd
        dll.IsWindowVisible.return_value = 1
        dll.IsIconic.side_effect = lambda hwnd: d.minimized
        dll.GetClientRect.side_effect = client_rect
        dll.ClientToScreen.side_effect = client_origin
        dll.DwmGetWindowAttribute.side_effect = frame_bounds
        return dll


class Window(unittest.TestCase):
    def setUp(self):
        self.desktop = Desktop()
        spec = importlib.util.spec_from_file_location('window_with_fakes', ROOT / 'inf_capture' / 'window.py')
        window = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, self.desktop.modules()), \
                mock.patch.object(ctypes, 'WinDLL', self.desktop.dll, create=True):
            spec.loader.exec_module(window)
        window.time = types.SimpleNamespace(monotonic=lambda: self.desktop.now, sleep=self.desktop.sleep)
        self.source = window.WindowSource('game')

    def value(self):
        """読んだ画像の色。枠やタイトルバーが混ざっていれば失敗する。"""
        image = self.source.read()
        if image is None:
            return None
        self.assertEqual(image.shape, (self.desktop.client[1], self.desktop.client[0], 3))
        self.assertEqual(image.min(), image.max())
        return int(image[0, 0, 0])

    def test_border_and_title_bar_are_removed(self):
        self.desktop.push(picture(10))
        self.assertEqual(self.value(), 10)

    def test_newest_frame_is_used(self):
        for n in (10, 20):
            self.desktop.push(picture(n))
        self.assertEqual(self.value(), 20)

    def test_same_array_when_nothing_changed(self):
        self.desktop.push(picture(10))
        first = self.source.read()
        self.assertIs(self.source.read(), first)  # live.py は、同じ配列なら読み直さない

    def test_other_title_is_not_captured(self):
        self.desktop.title = 'game - browser'
        self.desktop.push(picture(10))
        self.assertIsNone(self.value())
        self.assertEqual(self.desktop.opened, 0)

    def test_minimized_window_forgets_old_image(self):
        self.desktop.push(picture(10))
        self.assertEqual(self.value(), 10)
        self.desktop.minimized = True
        self.desktop.push(picture(20))
        self.assertIsNone(self.value())
        self.desktop.minimized = False
        self.assertIsNone(self.value())  # 最小化の前や間の画像を、今の画面とみなさない
        self.desktop.push(picture(30))
        self.assertEqual(self.value(), 30)

    def test_reopened_window_is_connected_again(self):
        self.desktop.push(picture(10))
        self.assertEqual(self.value(), 10)
        self.desktop.hwnd = None
        self.assertIsNone(self.value())
        self.assertEqual(self.desktop.closed, 1)
        self.desktop.hwnd = 8
        self.desktop.push(picture(20))
        self.assertEqual(self.value(), 20)
        self.assertEqual(self.desktop.opened, 2)

    def test_stale_frame_is_replaced(self):
        self.desktop.push(picture(10))
        self.value()
        self.desktop.now += 1
        self.desktop.push(picture(20))  # 前回の直後に届いたまま、たまっていた画像
        sleep = self.desktop.sleep

        def arrive(seconds):
            sleep(seconds)
            if not self.desktop.frames:
                self.desktop.push(picture(30))
        with mock.patch.object(self.source.read.__globals__['time'], 'sleep', arrive):
            self.assertEqual(self.value(), 30)

    def test_waiting_for_fresh_frame_is_limited(self):
        self.desktop.push(picture(10))
        self.value()
        self.desktop.now += 1
        self.desktop.push(picture(20))
        before = self.desktop.now
        self.assertEqual(self.value(), 20)  # 次が届かなければ、画面に変化がないとみなす
        self.assertLess(self.desktop.now - before, 0.1)

    def test_resized_window(self):
        self.desktop.push(picture(10))
        self.value()
        self.desktop.client = (1280, 720)
        self.desktop.push(picture(20, 1280, 720))
        self.assertEqual(int(self.source.read()[0, 0, 0]), 10)  # 大きさが変わった画像は、受け取り直す
        self.assertEqual(self.desktop.recreated, [(1280 + 2 * BORDER, 720 + TITLE_BAR + BORDER)])
        self.desktop.push(picture(30, 1280, 720))
        self.assertEqual(self.value(), 30)

    def test_frame_not_matching_window_is_dropped(self):
        self.desktop.client = (1280, 720)  # ウィンドウだけ先に大きくなり、画像はまだ前の大きさ
        self.desktop.push(picture(10))
        self.assertIsNone(self.source.read())

    @unittest.skipUnless(sys.platform == 'win32', 'Windowsだけ')
    def test_real_parts_can_be_loaded(self):
        """winrt の版の組み合わせが壊れていないこと。取得そのものは、実機で確かめる。"""
        done = subprocess.run([sys.executable, '-c', 'import inf_capture.window'], cwd=ROOT, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr.decode(errors='replace'))


class Images(unittest.TestCase):
    def test_images_are_shown_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f'画像{n}.png' for n in (1, 2)]
            for n, path in enumerate(paths):
                path.write_bytes(cv2.imencode('.png', np.full((9, 16, 3), n + 1, np.uint8))[1].tobytes())
            now = [50.0]
            source = ImageSource(paths, seconds=3, clock=lambda: now[0])
            first = source.read()
            now[0] += 2.9
            self.assertIs(source.read(), first)
            now[0] += 0.2
            self.assertEqual([first.max(), source.read().max()], [1, 2])
            now[0] += 3
            self.assertEqual(source.read().max(), 1)  # 最後まで見せたら、最初に戻る


if __name__ == '__main__':
    unittest.main()

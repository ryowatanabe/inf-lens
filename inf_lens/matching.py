"""輝度の輪郭画像による正規化相互相関 (NCC)。"""
import cv2
import numpy as np


def edge_image(bgr):
    """輝度の輪郭。色付きの縁取りの影響を避けるため、RGBの最大値ではなく輝度を使う。"""
    return _edges(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))


def chroma_edge_image(bgr):
    """色の濃さの輪郭。色ごとに縁の光り方が違う文字（難易度・レベル）に使う。"""
    return _edges(cv2.subtract(bgr.max(2), bgr.min(2)))


def _edges(gray):
    gray = cv2.GaussianBlur(gray.astype(np.float32), (3, 3), 0)
    return cv2.magnitude(cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1))


def white_text(bgr):
    """白い文字だけを、白地に黒で残す。背景に紛れたアーティスト名をOCRで読むため。"""
    text = np.clip((bgr.min(2).astype(np.float32) - 170) * 4, 0, 255).astype(np.uint8)
    return cv2.cvtColor(255 - text, cv2.COLOR_GRAY2BGR)


def normalize(rows):
    """各行を平均0・長さ1にする。平らな行は0に近いままにする。"""
    rows = rows - rows.mean(1, keepdims=True)
    return rows / np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-6)


def template(edges, x, y, w, h):
    return normalize(edges[y:y + h, x:x + w].reshape(1, -1))[0]


def least_similar(a, b, height, width=24):
    """2つの文字列の輪郭（1行に並べたもの）を狭い範囲ごとに比べ、最も似ていない範囲の一致度を返す。

    全体の一致度は、「海神」と「蛇神」のように一部の文字が同じ曲名でも高くなるため。
    背景の模様だけの範囲は比べない。文字の輪郭は背景より強いので、いちばん強い所の半分を超えるかで見分ける。
    """
    a, b = a.reshape(height, -1), b.reshape(height, -1)  # 位置は合っていること
    text = [t - t.min() > (t.max() - t.min()) / 2 for t in (a, b)]
    least = 1.0
    for x in range(0, a.shape[1] - width + 1, width // 2):
        p, q = a[:, x:x + width].reshape(1, -1), b[:, x:x + width].reshape(1, -1)
        if max(t[:, x:x + width].mean() for t in text) > 0.03:  # どちらかに文字がある
            least = min(least, float((normalize(p) @ normalize(q).T)[0, 0]))
    return least


def cut_like(edges, x, y, w, h, row, pad=2):
    """(x, y) の周囲 ±pad で、見本 row に最も合う位置の切り出しを返す。"""
    area = edges[y - pad:y + h + pad, x - pad:x + w + pad]
    win = np.lib.stride_tricks.sliding_window_view(area, (h, w)).reshape(-1, h * w)
    return win[int((normalize(win) @ row).argmax())]


def match(edges, x, y, w, h, templates, dx=2, dy=2):
    """(x, y) の周囲 ±dx, ±dy で、各見本 (行) との一致度の最大値と、そのときのxのずれを返す。"""
    if y < dy or x < dx or y + h + dy > edges.shape[0] or x + w + dx > edges.shape[1]:
        raise ValueError(f'読み取り範囲の外です: x={x}, y={y}, w={w}, h={h}')
    area = edges[y - dy:y + h + dy, x - dx:x + w + dx]
    win = np.lib.stride_tricks.sliding_window_view(area, (h, w)).reshape(-1, h * w)
    scores = normalize(win) @ templates.T
    best = scores.argmax(0)
    return scores[best, np.arange(scores.shape[1])], best % (2 * dx + 1) - dx

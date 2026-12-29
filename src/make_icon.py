#!/usr/bin/env python3
"""make_icon.py — 生成 exe 用的 tools.ico。

用 Qt 画一个工具箱图标，导出多种尺寸的 PNG，再按 ICO 格式拼起来
（ICO 允许直接内嵌 PNG，Vista 以后都这么干）。

    <venv>/Scripts/python.exe make_icon.py

产物：resources/tools.ico。改样式后重跑一次即可。
"""

import struct
import sys
from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    sys.stderr.write("需要 PySide6。\n")
    raise SystemExit(2)

_HERE = Path(__file__).resolve().parent
_OUT = _HERE.parent / "resources" / "tools.ico"
_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _draw(size):
    """画一张 size×size 的图标。"""
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtCore.Qt.transparent)
    image = QtGui.QPainter(pm)
    image.setRenderHint(QtGui.QPainter.Antialiasing)
    text = float(size)

    # 圆角底板 + 竖直渐变 + 一圈亮边
    path = QtGui.QPainterPath()
    path.addRoundedRect(
        QtCore.QRectF(text * 0.05, text * 0.05, text * 0.90, text * 0.90),
        text * 0.22,
        text * 0.22,
    )
    grad = QtGui.QLinearGradient(0, 0, 0, text)
    grad.setColorAt(0.0, QtGui.QColor("#31507F"))
    grad.setColorAt(1.0, QtGui.QColor("#141F33"))
    image.fillPath(path, grad)
    image.setPen(QtGui.QPen(QtGui.QColor("#5B9BFF"), max(1.0, text * 0.014)))
    image.drawPath(path)

    # 齿轮：工具/设置的通用符号，小尺寸下不会和别的图形混淆。
    # （原先画的工具箱，提手是拱形，小尺寸下总被读成挂锁。）
    image.save()
    image.setPen(QtCore.Qt.NoPen)
    image.setBrush(QtGui.QColor("#F2F6FC"))
    image.translate(text * 0.5, text * 0.5)
    for i in range(8):
        image.save()
        image.rotate(i * 45)
        image.drawRoundedRect(
            QtCore.QRectF(-text * 0.055, -text * 0.315, text * 0.11, text * 0.115),
            text * 0.022,
            text * 0.022,
        )
        image.restore()
    image.drawEllipse(
        QtCore.QRectF(-text * 0.225, -text * 0.225, text * 0.45, text * 0.45)
    )
    image.setBrush(QtGui.QColor("#31507F"))
    image.drawEllipse(
        QtCore.QRectF(-text * 0.085, -text * 0.085, text * 0.17, text * 0.17)
    )
    image.restore()

    image.end()
    return pm


def _png_bytes(pm):
    """Pixmap.save 只认 QIODevice，Python 的
    BytesIO 不行，用 QBuffer。
    """
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    pm.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def _build_ico(path):
    images = [(size, _png_bytes(_draw(size))) for size in _SIZES]
    out = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    offset = 6 + 16 * len(images)
    for size, data in images:
        out += struct.pack(
            "<BBBBHHII",
            size if size < 256 else 0,
            size if size < 256 else 0,
            0,
            0,
            1,
            32,
            len(data),
            offset,
        )
        offset += len(data)
    for _size, data in images:
        out += data
    Path(path).write_bytes(bytes(out))
    return sum(len(item) for _s, item in images)


def main():
    # 必须有 Python 侧的引用：QApplication 的 C++ 对象一旦被回收，Qt
    # 就崩
    _app = QtWidgets.QApplication(sys.argv)
    total = _build_ico(_OUT)
    # 回读确认能被 Qt 正常解析
    icon = QtGui.QIcon(str(_OUT))
    sizes = icon.availableSizes()
    print(f"已生成 {_OUT}（{total / 1024:.1f} KB）")
    print(f"Qt 回读到的尺寸：{[siz.width() for siz in sizes]}")
    if not sizes:
        print("× 生成的 ico 无法被 Qt 识别")
        _app.quit()
        return 1
    _app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())

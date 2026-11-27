"""
Builds dist/CatHelper.exe - a single file you can share. Nobody needs Python to run it.

Run:  python build_exe.py      (or double-click "Build EXE.bat")
Needs: pip install pyinstaller PySide6-Essentials
"""
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def make_ico(path):
    """Draw the cat's face (same art as the app) into a multi-size .ico file."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
    sys.path.insert(0, str(HERE))
    import cat

    app = QGuiApplication.instance() or QGuiApplication([])
    images = []
    for size in (256, 64, 48, 32, 16):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(size / 2, size * 0.60)
        p.scale(size / 41.0, size / 41.0)
        cat.draw_head(p, (0, 0), 0, cat.COATS["ginger"])
        p.end()
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pix.save(buf, "PNG")
        images.append((size, bytes(buf.data())))
    # ICO container with PNG payloads (supported since Windows Vista)
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    path.write_bytes(header + entries + blobs)
    del app


def main():
    ico = HERE / "cat.ico"
    make_ico(ico)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
           "--name", "CatHelper", "--icon", str(ico),
           "--distpath", str(HERE / "dist"), "--workpath", str(HERE / "build"), "--specpath", str(HERE / "build"),
           # keep the file small: the app only needs QtCore / QtGui / QtWidgets
           "--exclude-module", "tkinter", "--exclude-module", "numpy", "--exclude-module", "matplotlib",
           "--exclude-module", "PySide6.QtNetwork", "--exclude-module", "PySide6.QtQml",
           "--exclude-module", "PySide6.QtQuick", "--exclude-module", "PySide6.QtMultimedia",
           "--exclude-module", "PySide6.QtPdf", "--exclude-module", "PySide6.QtSvg",
           str(HERE / "cat.py")]
    print("Building... (takes a minute or two)")
    subprocess.run(cmd, check=True)
    exe = HERE / "dist" / "CatHelper.exe"
    # a zip with the exe + a short guide, ready to share
    import zipfile
    guide = HERE / "SHARE_GUIDE.txt"
    zpath = HERE / "dist" / "CatHelper.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, "CatHelper.exe")
        z.write(guide, "How to use Cat Helper.txt")
    print(f"\nDone! {exe}  ({exe.stat().st_size / 1e6:.0f} MB)\nShare this: {zpath}  ({zpath.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()

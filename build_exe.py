"""
Builds a single app you can share. Nobody needs Python to run it.

  On Windows:  python build_exe.py   ->  dist/CatHelper.exe  + dist/CatHelper.zip
  On a Mac:    python3 build_exe.py  ->  dist/CatHelper.app  + dist/CatHelper-mac.zip
               (or double-click "Build Mac App.command")

A Mac app can only be built on a Mac, and a Windows exe only on Windows.
Needs: pip install pyinstaller PySide6-Essentials   (+ pyobjc-framework-Quartz on a Mac)
"""
import plistlib
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = "CatHelper"
SCRIPT = "cat.py"
GUIDE = "How to use Cat Helper.txt"
MAC = sys.platform == "darwin"


def render_icons(sizes):
    """Draw the cat's face (same art as the app) as PNG bytes for each size."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QPainter, QPixmap
    sys.path.insert(0, str(HERE))
    import cat

    app = QGuiApplication.instance() or QGuiApplication([])
    images = []
    for size in sizes:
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
    del app
    return images


def make_ico(path):
    images = render_icons((256, 64, 48, 32, 16))
    # ICO container with PNG payloads (supported since Windows Vista)
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    path.write_bytes(header + entries + blobs)


def make_icns(path):
    """macOS icon, made with Apple's own iconutil."""
    iconset = HERE / "build" / f"{APP}.iconset"
    shutil.rmtree(iconset, ignore_errors=True)
    iconset.mkdir(parents=True)
    pngs = dict(render_icons((16, 32, 64, 128, 256, 512, 1024)))
    for s in (16, 32, 128, 256, 512):
        (iconset / f"icon_{s}x{s}.png").write_bytes(pngs[s])
        (iconset / f"icon_{s}x{s}@2x.png").write_bytes(pngs[s * 2])
    subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(path)], check=True)


COMMON = [
    "--noconfirm", "--clean", "--windowed", "--name", APP,
    "--distpath", str(HERE / "dist"), "--workpath", str(HERE / "build"), "--specpath", str(HERE / "build"),
    # keep the file small: the app only needs QtCore / QtGui / QtWidgets
    "--exclude-module", "tkinter", "--exclude-module", "numpy", "--exclude-module", "matplotlib",
    "--exclude-module", "PySide6.QtNetwork", "--exclude-module", "PySide6.QtQml",
    "--exclude-module", "PySide6.QtQuick", "--exclude-module", "PySide6.QtMultimedia",
    "--exclude-module", "PySide6.QtPdf", "--exclude-module", "PySide6.QtSvg",
]


def build_windows():
    ico = HERE / "cat.ico"
    make_ico(ico)
    print("Building... (takes a minute or two)")
    subprocess.run([sys.executable, "-m", "PyInstaller", *COMMON, "--onefile", "--icon", str(ico),
                    str(HERE / SCRIPT)], check=True)
    exe = HERE / "dist" / f"{APP}.exe"
    import zipfile
    zpath = HERE / "dist" / f"{APP}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(exe, f"{APP}.exe")
        z.write(HERE / "SHARE_GUIDE.txt", GUIDE)
    print(f"\nDone! {exe}  ({exe.stat().st_size / 1e6:.0f} MB)\nShare this: {zpath}  ({zpath.stat().st_size / 1e6:.0f} MB)")


def build_mac():
    icns = HERE / "build" / f"{APP}.icns"
    make_icns(icns)
    print("Building... (takes a minute or two)")
    subprocess.run([sys.executable, "-m", "PyInstaller", *COMMON, "--onedir", "--icon", str(icns),
                    "--osx-bundle-identifier", f"com.{APP.lower()}.app",
                    "--hidden-import", "Quartz", "--hidden-import", "AppKit", "--hidden-import", "objc",
                    str(HERE / SCRIPT)], check=True)
    app = HERE / "dist" / f"{APP}.app"
    # menu-bar app: no Dock icon
    info = app / "Contents" / "Info.plist"
    data = plistlib.loads(info.read_bytes())
    data["LSUIElement"] = True
    data["CFBundleDisplayName"] = APP.replace("Helper", " Helper")
    info.write_bytes(plistlib.dumps(data))
    # changing Info.plist breaks the signature -> sign again (ad-hoc, needed on Apple Silicon)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    stage = HERE / "build" / f"{APP}-mac"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    subprocess.run(["ditto", str(app), str(stage / f"{APP}.app")], check=True)
    shutil.copy(HERE / "SHARE_GUIDE_MAC.txt", stage / GUIDE)
    zpath = HERE / "dist" / f"{APP}-mac.zip"
    zpath.unlink(missing_ok=True)
    subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(stage), str(zpath)], check=True)
    print(f"\nDone! {app}\nShare this: {zpath}  ({zpath.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    build_mac() if MAC else build_windows()

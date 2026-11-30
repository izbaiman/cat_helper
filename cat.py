"""
Cat Helper - a calm little desktop cat that lives on your taskbar.

Run it with:   python cat.py
Right-click the cat (or the tray icon) for the menu.

Everything (the cat drawing, the sounds) is made in code - no image files needed.
"""
import json
import math
import os
import random
import signal
import sys
import time
import wave
from array import array
from collections import deque
from pathlib import Path

try:
    from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, QRect, QElapsedTimer, QLockFile, QDir
    from PySide6.QtGui import (QPainter, QColor, QPen, QPainterPath, QFont, QFontMetrics,
                               QCursor, QIcon, QPixmap, QAction, QActionGroup, QGuiApplication,
                               QRadialGradient)
    from PySide6.QtWidgets import QApplication, QWidget, QMenu, QSystemTrayIcon
except ImportError:
    print("PySide6 is missing. Install it with:\n    pip install PySide6-Essentials")
    sys.exit(1)

import friends
from friends import Friends, all_screens, screen_at, neighbour

try:
    import winsound
except ImportError:          # not on Windows - just stay silent
    winsound = None

MAC = sys.platform == "darwin"
UI_FONT = "Helvetica Neue" if MAC else "Segoe UI"
FROZEN = getattr(sys, "frozen", False)          # True when running as CatHelper.exe
HERE = Path(__file__).resolve().parent
# The .exe can live anywhere (Downloads, Desktop...), so it keeps its files in %APPDATA%\CatHelper
if MAC:
    _APPDATA = Path.home() / "Library" / "Application Support"
else:
    _APPDATA = Path(os.environ.get("APPDATA", Path.home()))
DATA_DIR = (_APPDATA / "CatHelper") if FROZEN else HERE
if os.environ.get("CATHELPER_DATA"):          # set by the Mac .app launcher (the bundle may be read-only)
    DATA_DIR = Path(os.environ["CATHELPER_DATA"])
SETTINGS_FILE = DATA_DIR / "settings.json"
SOUND_DIR = DATA_DIR / "sounds"
NAMES = ["Mochi", "Biscuit", "Pepper", "Mittens"]      # one per copy running at the same time
CAT_NAME = NAMES[0]

DEFAULT_SETTINGS = {
    "muted": False,
    "reminder_minutes": 30,
    "relax_minutes": 45,
    "wellbeing": True,
    "friends": True,
    "size": 1.0,
    "coat": "ginger",
    "greeted": False,
}

RELAX_INVITES = [
    "Shall we pause for a minute and breathe together?",
    "Quick reset? One minute of slow breathing with me.",
    "Your shoulders are probably up near your ears. Let's let them drop together.",
    "Time for a tiny calm break. I'll purr, you breathe.",
    "Let's take five slow breaths. The work will still be here, I promise.",
    "Close your eyes for a moment? I'll keep watch.",
]

COATS = {
    "ginger": dict(fur="#F4A259", dark="#D47A33", belly="#FFF1DE", outline="#5B3A26",
                   ear="#F6AFAF", nose="#E77F8A", eye="#2E2420", paw="#FFF1DE", stripes=True, pupil=False),
    "grey":   dict(fur="#A7B2C1", dark="#7C8798", belly="#F1F3F7", outline="#3B4251",
                   ear="#F2B8C2", nose="#E58D9C", eye="#26303C", paw="#F1F3F7", stripes=True, pupil=False),
    "black":  dict(fur="#3A3A46", dark="#2A2A33", belly="#4E4E5C", outline="#121217",
                   ear="#C98C9A", nose="#C47786", eye="#F1D35A", paw="#4E4E5C", stripes=False, pupil=True),
    "cream":  dict(fur="#FFF4E4", dark="#E6CFAE", belly="#FFFFFF", outline="#6E5646",
                   ear="#F7B9B9", nose="#EE919B", eye="#3A2E28", paw="#FFFFFF", stripes=False, pupil=False),
}

REMINDERS = [
    ("water", "Time for a sip of water! Hydrated humans are happy humans."),
    ("eyes", "Look at something far away for 20 seconds. Your eyes will thank you."),
    ("stretch", "Let's stretch! Roll your shoulders and reach up high, like me."),
    ("break", "Stand up and walk around for a minute? I'll guard the desk."),
    ("relax", "Unclench your jaw, drop your shoulders... nice."),
    ("eyes", "Blink slowly a few times. That's how cats say 'I love you'."),
    ("water", "Psst... when did you last drink some water?"),
    ("relax", "Take three slow breaths with me. In... and out..."),
]

BREATH_CYCLE = [("Breathe in", 4.0), ("Hold", 2.0), ("Breathe out", 6.0)]
BREATH_TOTAL = sum(d for _, d in BREATH_CYCLE)


def breath_phase(t):
    """Return (label, amount 0..1, seconds left in phase, completed breaths) for time t."""
    n = int(t // BREATH_TOTAL)
    x = t % BREATH_TOTAL
    for label, d in BREATH_CYCLE:
        if x < d:
            f = x / d
            ease = (1 - math.cos(math.pi * f)) / 2
            amt = ease if label == "Breathe in" else (1.0 if label == "Hold" else 1 - ease)
            return label, amt, d - x, n
        x -= d
    return "Breathe in", 0.0, 4.0, n


# --------------------------------------------------------------------------- settings
def use_copy(n):
    """Become copy number n (0 = the first one): own name, own settings file."""
    global CAT_NAME, SETTINGS_FILE
    CAT_NAME = NAMES[n]
    if n:
        SETTINGS_FILE = DATA_DIR / f"settings_{n + 1}.json"
        # a different look, and quiet: one pet reminding you is enough (can be turned on in its menu)
        DEFAULT_SETTINGS.update(coat=list(COATS)[n % len(COATS)], reminder_minutes=0, relax_minutes=0, wellbeing=False)


def start_another():
    """Start one more copy of this app."""
    import subprocess
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")     # the new copy must unpack itself afresh
    if MAC and os.environ.get("CATHELPER_BUNDLE"):
        cmd = ["/usr/bin/open", "-n", os.environ["CATHELPER_BUNDLE"]]
    elif FROZEN:
        cmd = [sys.executable]
    else:
        cmd = [sys.executable, str(HERE / "cat.py")]
    subprocess.Popen(cmd, env=env, cwd=str(Path.home()), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def load_settings():
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    if s.get("coat") not in COATS:
        s["coat"] = "ginger"
    return s


def save_settings(s):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(s, indent=2), encoding="utf-8")
    except Exception:
        pass


# --------------------------------------------------------------------------- start with Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "CatHelper"


def startup_command():
    if FROZEN:
        return f'"{sys.executable}"'
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    if pyw.exists():
        exe = pyw
    return f'"{exe}" "{HERE / "cat.py"}"'


LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / "com.cathelper.plist"


def startup_args():
    if os.environ.get("CATHELPER_BUNDLE"):       # running from the Mac .app
        return ["/usr/bin/open", os.environ["CATHELPER_BUNDLE"]]
    if FROZEN:
        return [sys.executable]
    return [sys.executable, str(HERE / "cat.py")]


def startup_enabled():
    if MAC:
        return LAUNCH_AGENT.exists()
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except Exception:
        return False


def set_startup(on):
    if MAC:
        try:
            import plistlib
            if on:
                LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
                LAUNCH_AGENT.write_bytes(plistlib.dumps(dict(Label="com.cathelper",
                                                             ProgramArguments=startup_args(),
                                                             RunAtLoad=True)))
            elif LAUNCH_AGENT.exists():
                LAUNCH_AGENT.unlink()
            return True
        except Exception as e:
            print("Could not change startup setting:", e)
            return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, startup_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception as e:
        print("Could not change startup setting:", e)
        return False


# --------------------------------------------------------------------------- sounds (made in code)
RATE = 22050


def _write_wav(path, samples, peak=0.35):
    m = max(1e-6, max(abs(v) for v in samples))
    data = array("h", (int(v / m * peak * 32767) for v in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


def _purr():
    rnd = random.Random(7)
    d = 1.8
    out, lp = [], 0.0
    for i in range(int(RATE * d)):
        t = i / RATE
        lp += (rnd.uniform(-1, 1) - lp) * 0.06
        pulse = (0.5 + 0.5 * math.sin(2 * math.pi * 24 * t)) ** 2
        breath = 0.6 + 0.4 * math.sin(2 * math.pi * t / 0.9 - math.pi / 2)
        env = min(1.0, t / 0.2) * min(1.0, (d - t) / 0.4)
        out.append(lp * pulse * breath * env)
    return out


def _mew():
    d = 0.5
    out, ph = [], 0.0
    for i in range(int(RATE * d)):
        t = i / RATE
        x = t / d
        f = 620 + 420 * math.sin(math.pi * min(1.0, x * 1.25)) - 120 * x
        f *= 1 + 0.02 * math.sin(2 * math.pi * 6 * t)
        ph += 2 * math.pi * f / RATE
        s = math.sin(ph) + 0.45 * math.sin(2 * ph) + 0.2 * math.sin(3 * ph) + 0.08 * math.sin(4 * ph)
        env = min(1.0, t / 0.04) * (1 - x) ** 0.7
        out.append(s * env)
    return out


def _chime():
    d = 1.4
    out = []
    for i in range(int(RATE * d)):
        t = i / RATE
        s = math.sin(2 * math.pi * 1046.5 * t) * math.exp(-3.5 * t)
        if t > 0.18:
            t2 = t - 0.18
            s += math.sin(2 * math.pi * 1568.0 * t2) * math.exp(-3.0 * t2) * 0.8
        out.append(s * min(1.0, t / 0.01))
    return out


class Sounds:
    def __init__(self):
        self.muted = False
        self.files = {}
        self.proc = None
        try:
            SOUND_DIR.mkdir(parents=True, exist_ok=True)
            for name, fn, peak in (("purr", _purr, 0.45), ("mew", _mew, 0.30), ("chime", _chime, 0.25)):
                p = SOUND_DIR / f"{name}.wav"
                if not p.exists():
                    _write_wav(p, fn(), peak)
                self.files[name] = p
        except Exception as e:
            print("Sounds disabled:", e)

    def play(self, name):
        if self.muted or name not in self.files:
            return
        try:
            if MAC:
                import subprocess
                self.stop()
                self.proc = subprocess.Popen(["afplay", str(self.files[name])],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif winsound is not None:
                winsound.PlaySound(str(self.files[name]),
                                   winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass

    def stop(self):
        try:
            if self.proc is not None and self.proc.poll() is None:
                self.proc.terminate()
            elif winsound is not None:
                winsound.PlaySound(None, 0)
        except Exception:
            pass


# --------------------------------------------------------------------------- poses
# Coordinates are in "cat units" (about 1 px at Medium size). Ground is y = 0, the cat faces +x.
STAND = dict(
    body=(0, -30), bsize=(62, 30), ba=0.0,
    haunch=(-16, -30), hsize=(0, 0),
    nfr=(18, -26), nfp=(18, 0), ffr=(12, -26), ffp=(12, 0),
    nbr=(-18, -26), nbp=(-18, 0), fbr=(-24, -26), fbp=(-24, 0),
    head=(34, -46), ha=0.0,
    t0=(-29, -34), t1=(-46, -40), t2=(-52, -62), t3=(-42, -74),
    eye=1.0, mouth=0.0, tailfront=0.0,
)


def P(**kw):
    d = dict(STAND)
    d.update(kw)
    return d


RUN = P(body=(2, -31), bsize=(70, 27), head=(40, -42),
        nfr=(20, -27), nfp=(22, 0), ffr=(16, -27), ffp=(18, 0),
        nbr=(-20, -27), nbp=(-20, 0), fbr=(-25, -27), fbp=(-25, 0),
        t0=(-33, -34), t1=(-48, -38), t2=(-60, -44), t3=(-72, -48))
SIT = P(body=(-4, -28), bsize=(38, 50), ba=15.0,
        haunch=(-10, -14), hsize=(34, 28),
        nfr=(10, -34), nfp=(13, 0), ffr=(5, -34), ffp=(7, 0),
        nbr=(-4, -10), nbp=(9, -2), fbr=(-8, -10), fbp=(3, -2),
        head=(11, -60),
        t0=(-22, -8), t1=(-40, -3), t2=(-12, -2), t3=(20, -4), tailfront=1.0)
GROOM = P(**{**SIT, "nfr": (10, -36), "nfp": (20, -54), "ha": -12.0, "eye": 0.0, "mouth": 0.35})
PLAY = P(**{**SIT, "nfr": (10, -36), "nfp": (30, -46), "head": (12, -58)})
STRETCH = P(body=(0, -24), bsize=(64, 26), ba=18.0,
            nfr=(20, -16), nfp=(46, 0), ffr=(14, -16), ffp=(40, 0),
            nbr=(-20, -34), nbp=(-20, 0), fbr=(-26, -34), fbp=(-26, 0),
            head=(48, -26), ha=-10.0, eye=0.0, mouth=0.8,
            t0=(-30, -38), t1=(-42, -56), t2=(-30, -76), t3=(-38, -88))
CURL = P(body=(0, -17), bsize=(62, 32), haunch=(-14, -15), hsize=(34, 26),
         nfr=(16, -10), nfp=(26, -4), ffr=(12, -10), ffp=(22, -4),
         nbr=(-10, -10), nbp=(-2, -4), fbr=(-14, -10), fbp=(-6, -4),
         head=(26, -24), ha=20.0, eye=0.0,
         t0=(-28, -12), t1=(-38, -2), t2=(0, -1), t3=(32, -5), tailfront=1.0)
JUMP = P(body=(0, -34), bsize=(60, 30), ba=-8.0,
         nfr=(18, -30), nfp=(24, 4), ffr=(12, -30), ffp=(18, 4),
         nbr=(-18, -30), nbp=(-22, 4), fbr=(-24, -30), fbp=(-28, 4),
         head=(34, -52), mouth=0.3,
         t0=(-29, -38), t1=(-46, -50), t2=(-40, -70), t3=(-30, -80))
DANGLE = P(body=(0, -44), bsize=(32, 52), ba=6.0,
           nfr=(8, -58), nfp=(12, -36), ffr=(3, -58), ffp=(6, -36),
           nbr=(-4, -26), nbp=(0, -4), fbr=(-9, -26), fbp=(-6, -4),
           head=(4, -80), ha=8.0, mouth=0.25,
           t0=(-6, -22), t1=(-10, -8), t2=(-18, 2), t3=(-12, 6))


CROUCH = P(body=(-2, -22), bsize=(62, 28), ba=6.0,
           nfr=(16, -18), nfp=(20, 0), ffr=(10, -18), ffp=(14, 0),
           nbr=(-18, -18), nbp=(-14, 0), fbr=(-24, -18), fbp=(-20, 0),
           head=(32, -34), ha=-4.0,
           t0=(-31, -24), t1=(-48, -22), t2=(-58, -30), t3=(-64, -40))
LEAP = P(body=(0, -32), bsize=(72, 25), ba=-10.0,
         nfr=(20, -28), nfp=(40, -26), ffr=(14, -28), ffp=(36, -20),
         nbr=(-20, -28), nbp=(-42, -16), fbr=(-26, -28), fbp=(-44, -10),
         head=(40, -48),
         t0=(-34, -36), t1=(-50, -40), t2=(-62, -48), t3=(-74, -56))


def lerp_pose(a, b, f):
    out = {}
    for k, v in a.items():
        w = b[k]
        if isinstance(v, tuple):
            out[k] = (v[0] + (w[0] - v[0]) * f, v[1] + (w[1] - v[1]) * f)
        else:
            out[k] = v + (w - v) * f
    return out


# --------------------------------------------------------------------------- drawing
def _pen(color, width, alpha=255):
    c = QColor(color)
    c.setAlpha(alpha)
    pen = QPen(c)
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _leg_path(root, paw, bend):
    (x0, y0), (x1, y1) = root, paw
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / length, dx / length
    path = QPainterPath(QPointF(x0, y0))
    path.quadTo(QPointF((x0 + x1) / 2 + nx * bend, (y0 + y1) / 2 + ny * bend), QPointF(x1, y1))
    return path


def draw_head(p, pos, angle, C, eye=1.0, mouth=0.0, happy=False, look=(0.0, 0.0)):
    p.save()
    p.translate(*pos)
    p.rotate(angle)
    outline = _pen(C["outline"], 2.2)
    fur = QColor(C["fur"])
    # ears
    for sgn in (-1, 1):
        ear = QPainterPath(QPointF(sgn * 15.5, -4))
        ear.lineTo(sgn * 12.5, -21.5)
        ear.lineTo(sgn * 2.5, -12)
        ear.closeSubpath()
        p.setPen(outline)
        p.setBrush(fur)
        p.drawPath(ear)
        inner = QPainterPath(QPointF(sgn * 12.8, -7.5))
        inner.lineTo(sgn * 11.8, -17)
        inner.lineTo(sgn * 6.0, -11.8)
        inner.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C["ear"]))
        p.drawPath(inner)
    # head shape
    p.setPen(outline)
    p.setBrush(fur)
    p.drawEllipse(QRectF(-17, -14, 34, 27))
    if C["stripes"]:
        for x, h in ((-4, 6), (0, 7.5), (4, 6)):
            path = QPainterPath(QPointF(x, -13.2))
            path.lineTo(x * 0.85, -13.2 + h)
            p.strokePath(path, _pen(C["dark"], 2.2))
    # muzzle + blush
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(C["belly"]))
    p.drawEllipse(QRectF(-7.5, 1.0, 15, 9.5))
    blush = QColor("#FF8FA3")
    blush.setAlpha(85)
    p.setBrush(blush)
    p.drawEllipse(QRectF(-14, 2.5, 6.5, 3.6))
    p.drawEllipse(QRectF(7.5, 2.5, 6.5, 3.6))
    # eyes
    lx, ly = look
    for ex in (-6.5, 6.5):
        cx, cy = ex + lx, -1.5 + ly
        if happy:
            path = QPainterPath(QPointF(cx - 3.2, cy + 1.2))
            path.quadTo(QPointF(cx, cy - 3.6), QPointF(cx + 3.2, cy + 1.2))
            p.strokePath(path, _pen(C["outline"], 1.9))
        elif eye < 0.2:
            path = QPainterPath(QPointF(ex - 3.3, -1.0))
            path.quadTo(QPointF(ex, 2.0), QPointF(ex + 3.3, -1.0))
            p.strokePath(path, _pen(C["outline"], 1.9))
        else:
            h = 7.4 * eye
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(C["eye"]))
            p.drawEllipse(QRectF(cx - 2.9, cy - h / 2, 5.8, h))
            if C["pupil"]:
                p.setBrush(QColor("#1B1B1F"))
                p.drawEllipse(QRectF(cx - 0.9 + lx * 0.3, cy - h * 0.4, 1.8, h * 0.8))
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawEllipse(QRectF(cx + 0.2, cy - h * 0.38, 2.0, 2.0))
    # nose
    nose = QPainterPath(QPointF(-2.0, 2.3))
    nose.lineTo(2.0, 2.3)
    nose.lineTo(0, 4.4)
    nose.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(C["nose"]))
    p.drawPath(nose)
    # mouth
    if mouth > 0.08:
        h = 1.8 + 5.0 * mouth
        p.setBrush(QColor("#7A2E38"))
        p.setPen(_pen(C["outline"], 1.1))
        p.drawEllipse(QRectF(-2.8, 4.4, 5.6, h))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#F28C9C"))
        p.drawEllipse(QRectF(-1.8, 4.4 + h * 0.45, 3.6, h * 0.55))
    else:
        path = QPainterPath(QPointF(-3.3, 5.0))
        path.quadTo(QPointF(-1.6, 7.2), QPointF(0, 4.6))
        path.quadTo(QPointF(1.6, 7.2), QPointF(3.3, 5.0))
        p.strokePath(path, _pen(C["outline"], 1.3))
    # whiskers
    wpen = _pen(C["outline"], 0.9, 150)
    for sgn in (-1, 1):
        for dy in (-0.5, 2.0):
            path = QPainterPath(QPointF(sgn * 9.5, 4.5 + dy))
            path.lineTo(sgn * 21, 3.0 + dy * 1.9)
            p.strokePath(path, wpen)
    p.restore()


def draw_cat(p, q, C, happy=False, look=(0.0, 0.0)):
    LW = 9.5
    outline_c = C["outline"]
    legs = {k: _leg_path(q[k + "r"], q[k + "p"], 4 if k[1] == "b" else -1) for k in ("ff", "fb", "nf", "nb")}

    def draw_tail():
        path = QPainterPath(QPointF(*q["t0"]))
        path.cubicTo(QPointF(*q["t1"]), QPointF(*q["t2"]), QPointF(*q["t3"]))
        p.strokePath(path, _pen(outline_c, 11))
        p.strokePath(path, _pen(C["fur"], 7.2))

    def draw_paw(k, color):
        x, y = q[k + "p"]
        p.setPen(_pen(outline_c, 1.6))
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(x - 4.5, y - 5.6, 11, 6.2))

    tail_front = q["tailfront"] > 0.5
    if not tail_front:
        draw_tail()
    # far legs (slightly darker)
    for k in ("ff", "fb"):
        p.strokePath(legs[k], _pen(outline_c, LW + 3.2))
        p.strokePath(legs[k], _pen(C["dark"], LW))
        draw_paw(k, C["dark"])
    for k in ("nf", "nb"):
        p.strokePath(legs[k], _pen(outline_c, LW + 3.2))
    # body
    p.save()
    p.translate(*q["body"])
    p.rotate(q["ba"])
    bw, bh = q["bsize"]
    rect = QRectF(-bw / 2, -bh / 2, bw, bh)
    p.setPen(_pen(outline_c, 2.2))
    p.setBrush(QColor(C["fur"]))
    p.drawEllipse(rect)
    clip = QPainterPath()
    clip.addEllipse(rect)
    p.setClipPath(clip)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(C["belly"]))
    p.drawEllipse(QRectF(-bw * 0.12, bh * 0.08, bw * 0.62, bh * 0.62))
    if C["stripes"]:
        for sx in (-0.30, -0.13, 0.04, 0.20):
            x = sx * bw
            path = QPainterPath(QPointF(x, -bh / 2 - 2))
            path.quadTo(QPointF(x - 1.5, -bh / 2 + bh * 0.2), QPointF(x - 4.5, -bh / 2 + bh * 0.36))
            p.strokePath(path, _pen(C["dark"], 3.2))
    p.setClipping(False)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen(outline_c, 2.2))
    p.drawEllipse(rect)
    p.restore()
    # near back leg, haunch, near front leg
    p.strokePath(legs["nb"], _pen(C["fur"], LW))
    draw_paw("nb", C["paw"])
    hw, hh = q["hsize"]
    if hw > 6:
        hx, hy = q["haunch"]
        p.setPen(_pen(outline_c, 2.2))
        p.setBrush(QColor(C["fur"]))
        p.drawEllipse(QRectF(hx - hw / 2, hy - hh / 2, hw, hh))
        if C["stripes"] and hw > 20:
            for i in range(2):
                path = QPainterPath(QPointF(hx - hw * 0.30 + i * 6, hy - hh * 0.30 + i * 2))
                path.quadTo(QPointF(hx - hw * 0.05 + i * 6, hy - hh * 0.42), QPointF(hx + hw * 0.12 + i * 6, hy - hh * 0.15))
                p.strokePath(path, _pen(C["dark"], 2.6))
    p.strokePath(legs["nf"], _pen(C["fur"], LW))
    draw_paw("nf", C["paw"])
    if tail_front:
        draw_tail()
    draw_head(p, q["head"], q["ha"], C, eye=q["eye"], mouth=q["mouth"], happy=happy, look=look)


def heart_path(x, y, s):
    path = QPainterPath(QPointF(x, y + s * 0.35))
    path.cubicTo(QPointF(x - s * 1.0, y - s * 0.25), QPointF(x - s * 0.45, y - s * 0.95), QPointF(x, y - s * 0.4))
    path.cubicTo(QPointF(x + s * 0.45, y - s * 0.95), QPointF(x + s * 1.0, y - s * 0.25), QPointF(x, y + s * 0.35))
    return path


def make_icon(coat):
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(32, 38)
    p.scale(1.75, 1.75)
    draw_head(p, (0, 0), 0, COATS[coat])
    p.end()
    return QIcon(pix)


def _win_keep_on_top(widget):
    """Re-assert always-on-top without stealing focus (Windows can push tool windows down).
    On macOS: show on every desktop (Space) and next to full-screen apps."""
    if not widget.isVisible():
        return
    if MAC:
        try:
            import objc
            import ctypes
            view = objc.objc_object(c_void_p=ctypes.c_void_p(int(widget.winId())))   # the NSView
            win = view.window()
            if win is not None:
                win.setCollectionBehavior_(1 | 16 | 64 | 256)   # all Spaces, stationary, no cycling, fullscreen aux
                win.setHidesOnDeactivate_(False)
        except Exception:
            pass
        return
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.SetWindowPos(int(widget.winId()), -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass


# --------------------------------------------------------------------------- the world the cat can stand on
# Every visible top edge of an open window, every desktop icon and the taskbar is a "platform".
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as W
    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _dwm = ctypes.WinDLL("dwmapi")
    _ENUM = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    _u32.EnumWindows.argtypes = [_ENUM, W.LPARAM]
    _u32.FindWindowW.restype = W.HWND
    _u32.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
    _u32.FindWindowExW.restype = W.HWND
    _u32.FindWindowExW.argtypes = [W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR]
    _u32.GetWindowLongW.argtypes = [W.HWND, ctypes.c_int]
    _u32.GetWindowTextLengthW.argtypes = [W.HWND]
    _u32.IsWindowVisible.argtypes = [W.HWND]
    _u32.IsIconic.argtypes = [W.HWND]
    _u32.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
    _u32.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    _u32.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
    _u32.MapWindowPoints.argtypes = [W.HWND, W.HWND, ctypes.c_void_p, W.UINT]
    _u32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    _u32.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, ctypes.c_void_p, W.UINT, W.UINT,
                                         ctypes.POINTER(ctypes.c_size_t)]
    _dwm.DwmGetWindowAttribute.argtypes = [W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD]
    _k32.OpenProcess.restype = W.HANDLE
    _k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    _k32.VirtualAllocEx.restype = ctypes.c_void_p
    _k32.VirtualAllocEx.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_size_t, W.DWORD, W.DWORD]
    _k32.VirtualFreeEx.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_size_t, W.DWORD]
    _k32.WriteProcessMemory.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    _k32.ReadProcessMemory.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    _k32.CloseHandle.argtypes = [W.HANDLE]


MAC_QUARTZ = None
_cg = None
if MAC:
    try:
        import Quartz as MAC_QUARTZ          # pip install pyobjc-framework-Quartz
    except Exception:
        MAC_QUARTZ = None
    try:
        import ctypes
        _cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        _cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
        _cg.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
    except Exception:
        _cg = None


def mac_windows(own_pid):
    """Normal app windows on screen, front-most first: [(window id, owner pid, (l, t, r, b))] in points.
    Only positions and sizes are read (no titles or contents, so no Screen Recording permission)."""
    if MAC_QUARTZ is None:
        return []
    Q = MAC_QUARTZ
    infos = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements,
                                         Q.kCGNullWindowID) or []
    out = []
    for w in infos:
        if int(w.get("kCGWindowLayer", 1)) != 0 or float(w.get("kCGWindowAlpha", 1)) < 0.1:
            continue
        pid = int(w.get("kCGWindowOwnerPID", 0))
        if pid == own_pid:
            continue
        b = w.get("kCGWindowBounds") or {}
        x, y = float(b.get("X", 0)), float(b.get("Y", 0))
        ww, hh = float(b.get("Width", 0)), float(b.get("Height", 0))
        if ww >= 120 and hh >= 50:
            out.append((int(w.get("kCGWindowNumber", 0)), pid, (x, y, x + ww, y + hh)))
    return out


class World:
    SKIP_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW",
                    "Windows.UI.Core.CoreWindow", "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland"}

    def __init__(self, own_pid):
        self.own_pid = own_pid
        self.ok = sys.platform == "win32" or (MAC and MAC_QUARTZ is not None)
        self.rects = {}
        self.icons = []
        self.platforms = []

    # -- windows -------------------------------------------------------
    def _windows(self):
        if MAC:
            return [(wid, rc) for wid, _, rc in mac_windows(self.own_pid)]
        out = []
        cls = ctypes.create_unicode_buffer(80)
        pid = W.DWORD()
        cloaked = ctypes.c_int()
        rc = W.RECT()

        def cb(h, _):
            if not _u32.IsWindowVisible(h) or _u32.IsIconic(h) or not _u32.GetWindowTextLengthW(h):
                return True
            ex = _u32.GetWindowLongW(h, -20)
            if ex & 0x80 or ex & 0x20:             # tool windows / click-through overlays
                return True
            _u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == self.own_pid:
                return True
            _u32.GetClassNameW(h, cls, 80)
            if cls.value in self.SKIP_CLASSES:
                return True
            cloaked.value = 0
            _dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
            if cloaked.value:                       # hidden UWP / other virtual desktop
                return True
            if _dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(rc), ctypes.sizeof(rc)) != 0:
                _u32.GetWindowRect(h, ctypes.byref(rc))
            if rc.right - rc.left >= 120 and rc.bottom - rc.top >= 50:
                out.append((h, (rc.left, rc.top, rc.right, rc.bottom)))
            return True

        _u32.EnumWindows(_ENUM(cb), 0)
        return out                                   # top-most window first

    # -- desktop icons -------------------------------------------------
    @staticmethod
    def _desktop_listview():
        defview = _u32.FindWindowExW(_u32.FindWindowW("Progman", None), None, "SHELLDLL_DefView", None)
        if not defview:
            found = []

            def cb(h, _):
                d = _u32.FindWindowExW(h, None, "SHELLDLL_DefView", None)
                if d:
                    found.append(d)
                    return False
                return True
            _u32.EnumWindows(_ENUM(cb), 0)
            defview = found[0] if found else None
        return _u32.FindWindowExW(defview, None, "SysListView32", None) if defview else None

    def _icons(self):
        if MAC:
            return []          # Finder desktop icons can't be located
        lv = self._desktop_listview()
        if not lv or not _u32.IsWindowVisible(lv):
            return []
        res = ctypes.c_size_t()
        if not _u32.SendMessageTimeoutW(lv, 0x1004, 0, None, 2, 200, ctypes.byref(res)):   # LVM_GETITEMCOUNT
            return []
        count = min(int(res.value), 250)
        if count <= 0:
            return []
        pid = W.DWORD()
        _u32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
        hp = _k32.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid.value)
        if not hp:
            return []
        icons = []
        mem = _k32.VirtualAllocEx(hp, None, 16, 0x3000, 0x04)
        try:
            if not mem:
                return []
            for i in range(count):
                rc = W.RECT(1, 0, 0, 0)                                   # LVIR_ICON
                _k32.WriteProcessMemory(hp, mem, ctypes.byref(rc), 16, None)
                if not _u32.SendMessageTimeoutW(lv, 0x100E, i, mem, 2, 100, ctypes.byref(res)) or not res.value:
                    continue                                              # LVM_GETITEMRECT
                _k32.ReadProcessMemory(hp, mem, ctypes.byref(rc), 16, None)
                _u32.MapWindowPoints(lv, None, ctypes.byref(rc), 2)
                icons.append((rc.left, rc.top, rc.right, rc.bottom))
        finally:
            if mem:
                _k32.VirtualFreeEx(hp, mem, 0, 0x8000)
            _k32.CloseHandle(hp)
        return icons

    # -- platforms -----------------------------------------------------
    def refresh(self, screens, s, with_icons):
        """Rebuild the list of platforms on every monitor. Returns {window key: (dx, dy)} for windows that moved."""
        wins, moved, rects, plats = [], {}, {}, []
        if self.ok:
            try:
                wins = self._windows()
            except Exception:
                wins = []
            if with_icons:
                try:
                    self.icons = self._icons()
                except Exception:
                    self.icons = []
        for scr in screens:
            mine = [((h, scr.idx), scr.to_logical(rc)) for h, rc in wins]
            icons = [scr.to_logical(rc) for rc in self.icons]
            for key, rc in mine:
                old = self.rects.get(key)
                if old and (old[0] != rc[0] or old[1] != rc[1]):
                    moved[key] = (rc[0] - old[0], rc[1] - old[1])
                rects[key] = rc
            self._add_platforms(plats, scr, mine, icons, s)
        self.rects = rects
        self.platforms = plats
        return moved

    @staticmethod
    def _add_platforms(plats, scr, wins, icons, s):
        ground = scr.ground
        left, right = scr.area.left(), scr.area.right() + 1
        top_limit = scr.area.top() + 95 * s
        plats.append(dict(kind="ground", key=("ground", scr.idx), scr=scr.idx, y=ground, x1=left, x2=right))

        def visible(y, x1, x2, above):
            segs = [(max(x1, left), min(x2, right))]
            for _, (l, t, r, b) in above:
                if t <= y < b:
                    nxt = []
                    for a, c in segs:
                        if r <= a or l >= c:
                            nxt.append((a, c))
                            continue
                        if l > a:
                            nxt.append((a, l))
                        if r < c:
                            nxt.append((r, c))
                    segs = nxt
                    if not segs:
                        break
            return [(a, c) for a, c in segs if c - a >= 30 * s]

        for i, (key, (l, t, r, b)) in enumerate(wins):
            if top_limit <= t <= ground - 40 * s:
                for a, c in visible(t, l + 4, r - 4, wins[:i]):
                    plats.append(dict(kind="window", key=key, scr=scr.idx, y=t, x1=a, x2=c))
        for j, (l, t, r, b) in enumerate(icons):
            if top_limit <= t <= ground - 20 * s:
                for a, c in visible(t, l + 4, r - 4, wins):
                    plats.append(dict(kind="icon", key=("icon", j), scr=scr.idx, y=t, x1=a, x2=c))

    def support(self, x, y, prefer=None):
        found = None
        for p in self.platforms:
            if abs(p["y"] - y) <= 3 and p["x1"] - 2 <= x <= p["x2"] + 2:
                if p["key"] == prefer:
                    return p
                found = found or p
        return found

    def landing(self, y0, y1, x):
        best = None
        for p in self.platforms:
            if p["x1"] <= x <= p["x2"] and y0 - 0.5 <= p["y"] <= y1:
                if best is None or p["y"] < best["y"]:
                    best = p
        return best


# --------------------------------------------------------------------------- noticing when you're overworking
# Privacy: only *timing* is used - "was there any keyboard/mouse input in the last second?" (the
# same thing Windows uses for screen-savers) and "did the active window change?". No keystrokes,
# window contents or camera are read, and nothing is written to disk.
if sys.platform == "win32":
    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]
    _u32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
    _u32.GetForegroundWindow.restype = W.HWND
    _k32.GetTickCount.restype = W.DWORD


def fmt_minutes(m):
    m = int(m)
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


class Wellbeing:
    BREAK_IDLE = 180          # 3 minutes without touching keyboard/mouse = you're on a break

    def __init__(self):
        self.ok = sys.platform == "win32" or (MAC and _cg is not None)
        now = time.monotonic()
        self.hist = deque()   # (time, had_input, switched_app) - one sample per second, last 10 min
        self.work_start = now
        self.break_start = None
        self.last_fg = None
        self.today = time.strftime("%Y-%m-%d")
        self.active_today = 0.0
        self.last_poll = now
        self.fullscreen = False
        self.events = []

    def idle_seconds(self):
        if not self.ok:
            return 0.0
        if MAC:   # seconds since the last keyboard / mouse / trackpad event
            return float(_cg.CGEventSourceSecondsSinceLastEventType(1, 0xFFFFFFFF))
        lii = _LASTINPUTINFO(ctypes.sizeof(_LASTINPUTINFO), 0)
        if not _u32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        return ((_k32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0

    def poll(self):
        now = time.monotonic()
        dt = min(5.0, now - self.last_poll)
        self.last_poll = now
        idle = self.idle_seconds()
        fg, full = self.foreground() if self.ok else (None, False)
        switched = bool(fg and self.last_fg and fg != self.last_fg)
        if fg:
            self.last_fg = fg
        self.hist.append((now, idle < 1.2, switched))
        while self.hist and now - self.hist[0][0] > 600:
            self.hist.popleft()
        day = time.strftime("%Y-%m-%d")
        if day != self.today:
            self.today, self.active_today = day, 0.0
        if idle < 60:
            self.active_today += dt
        if idle >= self.BREAK_IDLE:
            if self.break_start is None:
                self.break_start = now - idle
            self.work_start = None
        elif self.work_start is None:
            took = (now - idle) - (self.break_start or now)
            self.events.append(("back", took))
            self.work_start = now - idle
            self.break_start = None
        # don't interrupt presentations, videos or games
        self.fullscreen = full

    def foreground(self):
        """(something identifying the active app/window, is it full-screen?)"""
        if MAC:
            wins = mac_windows(os.getpid())
            if not wins:
                return None, False
            _, pid, (l, t, r, b) = wins[0]
            return pid, any(l <= n[0] and t <= n[1] and r >= n[2] and b >= n[3]
                            for n in (scr.native for scr in all_screens()))
        fg = _u32.GetForegroundWindow()
        if not fg:
            return None, False
        rc = W.RECT()
        _u32.GetWindowRect(fg, ctypes.byref(rc))
        cls = ctypes.create_unicode_buffer(40)
        _u32.GetClassNameW(fg, cls, 40)
        full = cls.value not in ("Progman", "WorkerW") and any(
            rc.left <= n[0] and rc.top <= n[1] and rc.right >= n[2] and rc.bottom >= n[3]
            for n in (scr.native for scr in all_screens()))
        return fg, full

    def metrics(self):
        now = time.monotonic()
        n = len(self.hist)
        span = (now - self.hist[0][0]) if n else 0.0
        hour = time.localtime().tm_hour
        return dict(
            work_min=(now - self.work_start) / 60 if self.work_start else 0.0,
            on_break=self.work_start is None,
            density=(sum(1 for _, a, _ in self.hist if a) / n) if n else 0.0,
            switch_rate=(sum(1 for *_, sw in self.hist if sw) / (span / 60)) if span > 60 else 0.0,
            late=hour >= 22 or hour < 5,
            today_h=self.active_today / 3600,
        )

    @staticmethod
    def strain(m):
        """0 (fresh) .. 100 (exhausted)."""
        if m["on_break"]:
            return 0
        score = (min(55.0, m["work_min"] * 0.55)        # long stretch without a break
                 + m["density"] * 20                    # constant typing / clicking
                 + min(12.0, m["switch_rate"] * 2.5)    # hectic jumping between apps
                 + (10 if m["late"] else 0)             # working late at night
                 + min(8.0, m["today_h"] * 1.2))        # a long day overall
        return int(max(0, min(100, score)))

    @staticmethod
    def level(score):
        return "fresh" if score < 35 else "busy" if score < 55 else "tired" if score < 75 else "exhausted"


OVERLAY_FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                 Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus |
                 Qt.WindowType.NoDropShadowWindowHint)


# --------------------------------------------------------------------------- speech / breathing bubble
class Bubble(QWidget):
    TAIL = 11

    def __init__(self, on_click):
        super().__init__(None, OVERLAY_FLAGS)
        if MAC:   # tool windows would otherwise vanish whenever another app is active
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.on_click = on_click
        self.mode = None
        self.text = ""
        self.tag = None
        self.expire = 0.0
        self.breath_start = 0.0
        self.tail_x = 20
        self.font = QFont(UI_FONT, 10)
        self.small = QFont(UI_FONT, 8)
        self.big = QFont(UI_FONT, 12, QFont.Weight.DemiBold)

    def say(self, text, seconds=8.0, tag=None):
        self.mode, self.text, self.tag = "talk", text, tag
        self.expire = time.monotonic() + seconds
        fm = QFontMetrics(self.font)
        r = fm.boundingRect(QRect(0, 0, 230, 1000), Qt.TextFlag.TextWordWrap, text)
        self.setFixedSize(r.width() + 30, r.height() + 24 + self.TAIL)
        self.show()
        self.update()

    def breathe(self):
        self.mode, self.tag = "breath", None
        self.breath_start = time.monotonic()
        self.setFixedSize(210, 196)
        self.show()
        self.update()

    def close_bubble(self):
        self.mode = None
        self.hide()

    def breath(self):
        return breath_phase(time.monotonic() - self.breath_start)

    def follow(self, ax, ay, r):
        w, h = self.width(), self.height()
        bx = int(max(r.left() + 4, min(ax - w / 2, r.right() - w - 4)))
        by = int(max(r.top() + 4, ay - h))
        self.tail_x = max(18, min(w - 18, ax - bx))
        if (bx, by) != (self.x(), self.y()):
            self.move(bx, by)

    def tick(self):
        if self.mode == "talk" and time.monotonic() > self.expire:
            self.close_bubble()
        elif self.mode == "breath":
            self.update()

    def paintEvent(self, _):
        if not self.mode:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - self.TAIL
        path = QPainterPath()
        path.addRoundedRect(QRectF(1.5, 1.5, w - 3, h - 3), 14, 14)
        tail = QPainterPath(QPointF(self.tail_x - 8, h - 2.5))
        tail.lineTo(self.tail_x, h + self.TAIL - 2)
        tail.lineTo(self.tail_x + 8, h - 2.5)
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(_pen("#5B4A3E", 1.8))
        p.setBrush(QColor(255, 253, 246, 245))
        p.drawPath(path)
        p.setPen(QColor("#4A3B32"))
        if self.mode == "talk":
            p.setFont(self.font)
            p.drawText(QRectF(15, 11, w - 30, h - 20), Qt.TextFlag.TextWordWrap, self.text)
        else:
            label, amt, left, n = self.breath()
            cx, cy = w / 2, 74
            rad = 22 + 36 * amt
            g = QRadialGradient(QPointF(cx, cy), rad)
            g.setColorAt(0.0, QColor(190, 236, 228, 235))
            g.setColorAt(1.0, QColor(140, 190, 225, 200))
            p.setPen(_pen("#7FA9C9", 1.5))
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), rad, rad)
            p.setPen(_pen("#9CC3DD", 1.0, 160))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 58, 58)
            p.setPen(QColor("#3F5466"))
            p.setFont(self.big)
            p.drawText(QRectF(0, cy - 12, w, 24), Qt.AlignmentFlag.AlignCenter, f"{math.ceil(left)}")
            p.drawText(QRectF(0, 138, w, 22), Qt.AlignmentFlag.AlignCenter, label + "...")
            p.setFont(self.small)
            p.setPen(QColor("#7A6A5E"))
            p.drawText(QRectF(0, 160, w, 18), Qt.AlignmentFlag.AlignCenter,
                       f"breaths: {n}   -   click here to finish")
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.on_click(self.mode, self.tag)


# --------------------------------------------------------------------------- the cat
class Cat(Friends, QWidget):
    HAPPY_SOUND = "purr"
    BASE_W, BASE_H, FOOT = 190, 170, 8
    CALM_STATES = {"sit", "sleep", "relax", "groom", "petted", "remind"}

    def __init__(self, app, settings):
        super().__init__(None, OVERLAY_FLAGS)
        if MAC:   # tool windows would otherwise vanish whenever another app is active
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.app = app
        self.settings = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("Cat Helper")
        self.sounds = Sounds()
        self.sounds.muted = settings["muted"]
        self.bubble = Bubble(self.bubble_clicked)
        self.scale_ = float(settings["size"])
        self.apply_size()

        r = QGuiApplication.primaryScreen().availableGeometry()
        self.x = random.uniform(r.left() + 200, max(r.left() + 201, r.right() - 200))
        self.y = r.bottom() + 1 - 260
        self.vx = self.vy = 0.0
        self.facing = random.choice((-1, 1))
        self.face = float(self.facing)
        self.state, self.st_t, self.dur = "fall", 0.0, None
        self.target_x = self.x
        self.pose = dict(JUMP)
        self.draw_q = dict(JUMP)
        self.gait_ph, self.gait_amp, self.gait_kind = 0.0, 0.0, "walk"
        self.t = 0.0
        self.next_blink = 2.0
        self.happy_t = 0.0
        self.mouth_t = 0.0
        self.emit_t = 0.0
        self.particles = []
        self.paused = False
        self.relax_was = None
        self.chase_close = False
        self.press_pos = None
        self.dragging = False
        self.grab_off = (0.0, 0.0)
        self.drag_hist = []
        self.stroke = []
        self.last_remind = time.monotonic()
        self.last_top = 0.0
        self.world = World(os.getpid())
        self.plat = None              # the platform (taskbar / window top / icon) the cat stands on
        self.world_t = -1.0
        self.icons_t = -99.0
        self.jump = None
        self.well = Wellbeing()
        self.well_t = 0.0
        self.last_care = time.monotonic()
        self.last_relax_invite = time.monotonic()
        self.strain = 0
        self.world.refresh(all_screens(), self.scale_, True)
        self.travel_to = None
        self.init_friends("cat", CAT_NAME, 50,
                          dict(idle=SIT, walk=STAND, run=RUN, swipe=PLAY, hop=JUMP, crouch=CROUCH, leap=LEAP, cheer=STRETCH, down=CURL))

        self.clock = QElapsedTimer()
        self.clock.start()
        self.last = 0.0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.CoarseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)

        self.build_menu()
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(make_icon(settings["coat"]), self)
            self.tray.setToolTip(f"Cat Helper - {CAT_NAME}")
            self.tray.setContextMenu(self.menu)
            self.tray.activated.connect(self.tray_clicked)
            self.tray.show()

        self.place()
        self.show()
        if not settings.get("greeted"):
            QTimer.singleShot(1800, lambda: self.say(
                f"Hi! I'm {CAT_NAME}. Pet me, drag me around, or right-click me for options.", 9))
            settings["greeted"] = True
            save_settings(settings)

    # ----------------------------------------------------------------- helpers
    def area(self):
        """The usable part of the monitor she is on."""
        return self.cur_scr().area

    def apply_size(self):
        self.setFixedSize(int(self.BASE_W * self.scale_), int(self.BASE_H * self.scale_))

    def place(self):
        s = self.scale_
        self.move(int(round(self.x - self.width() / 2)), int(round(self.y - (self.height() - self.FOOT * s))))
        if self.bubble.mode:
            top = self.y + (self.pose["head"][1] - 26) * s
            self.bubble.follow(self.x + self.face * self.pose["head"][0] * s * 0.6, top, self.area())

    def say(self, text, seconds=8.0, tag=None):
        if self.isVisible():
            self.bubble.say(text, seconds, tag)
            self.place()

    def meow(self):
        self.mouth_t = 0.45
        self.sounds.play("mew")

    AIR = ("fall", "chase", "drag", "jump", "duo")

    def plat_range(self):
        """Walkable x-range on the current platform (inside the screen)."""
        r = self.area()
        s = self.scale_
        lo, hi = r.left() + 40 * s, r.right() - 40 * s
        if self.plat:
            lo, hi = max(lo, self.plat["x1"] + 14 * s), min(hi, self.plat["x2"] - 14 * s)
        return lo, hi

    def supported(self):
        return self.world.support(self.x, self.y, self.plat["key"] if self.plat else None) is not None

    def set_state(self, name, dur=None):
        self.state, self.st_t, self.dur = name, 0.0, dur
        self.travel_to = None
        s = self.scale_
        lo, hi = self.plat_range()
        if name == "walk":
            if hi - lo < 40 * s:
                self.state, self.dur = "sit", random.uniform(2, 5)
                return
            tx = self.x
            for _ in range(10):
                tx = random.uniform(lo, hi)
                if abs(tx - self.x) > min(90 * s, (hi - lo) / 3):
                    break
            self.target_x = tx
        elif name == "run":
            mid = (lo + hi) / 2
            span = min(150 * s, (hi - lo) / 4)
            self.target_x = random.uniform(hi - span, hi) if self.x < mid else random.uniform(lo, lo + span)

    def start_jump(self, tx, ty):
        r = self.area()
        s = self.scale_
        x0, y0 = self.x, self.y
        dist = math.hypot(tx - x0, ty - y0)
        T = max(0.45, min(1.1, 0.4 + dist / 1600))
        H = max(0.0, y0 - ty) * 0.5 + 45 * s + abs(tx - x0) * 0.06
        H = max(15 * s, min(H, (y0 + ty) / 2 - (r.top() + 100 * s)))
        if abs(tx - x0) > 4:
            self.facing = 1 if tx > x0 else -1
        self.jump = (x0, y0, tx, ty, T, H)
        self.set_state("jump")

    def jump_somewhere(self, icons_only=False):
        """Leap onto another window, a desktop icon or back down to the taskbar."""
        s = self.scale_
        cur = self.plat["key"] if self.plat else None
        here = self.cur_scr().idx
        plats = [p for p in self.world.platforms if p["key"] != cur and p["scr"] == here]
        if icons_only:
            plats = [p for p in plats if p["kind"] == "icon"]
            plats.sort(key=lambda p: abs((p["x1"] + p["x2"]) / 2 - self.x) + abs(p["y"] - self.y))
            plats = plats[:4]
        if not plats:
            return False
        weights = []
        for p in plats:
            w = {"icon": 3.0, "window": 2.5, "ground": 1.2}[p["kind"]]
            d = math.hypot((p["x1"] + p["x2"]) / 2 - self.x, p["y"] - self.y)
            weights.append(w / (1 + d / 900))
        p = random.choices(plats, weights)[0]
        lo, hi = p["x1"] + 14 * s, p["x2"] - 14 * s
        r = self.area()
        lo, hi = max(lo, r.left() + 40 * s), min(hi, r.right() - 40 * s)
        if p["kind"] == "icon" or hi <= lo:
            tx = (p["x1"] + p["x2"]) / 2
        else:
            near = max(lo, min(hi, self.x))          # land close-ish to where we are, not miles away
            tx = max(lo, min(hi, near + random.uniform(-200, 200) * s))
        self.start_jump(tx, p["y"])
        return True

    def next_state(self):
        if not self.supported():
            return self.set_state("fall")
        if self.paused:
            return self.set_state("sit")
        s = self.scale_
        prev = self.state
        if prev == "sleep":
            return self.set_state("stretch", 3.0)
        if prev == "run" and self.travel_to is not None:
            return self.leap_to_screen(self.travel_to)
        if prev == "run":
            return self.set_state("sit", random.uniform(2, 4))
        on_icon = self.plat and self.plat["kind"] == "icon"
        if on_icon and random.random() < 0.55 and self.jump_somewhere(icons_only=True):
            return                                   # hop from icon to icon
        lo, hi = self.plat_range()
        width = hi - lo
        options = [("walk", 28 if width > 120 * s else 0), ("sit", 16), ("groom", 10),
                   ("stretch", 6), ("sleep", 8), ("run", 8 if width > 400 * s else 0),
                   ("chase", 4), ("jump", 26), ("travel", 9 if len(all_screens()) > 1 else 0)]
        if self.strain >= 55:                         # the cat gets sleepy when you're tired
            options = [(n, w * 2.5 if n in ("sleep", "stretch") else w) for n, w in options]
        options = [(n, w) for n, w in options if w > 0 and (n != prev or n in ("walk", "sit", "jump"))]
        pick = random.choices([n for n, _ in options], [w for _, w in options])[0]
        if pick == "travel":
            if self.travel():
                return
            pick = "sit"
        if pick == "jump":
            if self.jump_somewhere():
                return
            pick = "sit"
        dur = {"sit": random.uniform(3, 8), "groom": random.uniform(4, 7), "stretch": 3.0,
               "sleep": random.uniform(25, 70), "chase": random.uniform(8, 13)}.get(pick)
        self.set_state(pick, dur)

    def spawn(self, kind, x, y):
        self.particles.append(dict(kind=kind, x=x, y=y, vx=random.uniform(-8, 8),
                                   vy=-random.uniform(18, 30), age=0.0,
                                   life=random.uniform(1.6, 2.4)))

    # ----------------------------------------------------------------- main loop
    def tick(self):
        now = self.clock.elapsed() / 1000.0
        dt = min(0.1, max(0.0, now - self.last))
        self.last = now
        if now - self.well_t >= 1.0:
            self.well_t = now
            try:
                self.wellbeing_tick()
            except Exception as e:
                print("wellbeing check failed:", e)
        try:
            self.friends_tick()
        except Exception as e:
            print("friends check failed:", e)
        if not self.isVisible():
            if self.timer.interval() != 500:
                self.timer.setInterval(500)
            return
        self.t += dt
        r = self.area()
        if now - self.world_t > 0.12:
            self.world_t = now
            icons = now - self.icons_t > 2.0
            if icons:
                self.icons_t = now
            moved = self.world.refresh(all_screens(), self.scale_, icons)
            # ride along when the window we're sitting on is moved
            if self.plat and self.plat["kind"] == "window" and self.plat["key"] in moved and self.state not in self.AIR:
                dx, dy = moved[self.plat["key"]]
                self.x += dx
                self.y += dy
                self.target_x += dx
        self.update_logic(dt, r)
        self.update_pose(dt)
        for pt in self.particles:
            pt["age"] += dt
            pt["x"] += pt["vx"] * dt
            pt["y"] += pt["vy"] * dt
        self.particles = [pt for pt in self.particles if pt["age"] < pt["life"]]
        self.place()
        self.bubble.tick()
        self.update()
        if now - self.last_top > 4.0:
            self.last_top = now
            _win_keep_on_top(self)
            _win_keep_on_top(self.bubble)
        calm = self.state in self.CALM_STATES and self.gait_amp < 0.05 and not self.dragging
        want = 50 if calm else 33
        if self.timer.interval() != want:
            self.timer.setInterval(want)

    def apply_gravity(self, dt, r):
        s = self.scale_
        ground = r.bottom() + 1
        left, right = r.left() + 30 * s, r.right() - 30 * s
        prev_y = self.y
        scr = self.cur_scr()
        self.vy += 2200 * s * dt
        self.y += self.vy * dt
        self.x += self.vx * dt
        self.vx *= max(0.0, 1 - 1.2 * dt)
        side = -1 if self.x < left else 1 if self.x > right else 0
        if side:
            o = neighbour(scr, side, self.y)
            if o is None:                            # edge of the desktop: bounce
                self.x, self.vx = (left if side < 0 else right), -side * abs(self.vx) * 0.5
            elif not scr.geo.left() <= self.x <= scr.geo.right():
                ny = scr.native[1] + (self.y - scr.geo.top()) * scr.dpr      # fly on to the next monitor
                self.x = o.geo.left() + 1 if side > 0 else o.geo.right() - 1
                self.y = prev_y = o.geo.top() + (ny - o.native[1]) / o.dpr
                ground = o.ground
        land = self.world.landing(prev_y, self.y, self.x) if self.vy >= 0 else None
        if land:
            self.plat = land
            self.y, self.vy, self.vx = land["y"], 0.0, 0.0
            return True
        if self.y >= ground:
            self.plat = None
            self.y, self.vy, self.vx = ground, 0.0, 0.0
            return True
        return False

    def update_logic(self, dt, r):
        s = self.scale_
        ground = r.bottom() + 1
        left, right = r.left() + 30 * s, r.right() - 30 * s
        self.st_t += dt
        self.happy_t = max(0.0, self.happy_t - dt)
        self.mouth_t = max(0.0, self.mouth_t - dt)
        st = self.state
        speed = 0.0

        # stay on screen, and check we still have something under our paws
        airborne = False
        if not self.dragging:
            if st not in self.AIR:
                self.x = max(left, min(right, self.x))
                p = self.world.support(self.x, self.y, self.plat["key"] if self.plat else None)
                if p is None and self.y > ground - 2:
                    p = next((g for g in self.world.platforms if g["key"] == ("ground", self.cur_scr().idx)), None)
                if p is None:                       # window closed / moved / covered -> fall
                    airborne = True
                    if st not in ("relax", "petted"):
                        self.vx = self.vy = 0.0
                        self.set_state("fall")
                        st = "fall"
                else:
                    self.plat = p
                    self.y = p["y"]

        if st in ("walk", "run"):
            v = (55 if st == "walk" else 300) * s
            lo, hi = self.plat_range()
            if hi > lo:
                self.target_x = max(lo, min(hi, self.target_x))
            dx = self.target_x - self.x
            if abs(dx) <= v * dt + 1:
                self.x = self.target_x
                self.next_state()
            else:
                self.facing = 1 if dx > 0 else -1
                self.x += self.facing * v * dt
                speed = v
            self.gait_kind = "walk" if st == "walk" else "run"
        elif st == "chase":
            c = QCursor.pos()
            if c.x() > self.x + 25 * s:
                self.facing = 1
            elif c.x() < self.x - 25 * s:
                self.facing = -1
            cs = screen_at(c.x(), c.y())              # follow the mouse onto any monitor
            tx = max(cs.area.left() + 30 * s, min(cs.area.right() - 30 * s, c.x() - self.facing * 40 * s))
            ty = max(cs.area.top() + 110 * s, min(cs.ground, c.y() + 34 * s))
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            self.chase_close = dist < 16 * s
            if dist > 3:
                v = min(260 * s, dist * 5)
                step = min(dist, v * dt)
                self.x += dx / dist * step
                self.y += dy / dist * step
                speed = v if not self.chase_close else 0
            self.gait_kind = "run" if speed > 120 * s else "walk"
            if self.dur and self.st_t > self.dur:
                self.chase_close = False
                self.next_state()
        elif st == "jump":
            x0, y0, x1, y1, T, H = self.jump
            crouch = 0.25
            if self.st_t >= crouch:
                u = min(1.0, (self.st_t - crouch) / T)
                self.x = x0 + (x1 - x0) * u
                self.y = y0 + (y1 - y0) * u - H * 4 * u * (1 - u)
                if u >= 1.0:
                    p = self.world.support(x1, y1)
                    if p:
                        self.plat = p
                        self.y = p["y"]
                        self.set_state("sit", random.uniform(0.8, 2.5))
                        if random.random() < 0.15:
                            self.meow()
                    else:                            # target vanished mid-air
                        self.vx = self.vy = 0.0
                        self.set_state("fall")
        elif st == "fall":
            if self.apply_gravity(dt, r):
                self.set_state("sit", random.uniform(1.2, 2.5))
                if random.random() < 0.3:
                    self.meow()
        elif st == "drag":
            c = QCursor.pos()
            nx, ny = c.x() - self.grab_off[0], min(screen_at(c.x(), c.y()).ground, c.y() - self.grab_off[1])
            self.drag_hist.append((self.t, nx, ny))
            self.drag_hist = self.drag_hist[-6:]
            self.x, self.y = nx, ny
        elif st == "duo":
            speed = self.duo_move(dt)
        elif st == "relax":
            if airborne:
                self.apply_gravity(dt, r)
        elif st == "petted":
            if airborne:
                self.apply_gravity(dt, r)
            if self.st_t > (self.dur or 3):
                self.next_state()
        elif st == "sleep":
            self.emit_t += dt
            if self.emit_t > 1.5:
                self.emit_t = 0
                hx, hy = self.pose["head"]
                self.spawn("z", self.face * (hx + 8), hy - 18)
            if self.dur and self.st_t > self.dur:
                self.next_state()
        else:  # sit, groom, stretch, remind
            if self.dur and self.st_t > self.dur:
                if st == "remind" and self.bubble.tag == "reminder":
                    self.bubble.close_bubble()
                self.next_state()

        # hearts while happy
        if self.happy_t > 0:
            self.emit_t += dt
            if self.emit_t > 0.32:
                self.emit_t = 0
                hx, hy = self.pose["head"]
                self.spawn("heart", self.face * hx + random.uniform(-10, 10), hy - 20)

        # gait
        self.gait_amp += ((1.0 if speed > 1 else 0.0) - self.gait_amp) * min(1.0, dt * 10)
        if speed > 1:
            stride = 6.0 if self.gait_kind == "walk" else 11.0
            self.gait_ph += dt * speed / (s * stride)

        # gentle reminders
        mins = self.settings["reminder_minutes"]
        if (mins and not self.paused and st not in ("relax", "drag", "fall", "remind", "chase", "jump", "duo")
                and not self.bubble.mode and not self.well.fullscreen
                and time.monotonic() - self.last_remind > mins * 60):
            self.remind()

    def remind(self):
        self.last_remind = time.monotonic()
        tag, text = random.choice(REMINDERS)
        r = self.area()
        self.facing = 1 if self.x < (r.left() + r.right()) / 2 else -1
        if not self.supported():
            self.set_state("fall")
        else:
            self.set_state("stretch" if tag == "stretch" else "remind", 4.0 if tag == "stretch" else 14.0)
        self.sounds.play("chime")
        QTimer.singleShot(700, self.meow)
        self.say(text + "\n(click me when done)", 30, tag="reminder")

    def update_pose(self, dt):
        st = self.state
        if st == "duo":
            target = self.duo_poses[self.duo_pose]
        elif st in ("walk",):
            target = STAND
        elif st == "run":
            target = RUN
        elif st == "chase":
            target = PLAY if self.chase_close else (RUN if self.gait_kind == "run" else STAND)
        elif st == "sit" or st == "remind":
            target = SIT
        elif st == "groom":
            target = GROOM
        elif st == "stretch":
            target = STRETCH if self.st_t < (self.dur or 3) * 0.7 else SIT
        elif st in ("sleep", "relax"):
            target = CURL
        elif st == "petted":
            target = SIT
        elif st == "fall":
            target = JUMP
        elif st == "jump":
            target = CROUCH if self.st_t < 0.25 else LEAP
        elif st == "drag":
            target = DANGLE
        else:
            target = SIT
        self.pose = lerp_pose(self.pose, target, 1 - math.exp(-dt * 9))
        self.face += (self.facing - self.face) * (1 - math.exp(-dt * 16))

        q = dict(self.pose)
        t = self.t
        A = self.gait_amp
        if A > 0.01:
            if self.gait_kind == "walk":
                stride, lift, offs = 7, 5, dict(nb=0, nf=math.pi / 2, fb=math.pi, ff=3 * math.pi / 2)
            else:
                stride, lift, offs = 15, 9, dict(nb=0, fb=0.5, nf=math.pi, ff=math.pi + 0.5)
            for k, o in offs.items():
                ph = self.gait_ph + o
                px, py = q[k + "p"]
                q[k + "p"] = (px + math.sin(ph) * stride * A, py - max(0.0, math.cos(ph)) * lift * A)
            bob = abs(math.sin(self.gait_ph)) * (1.5 if self.gait_kind == "walk" else 3.0) * A
            bx, by = q["body"]
            q["body"] = (bx, by - bob)
            hx, hy = q["head"]
            q["head"] = (hx, hy - bob * 0.7)
            if self.gait_kind == "run":
                q["ba"] += math.sin(self.gait_ph) * 5 * A
        # extra wiggles per state
        if st == "groom":
            q["ha"] += math.sin(t * 7) * 6
            px, py = q["nfp"]
            q["nfp"] = (px + math.sin(t * 7) * 1.5, py + math.sin(t * 7) * 3)
        elif st == "chase" and self.chase_close:
            px, py = q["nfp"]
            q["nfp"] = (px + math.sin(t * 11) * 6, py + math.cos(t * 11) * 5)
        elif st == "drag":
            q["ba"] += math.sin(t * 3) * 4
        # tail sway
        amp, f = {"sit": (4, 1.6), "remind": (4, 1.6), "groom": (3, 1.2), "sleep": (1, 0.8),
                  "relax": (0.6, 0.6), "walk": (5, 3), "drag": (6, 4)}.get(st, (3, 5))
        x2, y2 = q["t2"]
        x3, y3 = q["t3"]
        q["t2"] = (x2 + math.sin(t * f) * amp, y2)
        q["t3"] = (x3 + math.sin(t * f - 0.7) * amp * 1.6, y3 + math.cos(t * f - 0.7) * amp * 0.5)
        # breathing
        if st == "relax" and self.bubble.mode == "breath":
            breath = self.bubble.breath()[1]
        elif st == "sleep":
            breath = 0.5 + 0.5 * math.sin(t * 1.7)
        else:
            breath = 0.15 + 0.15 * math.sin(t * 2.4)
        bw, bh = q["bsize"]
        bx, by = q["body"]
        q["bsize"] = (bw * (1 + 0.03 * breath), bh * (1 + 0.09 * breath))
        q["body"] = (bx, by - bh * 0.045 * breath)
        hx, hy = q["head"]
        q["head"] = (hx, hy - 1.5 * breath)
        # face: blink, meow, look at cursor
        if t > self.next_blink:
            if t > self.next_blink + 0.14:
                self.next_blink = t + random.uniform(2.5, 6.0)
            else:
                q["eye"] *= 0.1
        if self.mouth_t > 0:
            q["mouth"] = max(q["mouth"], 0.7)
        s = self.scale_
        c = QCursor.pos()
        hx, hy = q["head"]
        dx = c.x() - (self.x + self.face * hx * s)
        dy = c.y() - (self.y + hy * s)
        dist = math.hypot(dx, dy) or 1.0
        k = min(1.0, dist / (40 * s))
        self.look = (dx / dist * 1.6 * k * (1 if self.face >= 0 else -1), dy / dist * 1.3 * k)
        self.draw_q = q

    # ----------------------------------------------------------------- painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.scale_
        p.translate(self.width() / 2, self.height() - self.FOOT * s)
        p.scale(s, s)
        C = COATS[self.settings["coat"]]
        if self.state not in self.AIR:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 38))
            p.drawEllipse(QRectF(-34, -3, 68, 6))
        p.save()
        f = self.face if abs(self.face) > 0.12 else math.copysign(0.12, self.face or 1)
        p.scale(f, 1)
        happy = self.happy_t > 0 or (self.state == "relax" and self.bubble.mode != "breath")
        draw_cat(p, self.draw_q, C, happy=happy, look=getattr(self, "look", (0, 0)))
        p.restore()
        for pt in self.particles:
            a = max(0.0, 1 - pt["age"] / pt["life"])
            if pt["kind"] in ("star", "dust"):
                friends.draw_particle(p, pt, a)
            elif pt["kind"] == "heart":
                sz = 5 + pt["age"] * 2
                col = QColor("#FF6F91")
                col.setAlpha(int(230 * a))
                p.setPen(_pen("#FFFFFF", 1.2, int(200 * a)))
                p.setBrush(col)
                p.drawPath(heart_path(pt["x"], pt["y"], sz))
            else:
                path = QPainterPath()
                path.addText(QPointF(pt["x"], pt["y"]), QFont(UI_FONT, int(8 + pt["age"] * 4), QFont.Weight.Black), "z")
                fill = QColor("#FFFFFF")
                fill.setAlpha(int(235 * a))
                p.setPen(_pen("#3B3F5C", 1.6, int(220 * a)))
                p.setBrush(fill)
                p.drawPath(path)
        p.end()

    # ----------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        if MAC and e.button() == Qt.MouseButton.LeftButton and e.modifiers() & Qt.KeyboardModifier.MetaModifier:
            self.menu.exec(e.globalPosition().toPoint())      # Ctrl+click on a Mac
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self.press_pos = e.globalPosition()
            self.dragging = False
        elif e.button() == Qt.MouseButton.RightButton:
            self.menu.exec(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        g = e.globalPosition()
        if self.press_pos is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            if not self.dragging and (g - self.press_pos).manhattanLength() > 6:
                self.dragging = True
                self.grab_off = (self.press_pos.x() - self.x, self.press_pos.y() - self.y)
                self.drag_hist = []
                self.set_state("drag")
                if self.bubble.mode == "breath":
                    self.stop_relax(quiet=True)
            return
        # stroking the cat with the mouse (no button) counts as petting
        now = time.monotonic()
        self.stroke = [(t, x, y) for (t, x, y) in self.stroke if now - t < 1.2]
        self.stroke.append((now, g.x(), g.y()))
        dist = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(self.stroke, self.stroke[1:]))
        if dist > 160 * self.scale_ and self.happy_t <= 0:
            self.stroke = []
            self.pet()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.dragging:
            self.dragging = False
            h = self.drag_hist
            if len(h) >= 2 and h[-1][0] > h[0][0]:
                self.vx = max(-1500.0, min(1500.0, (h[-1][1] - h[0][1]) / (h[-1][0] - h[0][0])))
                self.vy = max(-900.0, min(600.0, (h[-1][2] - h[0][2]) / (h[-1][0] - h[0][0])))
            else:
                self.vx = self.vy = 0.0
            self.set_state("fall")
        elif self.press_pos is not None:
            self.pet()
        self.press_pos = None

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.paused and self.state != "relax":
            self.meow()
            self.happy_t = 0
            lo, hi = self.plat_range()
            if not self.supported():
                return
            if hi - lo < 400 * self.scale_ and self.jump_somewhere():
                return
            self.set_state("run")

    def pet(self):
        self.happy_t = 2.6
        self.emit_t = 1.0
        self.sounds.play("purr")
        if self.state in ("walk", "run", "chase", "sit", "groom", "stretch"):
            self.set_state("petted", 3.2)
        elif self.state == "sleep":
            self.dur = max(self.dur or 0, self.st_t + 8)

    # ----------------------------------------------------------------- bubble / relax
    def bubble_clicked(self, mode, tag):
        if mode == "breath":
            self.stop_relax()
        else:
            self.bubble.close_bubble()
            if tag == "reminder":
                self.happy_t = 2.0
                self.sounds.play("purr")
                if self.state == "remind":
                    self.set_state("sit", 3)
                QTimer.singleShot(150, lambda: self.say("Purr-fect. Proud of you!", 3.5))
            elif tag == "relax_invite":
                self.start_relax()

    # ----------------------------------------------------------------- wellbeing
    def wellbeing_tick(self):
        w = self.well
        w.poll()
        now = time.monotonic()
        m = w.metrics()
        self.strain = w.strain(m)
        if self.tray and int(now) % 15 == 0:
            self.tray.setToolTip(f"Cat Helper - {CAT_NAME}\nTiredness: {self.strain}/100 ({w.level(self.strain)})")
        events, w.events = w.events, []
        busy = (self.paused or not self.isVisible() or self.state in ("relax", "drag", "duo")
                or self.bubble.mode or w.fullscreen)
        for kind, secs in events:
            if kind == "back":
                self.last_care = self.last_relax_invite = now
                if secs >= 300 and not busy:
                    self.happy_t = 2.0
                    self.sounds.play("purr")
                    self.say(f"Welcome back! A {fmt_minutes(secs / 60)} break - lovely. Feeling refreshed?", 6)
                return
        if busy or m["on_break"]:
            return
        if self.settings["wellbeing"]:
            lvl = w.level(self.strain)
            cooldown = {"tired": 25 * 60, "exhausted": 12 * 60}.get(lvl)
            if cooldown and now - self.last_care > cooldown:
                return self.care_nudge(m, lvl)
        mins = self.settings["relax_minutes"]
        if mins and now - self.last_relax_invite > mins * 60 and now - self.last_care > 5 * 60:
            self.last_relax_invite = now
            self.invite(random.choice(RELAX_INVITES))

    def care_nudge(self, m, lvl):
        self.last_care = self.last_relax_invite = time.monotonic()
        if m["late"]:
            text = f"It's {time.strftime('%H:%M')} and you're still going... you've done enough for today. Maybe wrap up soon?"
        elif m["work_min"] >= 75:
            text = f"You've been working for {fmt_minutes(m['work_min'])} without a real break. You seem tired - let's rest a moment?"
        elif m["density"] > 0.75:
            text = "You've been typing and clicking nonstop. Your hands and eyes need a breather."
        elif m["switch_rate"] > 4:
            text = "Lots of jumping between apps - feeling scattered? Let's slow down and breathe together."
        else:
            text = "You've been working really hard. How about a short break with me?"
        if lvl == "exhausted":
            text = "I'm a bit worried about you. " + text
        self.invite(text)

    def invite(self, text):
        """Ask the user to relax; clicking the bubble starts relax mode."""
        if self.supported() and self.state not in self.AIR:
            self.set_state("stretch", 4.0)               # a big yawn-stretch to set the mood
        self.sounds.play("chime")
        QTimer.singleShot(700, self.meow)
        self.say(text + "\n(click me to relax together)", 40, tag="relax_invite")

    def show_stats(self):
        m = self.well.metrics()
        score = self.well.strain(m)
        mood = {"fresh": "you're fresh", "busy": "busy but okay", "tired": "getting tired",
                "exhausted": "exhausted - please rest"}[self.well.level(score)]
        work = "You're on a break right now" if m["on_break"] else f"Working {fmt_minutes(m['work_min'])} since your last break"
        self.say(f"{work}\n"
                 f"Activity (last 10 min): {int(m['density'] * 100)}%\n"
                 f"App switching: {m['switch_rate']:.1f} per min\n"
                 f"Active today: {fmt_minutes(m['today_h'] * 60)}\n"
                 f"Tiredness: {score}/100 - {mood}", 12)

    def set_relax_minutes(self, mins):
        self.settings["relax_minutes"] = mins
        self.last_relax_invite = time.monotonic()
        save_settings(self.settings)

    def set_wellbeing(self, on):
        self.settings["wellbeing"] = on
        save_settings(self.settings)

    def start_relax(self):
        if self.state == "relax":
            return
        self.set_state("relax")
        self.bubble.breathe()
        self.act_relax.setChecked(True)
        self.place()

    def stop_relax(self, quiet=False):
        if self.bubble.mode == "breath":
            n = self.bubble.breath()[3]
            self.bubble.close_bubble()
        else:
            n = 0
        self.act_relax.setChecked(False)
        if self.state == "relax":
            self.set_state("sit", 4)
        if not quiet:
            self.happy_t = 2.0
            self.sounds.play("purr")
            msg = f"Lovely - {n} calm breath{'s' if n != 1 else ''}. Feeling softer?" if n else "Any time you need a calm moment, I'm here."
            QTimer.singleShot(150, lambda: self.say(msg, 5))

    # ----------------------------------------------------------------- menu
    def build_menu(self):
        m = QMenu()
        self.menu = m
        self.act_relax = QAction("Relax mode (breathe with me)", m, checkable=True)
        self.act_relax.triggered.connect(lambda on: self.start_relax() if on else self.stop_relax())
        m.addAction(self.act_relax)
        a = QAction("Play - chase my mouse!", m)
        a.triggered.connect(self.play_chase)
        m.addAction(a)
        a = QAction("Nap time", m)
        a.triggered.connect(lambda: self.do_if_free("sleep", random.uniform(30, 60)))
        m.addAction(a)
        a = QAction("Stretch with me", m)
        a.triggered.connect(lambda: self.do_if_free("stretch", 3.0))
        m.addAction(a)
        fr = m.addMenu("Friends")
        for act, label in (("dance", "Dance together"), ("tag", "Play tag"), ("fight", "Fight!")):
            a = QAction(label, fr)
            a.triggered.connect(lambda _=False, v=act: self.play_with_friend(v))
            fr.addAction(a)
        fr.addSeparator()
        a = QAction("Add another cat", fr)
        a.triggered.connect(self.add_another)
        fr.addAction(a)
        a = QAction("Play with other pets", fr, checkable=True)
        a.setChecked(self.settings["friends"])
        a.triggered.connect(self.set_friends)
        fr.addAction(a)
        a = QAction("Go to the other screen", m)
        a.triggered.connect(self.go_other_screen)
        m.addAction(a)
        m.addSeparator()

        rem = m.addMenu("Reminders")
        grp = QActionGroup(rem)
        for mins, label in ((0, "Off"), (15, "Every 15 minutes"), (30, "Every 30 minutes"),
                            (45, "Every 45 minutes"), (60, "Every hour")):
            act = QAction(label, rem, checkable=True)
            act.setChecked(self.settings["reminder_minutes"] == mins)
            act.triggered.connect(lambda _=False, v=mins: self.set_reminders(v))
            grp.addAction(act)
            rem.addAction(act)
        rem.addSeparator()
        act = QAction("Remind me now", rem)
        act.triggered.connect(self.remind)
        rem.addAction(act)

        rel = m.addMenu("Relax check-ins")
        grp = QActionGroup(rel)
        for mins, label in ((0, "Off"), (20, "Every 20 minutes"), (30, "Every 30 minutes"),
                            (45, "Every 45 minutes"), (60, "Every hour"), (90, "Every 1.5 hours")):
            act = QAction(label, rel, checkable=True)
            act.setChecked(self.settings["relax_minutes"] == mins)
            act.triggered.connect(lambda _=False, v=mins: self.set_relax_minutes(v))
            grp.addAction(act)
            rel.addAction(act)
        self.act_well = QAction("Notice when I'm working too hard", m, checkable=True)
        self.act_well.setChecked(self.settings["wellbeing"])
        self.act_well.triggered.connect(self.set_wellbeing)
        m.addAction(self.act_well)
        a = QAction("How am I doing?", m)
        a.triggered.connect(self.show_stats)
        m.addAction(a)
        m.addSeparator()

        self.act_mute = QAction("Mute sounds", m, checkable=True)
        self.act_mute.setChecked(self.settings["muted"])
        self.act_mute.triggered.connect(self.set_muted)
        m.addAction(self.act_mute)
        self.act_pause = QAction("Pause (cat stays still, no reminders)", m, checkable=True)
        self.act_pause.triggered.connect(self.set_paused)
        m.addAction(self.act_pause)

        size = m.addMenu("Cat size")
        grp = QActionGroup(size)
        for val, label in ((0.75, "Small"), (1.0, "Medium"), (1.35, "Large"), (1.8, "Huge")):
            act = QAction(label, size, checkable=True)
            act.setChecked(abs(self.scale_ - val) < 0.01)
            act.triggered.connect(lambda _=False, v=val: self.set_size(v))
            grp.addAction(act)
            size.addAction(act)
        coat = m.addMenu("Fur colour")
        grp = QActionGroup(coat)
        for name in COATS:
            act = QAction(name.capitalize(), coat, checkable=True)
            act.setChecked(self.settings["coat"] == name)
            act.triggered.connect(lambda _=False, n=name: self.set_coat(n))
            grp.addAction(act)
            coat.addAction(act)

        self.act_hide = QAction("Hide cat", m)
        self.act_hide.triggered.connect(self.toggle_visible)
        m.addAction(self.act_hide)
        self.act_startup = QAction("Start at login" if MAC else "Start with Windows", m, checkable=True)
        self.act_startup.setChecked(startup_enabled())
        self.act_startup.triggered.connect(self.set_startup)
        m.addAction(self.act_startup)
        m.addSeparator()
        a = QAction("Quit", m)
        a.triggered.connect(self.quit)
        m.addAction(a)

    def do_if_free(self, state, dur):
        if self.state == "relax":
            self.stop_relax(quiet=True)
        if not self.supported():
            return self.set_state("fall")
        self.set_state(state, dur)

    def play_chase(self):
        if self.state == "relax":
            self.stop_relax(quiet=True)
        if self.paused:
            self.act_pause.setChecked(False)
            self.paused = False
        self.meow()
        self.set_state("chase", 15)

    def set_reminders(self, mins):
        self.settings["reminder_minutes"] = mins
        self.last_remind = time.monotonic()
        save_settings(self.settings)

    def add_another(self):
        if sum(p.get("kind") == self.kind for p in self.peers.values()) >= len(NAMES) - 1:
            return self.say(f"{len(NAMES)} of us is plenty!", 3)
        try:
            start_another()
            self.say("A friend is on the way!", 3)
        except Exception as e:
            print("Could not start another:", e)

    def set_friends(self, on):
        self.settings["friends"] = on
        save_settings(self.settings)
        if not on:
            self.end_duo(quiet=True)

    def set_muted(self, on):
        self.sounds.muted = on
        self.settings["muted"] = on
        save_settings(self.settings)
        if on:
            self.sounds.stop()

    def set_paused(self, on):
        self.paused = on
        if on:
            if self.state == "relax":
                self.stop_relax(quiet=True)
            self.set_state("sit") if self.supported() else self.set_state("fall")
            self.say("Okay, I'll sit right here quietly.", 3)
        else:
            self.last_remind = time.monotonic()
            self.next_state()

    def set_size(self, v):
        self.scale_ = v
        self.settings["size"] = v
        save_settings(self.settings)
        self.apply_size()
        self.place()

    def set_coat(self, name):
        self.settings["coat"] = name
        save_settings(self.settings)
        if self.tray:
            self.tray.setIcon(make_icon(name))
        self.update()

    def set_startup(self, on):
        if not set_startup(on):
            self.act_startup.setChecked(startup_enabled())

    def toggle_visible(self):
        if self.isVisible():
            self.bubble.close_bubble()
            self.hide()
            self.act_hide.setText("Show cat")
        else:
            self.act_hide.setText("Hide cat")
            self.show()
            self.last = self.clock.elapsed() / 1000.0
            self.timer.setInterval(33)
            self.set_state("fall")
            self.y = self.area().bottom() + 1 - 200
            self.say("I'm back!", 2.5)

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger and not MAC:   # on a Mac the click opens the menu
            self.toggle_visible()

    def quit(self):
        self.board.leave()
        self.sounds.stop()
        if self.tray:
            self.tray.hide()
        self.app.quit()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)   # Ctrl+C / PyCharm stop button closes it
    app = QApplication(sys.argv)
    if MAC:
        try:
            from AppKit import NSApplication
            NSApplication.sharedApplication().setActivationPolicy_(1)   # accessory: menu bar only, no Dock icon
        except Exception:
            pass
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Cat Helper")
    # several copies may run at once; each one holds its own numbered lock
    for n in range(len(NAMES)):
        lock = QLockFile(QDir.tempPath() + (f"/cat_helper_{n + 1}.lock" if n else "/cat_helper.lock"))
        lock.setStaleLockTime(0)
        if lock.tryLock(0):
            use_copy(n)
            break
    else:
        print(f"Cat Helper: {len(NAMES)} are already running.")
        return 0
    app.setWindowIcon(make_icon(load_settings()["coat"]))
    cat = Cat(app, load_settings())
    code = app.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())

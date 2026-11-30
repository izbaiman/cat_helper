# Cat Helper 🐱

A calm little cat named **Mochi** who lives on top of your Windows desktop. She walks along the
taskbar, **jumps up onto your open windows and walks along their tops**, **hops from desktop icon to
desktop icon** when the desktop is showing, naps, grooms, stretches, sometimes runs or chases your
mouse, and gently reminds you to drink water, rest your eyes and stretch. There's also a **Relax mode**
where she curls up and breathes with you.

Everything (the cat drawing and the sounds) is made in code. There are no image files to download.

---

## Sharing it: CatHelper.exe

`dist\CatHelper.exe` is a single file that runs on any Windows 10/11 PC. Nobody needs Python.
To share it, send people **`dist\CatHelper.zip`**. It contains the exe and a short
"How to use" guide (`SHARE_GUIDE.txt`).

- The first time someone runs it, Windows may say **"Windows protected your PC"**. They click **More info → Run anyway**. This appears for any app without a paid code-signing certificate.
- Some company antivirus tools are suspicious of new, unsigned exe files. If it gets blocked, ask IT to allow it.
- The exe keeps its settings and sounds in `%APPDATA%\CatHelper`, so it can live anywhere (Desktop, Downloads...).

**To rebuild the exe after changing `cat.py`:**

```powershell
.\.venv311\Scripts\python.exe CAT_HELPER\build_exe.py
```

This takes about a minute and writes `dist\CatHelper.exe` and `dist\CatHelper.zip`.

---

## Noticing when you're tired or overworking

Mochi keeps an eye on your work *rhythm* and works out a **tiredness score from 0 to 100**. It goes up with:

- **how long you've worked without a break**. Not touching the keyboard or mouse for 3 minutes counts as a break.
- **how constant your typing and clicking are** over the last 10 minutes
- **how often you jump between apps**, which is a sign of being rushed or scattered
- **working late**, after 10 pm
- **a long day** of activity overall

When the score reaches *tired*, she stretches, meows and suggests a break, for example
*"You've been working for 1 h 40 min without a real break..."*. She does this at most every
25 minutes, or every 12 minutes when you're *exhausted*. Click her bubble and she starts
**Relax mode** with you. When you come back from a break of 5+ minutes she welcomes you back.
She also gets sleepier herself when you're tired.

**Privacy:** she only checks *whether* there was keyboard or mouse input in the last second (the
same thing Windows uses for the screen-saver) and *whether* the active window changed. She never
reads what you type, what's on screen or your camera, and nothing is stored or sent anywhere.
She also stays quiet while a full-screen app (a presentation, video or game) is open.

Menu options for this:
- **Relax check-ins**: a gentle "let's breathe together" invitation every 20, 30, 45 (the default), 60 or 90 minutes, or Off.
- **Notice when I'm working too hard**: turns the tiredness sensing on or off.
- **How am I doing?**: shows your current stats: time since your last break, activity level, app switching, active time today and your tiredness score.

You can also hover over the tray icon to see your tiredness score.

---

## How to start it (from the Python code)

**Easiest:** double-click **`Start Cat Helper.bat`** in this folder.

**From PyCharm:** open `CAT_HELPER/cat.py` and press the green ▶ Run button
(make sure the interpreter is the project's `.venv311`).

**From a terminal** (PowerShell, in the `FACE_RECOGNITION` folder):

```powershell
.\.venv311\Scripts\python.exe CAT_HELPER\cat.py
```

The only library it needs is **PySide6**. It's already installed in `.venv311`. If you ever use a
different Python, install it with:

```powershell
pip install -r CAT_HELPER\requirements.txt
```

Starting it again adds another cat (up to four).

---

## Playing with the cat

| Do this | What happens |
|---|---|
| **Click** the cat | She purrs and little hearts float up |
| **Move your mouse back and forth** over her | Petting! Same purrs and hearts |
| **Drag** her | You pick her up by the scruff. Let go and she falls back down (you can even toss her) |
| **Double-click** | Zoomies! She meows and dashes across the screen |
| **Right-click** the cat, or the cat icon in the tray (bottom-right, maybe under the `^` arrow) | Opens the menu |
| **Left-click the tray icon** | Hides or shows the cat |

### Climbing around the screen

- Mochi can stand on the **top edge of any open window** (not minimized) where that edge isn't covered by another window. She also stands on the **taskbar** and on **desktop icons**.
- She crouches and **leaps** between them on her own, and **walks along** a window's top edge.
- On desktop icons she likes to **hop from one icon to the next**. You'll only see this when the icons are showing, for example after you minimize everything or press `Win + D`.
- **Move a window she's sitting on** and she rides along with it.
- **Close, minimize or maximize** that window, or cover her spot with another window, and she falls to whatever is below: another window, an icon or the taskbar.
- You can also **drag her and drop her onto a window**.
- Maximized windows have no top edge she can reach, so with everything maximized she stays on the taskbar.

Clicks only land on the cat itself. Everything around her is "see-through" to the mouse, so she
never gets in the way of your other windows.

## The menu

- **Relax mode (breathe with me)**: Mochi curls up and a breathing guide appears: *breathe in 4s, hold 2s, breathe out 6s*. Her body rises and falls with the circle. Click the bubble (or untick the menu item) when you're done.
- **Play - chase my mouse!**: she chases your cursor around the screen for about 15 seconds.
- **Nap time** / **Stretch with me**: ask her to do it now.
- **Reminders**: Off, or every 15, 30 (the default), 45 or 60 minutes. You'll hear a soft chime and see a gentle message about water, eyes, stretching, a short walk or relaxing your shoulders. Click the bubble to say "done". **Remind me now** shows one straight away.
- **Mute sounds**: turns off the purr, meow and chime.
- **Pause**: she sits still in one spot and the reminders stop until you untick it.
- **Cat size**: Small, Medium, Large or Huge.
- **Fur colour**: Ginger, Grey, Black or Cream.
- **Hide cat**: hides her (the tray icon stays so you can bring her back).
- **Start with Windows**: tick it and Mochi starts automatically when you log in. Untick it to stop that.
- **Quit**: closes the app.

Your choices are saved in `settings.json` next to `cat.py`.

## Start with Windows (another way)

The **Start with Windows** menu item is the simplest way. If you prefer doing it by hand:
press `Win + R`, type `shell:startup`, press Enter, and put a shortcut to
`Start Cat Helper.bat` in the folder that opens.

## Good to know

- She uses very little CPU: about 5–7% of one core, including checking where your windows are about 8 times a second. When she's hidden she does almost nothing.
- She uses all your monitors and climbs windows on any of them.
- If she's in the way of a full-screen video or game, left-click the tray icon to hide her.
- To stop her from PyCharm, press the red ■ Stop button. You can also use **Quit** in the menu.

## Files

| File | What it is |
|---|---|
| `cat.py` | The whole app (drawing, behaviour, menu, sounds) |
| `build_exe.py` | Builds `dist\CatHelper.exe` and `dist\CatHelper.zip` |
| `SHARE_GUIDE.txt` | The short guide that goes inside the zip |
| `cat.ico` | App icon (generated by `build_exe.py`) |
| `Start Cat Helper.bat` | Double-click launcher |
| `requirements.txt` | The one library it needs (PySide6) |
| `sounds/` | Purr / meow / chime, generated automatically on first run |
| `settings.json` | Your saved menu choices (created automatically) |

---

## More than one screen

She walks, climbs and naps on every monitor. Now and then she runs to the edge of one and leaps to
the next. You can also drag or throw her across, let her chase your mouse over, or right-click >
**Go to the other screen**.

## Playing and fighting with other pets

When **Zombie Helper** is running too, the two notice each other. Every few minutes, if both are free, they meet up to:

- **dance** - hop together, then take turns
- **play tag** - and swap who chases halfway
- **fight** - swipes, stars, a dust cloud, and a random winner; then they make up

You can also run up to four of the same pet: start the app again, or right-click > **Friends** > **Add another cat**.
Each copy has its own name, look and settings (`settings_2.json`...). Extra copies start with reminders,
relax check-ins and tiredness sensing off, so you aren't reminded several times.

Right-click > **Friends** to start one yourself, or untick **Play with other pets** to switch it off.
They never do this while you use a full-screen app, during Relax mode, or when paused.
The apps find each other through a small file in this computer's temp folder. Nothing goes over the network.

`friends.py` holds all of this. It is needed next to `cat.py`, and the copies in both folders must stay identical.

---

## On a Mac 🍎

The same `cat.py` runs on macOS too.

**Run it from the code:** copy this folder to the Mac and double-click **`Start Cat Helper.command`**.
The first run sets up its own Python environment, which takes a minute or two. You need Python 3
from [python.org](https://www.python.org/downloads/macos/).

**Mac app built on Windows (no Mac needed):** run `python CAT_HELPER/build_mac_app.py`. It writes
**`dist\CatHelper-mac.zip`** (a few hundred KB) with `CatHelper.app` inside. It works on Apple Silicon and Intel Macs,
but the Mac needs [Python 3](https://www.python.org/downloads/macos/): the first time it opens, it downloads
what it needs into `~/Library/Application Support/CatHelper` (internet, about a minute). After that it opens instantly.

**Fully self-contained Mac app (Python built in):** on the Mac, double-click **`Build Mac App.command`**. It writes
`dist/CatHelper.app` and **`dist/CatHelper-mac.zip`**. Send the zip to other Mac users, together with
`SHARE_GUIDE_MAC.txt`, which goes inside the zip. A Mac app can only be built on a Mac, just like the
Windows `.exe` can only be built on Windows.

- If double-clicking a `.command` file does nothing or says it isn't allowed (copying from Windows can
  remove the "executable" flag), open Terminal in this folder and run `bash "Build Mac App.command"`.
- The app is built for the kind of Mac you build it on: Apple Silicon (M1 and newer) or Intel.
- It isn't signed with a paid Apple developer certificate. The first time, people **right-click →
  Open**, or go to **System Settings → Privacy & Security → Open Anyway**.

**Differences on a Mac:**
- The icon lives in the **menu bar** at the top of the screen, not the Dock. Clicking it opens the menu.
- Open the menu by right-clicking her, with a two-finger click, or with Control-click.
- She walks just above the Dock and climbs your open windows. She **can't hop on Finder desktop icons**,
  because macOS doesn't tell other apps where those are.
- **Start at login** (instead of "Start with Windows") adds her to `~/Library/LaunchAgents`.
- Settings and sounds live in `~/Library/Application Support/CatHelper` for the built app.

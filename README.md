# Proko Offline

A native Qt 6 (PySide6) desktop app for your own [proko.com](https://www.proko.com) account:

- **Sign in** with email + password (incl. 2FA codes), with the real proko.com page in an
  embedded browser (Google/Apple sign-in), or by importing a `cookies.txt` export.
- **My courses**: every course you're enrolled in, with covers, lesson counts, and offline progress.
- **Stream** lessons in a built-in player (HLS via Qt Multimedia's FFmpeg backend): resume
  where you left off, 0.5–2× speed, subtitles, fullscreen, keyboard shortcuts, autoplay next.
- **Download** single lessons or a whole course (1080p H.264 + AAC, English captions embedded)
  plus all lesson/course **attachments** (PDFs, brushes, source videos…). Parallel downloads
  with progress, cancel and retry.
- **Offline mode**: downloaded courses open and play without a connection.

## Install

Arch Linux: from the `[geeks.gay]` repo (`pacman -S prokoffline`), or build it yourself:

```sh
cd packaging/arch && makepkg -si
```

## Run from source

```sh
# Arch: pacman -S pyside6 qt6-multimedia-ffmpeg qt6-webengine python-requests yt-dlp ffmpeg
./run.sh                # or: python3 -m prokoffline
# or install it:  pip install --user -e .  &&  prokoffline
```

`ffmpeg` must be on PATH for merging video+audio and embedding subtitles.

## Where things live

| What | Where |
|---|---|
| Offline library (configurable) | `~/Videos/Proko/<Course>/NN - Lesson.mp4`, `…/Files/…` |
| Course metadata for offline use | `~/Videos/Proko/<Course>/course.json` |
| Session cookies (mode 600) | `~/.local/share/prokoffline/session.cookies` |
| Image cache | `~/.cache/prokoffline/images` |
| Settings, resume positions | `~/.config/prokoffline/prokoffline.conf` |

## Shortcuts

Space/K play-pause · J/L ±10 s · ←/→ ±5 s · ↑/↓ volume · F fullscreen · M mute ·
Shift+N / Shift+P next/previous lesson · Shift+< / Shift+> speed · Ctrl+1/2/, pages · Ctrl+R refresh

## Code layout

```
prokoffline/
  api.py          Proko REST client (no Qt) + Vimeo stream resolution
  library.py      on-disk offline library
  downloads.py    download queue (yt-dlp for videos, signed URLs for files)
  workers.py      thread pool → GUI-thread callbacks
  images.py       cached async image loader
  theme.py icons.py settings.py
  ui/             login, library grid, course page, player, downloads, settings
```

For personal use with content you've purchased. Downloads stay on your machine.

# PencilPad

Draw or annotate on your iPad with Apple Pencil, and every sketch lands on your Mac as a PNG, already on the clipboard.

PencilPad is one Python file and one HTML page. The Mac runs a small server on your Wi-Fi; the iPad opens it in Safari (or as a Home Screen app). Nothing to install on the iPad, no accounts, no cloud, and no Python packages beyond the standard library.

## What you can do

- **Draw:** paint, smudge and erase with Apple Pencil pressure and tilt, from a brush library.
- **Layers:** add, hide and reorder layers, with per-layer opacity and blend modes.
- **Edit:** selection, transform, colour adjustments, eyedropper, and undo/redo.
- **Annotate anything:** paste an image or a photo, load an image by its web address, or grab the Mac's screen and draw on top of it.
- **Send to Mac:** saves the canvas to `sketches/sketch-YYYYMMDD-HHMMSS.png`, updates `sketches/latest.png`, copies the image to the Mac clipboard and shows a notification.
- **Gallery:** reopen recent sketches from the Mac on the iPad.

## Quick start

Requirements: a Mac with Python 3.10+ and an iPad on the same Wi-Fi.

```bash
python3 pencilpad.py
```

or double-click `PencilPad.command`. It prints an address like:

```
http://Your-Mac.local:8765/?k=AbC123xy
```

Open that address in Safari on the iPad. Tip: Share, then **Add to Home Screen**, gives you a full-screen app icon.

To wait for the next sketch from a script (it prints the new file's path):

```bash
python3 pencilpad.py wait        # waits up to 900 s
python3 pencilpad.py wait 120    # custom timeout in seconds
```

Use another port with `PENCILPAD_PORT=9000 python3 pencilpad.py`.

## How it works

| Endpoint | What it does |
|---|---|
| `GET /` | Serves the drawing app (`pad.html`) |
| `POST /save` | Receives a PNG, saves it, updates `latest.png`, copies it to the clipboard |
| `GET /list`, `GET /file` | Lists and serves recent sketches for the gallery |
| `GET /fetch?url=` | Downloads an image for the iPad, since Safari can't read other sites' images directly |
| `GET /screenshot` | Captures the Mac's main screen to annotate |

## Security

- Every request needs the key in the address (`?k=...`), compared in constant time. The key is created once with `secrets.token_urlsafe` and kept in `.token` (mode 600), so a Home Screen bookmark keeps working.
- The server listens on your local network over plain HTTP. Use it on a network you trust, and stop it (Ctrl+C) when you're done.
- Uploads must be PNGs (80 MB max); image downloads are limited to 25 MB and must really be images; gallery file names are checked against a strict pattern, so no other files can be read.

## Notes

- **Mac screen** needs Screen Recording permission for the app that runs the server (System Settings, Privacy & Security).
- The clipboard copy and notification use `osascript`, so they are macOS only; the drawing page works in any modern browser.

## License

MIT

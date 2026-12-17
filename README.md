# PencilPad

Draw or annotate on your iPad with Apple Pencil, and every sketch lands on your Mac as a PNG, already on the clipboard.

PencilPad is one Python file and one HTML page. The Mac runs a small server on your Wi-Fi; the iPad opens it in Safari (or as a Home Screen app). Nothing to install on the iPad, no accounts, no cloud, and no Python packages beyond the standard library.

![Annotating a web page on the iPad: the number is circled and a handwritten note says "make this number bigger!"](docs/screenshots/01-annotate.png)

## What you can do

- **Draw:** paint, smudge and erase with Apple Pencil pressure and tilt, from a brush library.
- **Layers:** add, hide and reorder layers, with per-layer opacity and blend modes.
- **Edit:** selection, transform, colour adjustments, eyedropper, and undo/redo.
- **Annotate anything:** paste an image or a photo, load an image by its web address, or grab the Mac's screen and draw on top of it.
- **Send to Mac:** saves the canvas to `sketches/sketch-YYYYMMDD-HHMMSS.png`, updates `sketches/latest.png`, copies the image to the Mac clipboard and shows a notification.
- **Gallery:** reopen recent sketches from the Mac on the iPad.

## Quick start

Requirements: a Mac with Python 3.10+ and an iPad on the same Wi-Fi. No packages to install.

```bash
git clone https://github.com/wi-fi2/pencilpad.git
cd pencilpad
python3 pencilpad.py
```

It prints an address like `http://Your-Mac.local:8765/?k=AbC123xy`. Open it in Safari on the iPad. Use another port with `PENCILPAD_PORT=9000 python3 pencilpad.py`.

## How to use it, step by step

Screenshots are at iPad landscape size (1180 x 820 points).

### 1. Start PencilPad on your Mac

Run `python3 pencilpad.py` (or double-click `PencilPad.command`). It prints the address for your iPad, including a private key (`?k=...`).

### 2. Open it on your iPad

Open the printed address in Safari on the iPad (same Wi-Fi). Then tap Share and **Add to Home Screen**, so next time PencilPad opens full screen like an app.

### 3. Draw

![A hand-drawn flow diagram: draw on iPad, Send to Mac, PNG + clipboard](docs/screenshots/03-sketch.png)

The toolbar, left to right:

| Where | Buttons |
|---|---|
| Top left | **Gallery**, **Actions** (wrench), **Adjustments** (wand), **Selection** (lasso), **Transform** (arrow), **Send to Mac** (paper plane) |
| Top right | **Paint**, **Smudge**, **Erase**, **Layers**, and the **colour** circle |
| Left side | Brush **size** slider, **eyedropper**, brush **opacity** slider, **undo** and **redo** |

Apple Pencil pressure changes the stroke width and opacity, and with the sketching brushes, tilting the Pencil shades like the side of a real pencil. By default only the Pencil draws, so your palm and fingers never leave marks.

### 4. Pick a brush

![The Brush Library with Sketching, Inking, Calligraphy, Painting, Airbrushing, Textures and Utility sets](docs/screenshots/04-brushes.png)

Tap the active Paint, Smudge or Erase icon again to open the **Brush Library**. Tap the selected brush once more to tune it in **Brush Studio**.

### 5. Choose a colour

![The colour panel: hue ring, saturation and brightness square, HSB sliders, hex field, recent colours and palette](docs/screenshots/05-colours.png)

Tap the colour circle (top right). Use the ring and square, the H/S/B sliders, or type a hex value. Tap a palette swatch to use it; hold a swatch to remove it. Drag the colour circle onto the canvas to fill an area (ColorDrop).

### 6. Use layers

![The Layers panel with a text layer, a photo layer, Layer 1 and the background colour](docs/screenshots/06-layers.png)

Tap **+** to add a layer, the tick to hide one, and the letter (**N** for Normal) to change its blend mode and opacity. Tap the selected layer for more options, such as moving it up or down or merging it.

### 7. Annotate an image or your Mac screen

![The Actions menu: paste an image, insert a photo, insert the Mac screen, new canvas from the Mac screen, add text, copy canvas to a new layer](docs/screenshots/07-actions.png)

Open **Actions** (wrench), then **Add**:

- **Paste an image** from the web or Photos (paste it, or paste its address and PencilPad downloads it through your Mac).
- **Insert a photo** from the iPad.
- **Insert Mac screen** grabs what is on your Mac's display, so you can mark it up from the couch.
- **Add text** places typed text in fonts like Hand, Marker or Mono.

![A web page inserted into the canvas with transform handles and Flip, Rotate, Fit to canvas, Cancel and Done buttons](docs/screenshots/02-insert-image.png)

An inserted image opens with handles: drag to move it, pull a corner to resize it, or tap **Fit to canvas**, then **Done**. Draw on top of it with any brush, like the circle, arrow and note at the top of this page.

### 8. Send it to your Mac

![The toast after sending: "Sent sketch-20261217-163119.png, on your Mac clipboard"](docs/screenshots/08-send-to-mac.png)

Tap the **paper plane**. A moment later the picture is:

- saved as `sketches/sketch-YYYYMMDD-HHMMSS.png` next to `pencilpad.py`,
- copied over `sketches/latest.png`,
- on your Mac clipboard, ready to paste into Slack, a doc or a chat,
- announced with a macOS notification.

This is the PNG that landed on the Mac for the annotation above:

![The saved PNG on the Mac: the annotated web page](docs/screenshots/10-saved-on-mac.png)

### 9. Find past sketches in the Gallery

![The Gallery: the open artwork, plus every sketch sent to the Mac](docs/screenshots/09-gallery.png)

**Gallery** (top left) shows your canvases and everything already sent to the Mac. Tap a sent sketch to keep drawing on it. You can also start a **New canvas**, one **From Mac screen** or one **From photo**.

### Gestures

| Gesture | What it does |
|---|---|
| Two-finger tap | Undo |
| Three-finger tap | Redo |
| Four-finger tap | Hide or show the interface |
| Pinch | Zoom and rotate the canvas; a quick pinch in fits it to the screen |
| One-finger drag | Move the canvas |
| Touch and hold with one finger | Eyedropper |
| Hold the Pencil still at the end of a stroke | QuickShape: snaps to a straight line, circle, rectangle and so on |

### Waiting for a sketch from a script

`python3 pencilpad.py wait` blocks until the next sketch arrives and prints its path, which makes it easy to ask someone (or yourself) for a drawing from a script or an AI coding agent:

```bash
python3 pencilpad.py wait        # waits up to 900 s
python3 pencilpad.py wait 120    # custom timeout in seconds
```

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

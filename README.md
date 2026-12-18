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
- **Talk to AI agents:** an agent (Claude, Codex, Gemini, T3 Code) can send a screenshot and a question to the iPad and get your annotated answer back; from the iPad you can send a prompt with your sketch into a T3 Code thread and read the reply. See [Work with AI agents](#work-with-ai-agents-claude-codex-gemini-t3-code).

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
| Top left | **Gallery**, **Agents** (speech bubble, see [Work with AI agents](#work-with-ai-agents-claude-codex-gemini-t3-code)), **Actions** (wrench), **Adjustments** (wand), **Selection** (lasso), **Transform** (arrow), **Send to Mac** (paper plane) |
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

## Work with AI agents (Claude, Codex, Gemini, T3 Code)

PencilPad can pass screenshots back and forth between your iPad and an AI coding agent, in both directions.

- **Agent to iPad:** the agent sends you a picture (a file, or a screenshot of your Mac) with a question. You mark it up with the Pencil and reply; the agent gets your annotated image and your note.
- **iPad to agent:** you write a prompt on the iPad, attach the canvas, and send it straight into a [T3 Code](https://t3.codes) thread. The agent's reply appears on the iPad.

### An agent asks you something

When an agent sends something, a banner slides down on the iPad and the speech-bubble button shows a badge:

![A banner on the iPad: Claude asks which part of the checkout to change, with a thumbnail of the screenshot](docs/screenshots/11-agent-question.png)

Tap **Open**. The picture opens as a new canvas, with your drawing layer on top and the question pinned above it. Circle things, write, point:

![The checkout screenshot with the "Continue to payment" button circled in red and "make this a big blue button" written below](docs/screenshots/12-agent-annotate.png)

Tap **Reply**, add a typed note if you like, and **Send reply**. **Decline** tells the agent you won't answer. The ✕ on the question bar just hides it; the question stays in the speech-bubble inbox under **From agents** until you answer.

![The reply sheet with a typed note and the Send the canvas option](docs/screenshots/13-agent-reply.png)

If the agent is still waiting, it gets the answer right away. If it stopped waiting and it runs in T3 Code, PencilPad posts your answer into its thread as a new message, so nothing is lost.

### How agents send to the iPad

**From any terminal** (any agent that can run commands can use this):

```bash
python3 pencilpad.py ask "Which button should be bigger? Circle it." --image shot.png
python3 pencilpad.py ask "What looks wrong here?" --screen        # sends a screenshot of the Mac
python3 pencilpad.py show result.png "Here is the new layout"        # show only, don't wait
```

`ask` waits (15 minutes by default, `--timeout` to change), then prints your note and the path of your annotated PNG (`--json` for JSON). Exit codes: 0 answered, 2 timed out, 3 declined. If PencilPad isn't running, `ask` and `show` start it in the background.

**As MCP tools**, so the agent sees your sketch as an image without reading a file. `pencilpad_mcp.py` is an MCP server (standard library only) with four tools:

| Tool | What it does |
|---|---|
| `ipad_ask` | Shows a question and a picture (`image_path` or `mac_screen`) and waits for your annotated reply |
| `ipad_show` | Shows a picture without waiting |
| `ipad_wait` | Keeps waiting for an earlier question |
| `ipad_latest_sketch` | Returns the newest sketch you sent from the iPad |

Add it to your harness:

```bash
claude mcp add --scope user pencilpad -- python3 /path/to/pencilpad/pencilpad_mcp.py   # Claude Code
codex mcp add pencilpad -- python3 /path/to/pencilpad/pencilpad_mcp.py                 # Codex
```

In T3 Code, add it once under the environment's MCP servers (command `python3`, argument the path to `pencilpad_mcp.py`) and every provider gets it. Any other MCP client can launch it the same way, over stdio.

Then just ask, for example: *"Show my Mac screen on the iPad and ask me which panel to redesign."*

### Send a prompt from the iPad to T3 Code

Tap the speech bubble, then **Send to T3 Code**. Pick a thread (your recent threads, grouped by project) or **＋ New thread in** a project, write the prompt, keep **Attach this canvas** on, and tap **Send**:

![The Agents sheet: a new thread in a project is selected and a prompt is typed, with Attach this canvas checked](docs/screenshots/14-send-to-t3.png)

The prompt goes to the thread with the path of your sketch, which the agent opens and looks at. A busy thread gets it as its next turn; nothing is interrupted. The sheet follows the thread and shows the agent's reply when it's done, with a link to open the thread in T3 Code:

![The agent's reply shown on the iPad: it identified the circled Continue to payment button and the request to make it big and blue](docs/screenshots/15-t3-reply.png)

This uses T3 Code's `t3` command on the Mac (`t3 thread send`, `t3 thread start`, `t3 thread show`), so T3 Code must be installed and running. A new thread uses the project's default model, or the model of your most recent thread if the project has none.

## How it works

| Endpoint | What it does |
|---|---|
| `GET /` | Serves the drawing app (`pad.html`) |
| `POST /save` | Receives a PNG, saves it, updates `latest.png`, copies it to the clipboard |
| `GET /list`, `GET /file` | Lists and serves recent sketches for the gallery |
| `GET /fetch?url=` | Downloads an image for the iPad, since Safari can't read other sites' images directly |
| `GET /screenshot` | Captures the Mac's main screen to annotate |
| `POST /push` | An agent sends a question and a picture (base64 PNG, or `screen: true`) to the iPad inbox |
| `GET /inbox`, `GET /inbox/image` | The iPad polls for new questions every 2.5 s and loads their pictures |
| `POST /reply` | The iPad answers (note + PNG) or declines a question |
| `GET /wait?id=` | Long poll: an agent waits for the answer to its question |
| `GET /t3/targets`, `POST /t3/send`, `GET /t3/show` | Lists T3 Code threads, sends a prompt (and sketch) to one, and reads its reply, through the `t3` command |

Questions live in `inbox/` next to the script (one JSON file each, plus the picture), so they survive a restart.

## Security

- Every request needs the key in the address (`?k=...`), compared in constant time. The key is created once with `secrets.token_urlsafe` and kept in `.token` (mode 600), so a Home Screen bookmark keeps working.
- The server listens on your local network over plain HTTP. Use it on a network you trust, and stop it (Ctrl+C) when you're done.
- **Agent prompts:** anyone with the key can send prompts into your T3 Code threads, and those agents can run commands on your Mac. Treat the key like a password, use PencilPad only on a network you trust, and start it with `PENCILPAD_AGENTS=0 python3 pencilpad.py` to turn sending prompts off. Questions from agents (`/push`) and the MCP server only talk to the server on this Mac.
- Uploads must be PNGs (80 MB max); image downloads are limited to 25 MB and must really be images; gallery file names are checked against a strict pattern, so no other files can be read.

## Notes

- **Mac screen** needs Screen Recording permission for the app that runs the server (System Settings, Privacy & Security).
- Late answers reach a T3 Code agent through `$T3CODE_THREAD_ID`, which T3 Code sets for its agents. Some harnesses don't pass environment variables to MCP servers; then only a waiting agent gets the answer.
- The clipboard copy and notification use `osascript`, so they are macOS only; the drawing page works in any modern browser.

## License

MIT

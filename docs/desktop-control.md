# Control the desktop window

A debug build of the desktop app can be driven from the same computer: open a page, click, type, make a move, take a picture and read the log. It shows faults that appear only in the real window. Release builds do not contain this code, and the package check fails when one does.

## Turn it on

Start a debug build with `SPOT64_CONTROL=1`, or choose **Developer → Turn control on or off**. While control is on, the window title is **Spot64 Dev: CONTROL IS ON**. It is off again when the app closes.

A debug build has its own data folder (`org.spot64.desktop.debug`) and can run beside an installed Spot64. `SPOT64_DATA_DIR` names another folder.

On macOS 14 and later, each debug data folder has its own persistent WebKit store. Reopen the same folder to resume the same player. On older macOS versions each launch uses a private WebKit session and opens on **Play** with a new player.

## Use it

`control.json` in the data folder holds the port and the key while control is on. Only your user account can read it. The key is new each time.

```sh
python scripts/desktop-control.py DATA_DIR open path=/analysis
```

| Action | Fields | What it does |
|---|---|---|
| `status` | | The page, its title and the window size |
| `open` | `path` | Opens a page of Spot64 |
| `click` | `target` | Clicks a control, by its text or a CSS selector |
| `type` | `target`, `text` | Fills a field |
| `key` | `name` | Sends a key to the focused control |
| `read` | `target` (optional) | The visible text |
| `measure` | `target` | Position and size |
| `move` | `from`, `to` | Clicks the two squares on Linux and Windows. On macOS it uses the board’s move-entry form. The command checks that the piece reached its destination and reports an error for an unconfirmed move. |
| `size` | `width`, `height` | Changes the window size |
| `picture` | | Saves a PNG of the page in `control-pictures/` |
| `log` | | The end of the server log |
| `off` | | Turns control off |

## Scenarios

`scripts/desktop-scenarios.py` runs a fixed set of checks through the same control and keeps the evidence: a picture before and after each interaction, every answer, the platform, and the build it ran on.

```sh
python scripts/desktop-scenarios.py --app EXECUTABLE --build-commit SHA --out EVIDENCE_DIR
python scripts/desktop-scenarios.py --attach DATA_DIR --build-commit SHA --out EVIDENCE_DIR --scenario move
```

`--app` starts the debug build with control on and a new, empty data folder, and stops it and removes the folder at the end, so the run never touches your games. On macOS it also removes the WebKit store the debug build made for that folder under `~/Library/WebKit/<bundle identifier>/WebsiteDataStore/`. The report lists anything it could not remove. The executable of a debug build (`pnpm --dir apps/spot64-desktop tauri build --debug`) is `apps/spot64-desktop/src-tauri/target/debug/spot64-desktop` (`.exe` on Windows); on macOS use the one inside the bundle, `…/target/debug/bundle/macos/Spot64.app/Contents/MacOS/spot64-desktop`. `--attach` drives a debug build that you started yourself with `SPOT64_CONTROL=1`. `--build-commit` is the full SHA of the commit you built the app from (`git rev-parse HEAD` in that checkout); with `--app` the record also has the executable's SHA-256.

| Scenario | What it does |
|---|---|
| `launch` | Always runs first. With `--app`, waits for the **Play** board and for **Start game** to become available, then takes a picture without starting a game. With `--attach`, takes a picture of the screen already open. |
| `screens` | Opens Today, Play, Your games, Analysis, Import games, Train, Puzzles and Profile, checks that the window title names each one, and takes a picture of each. |
| `sizes` | Sets the window to 1280×800, 1024×768 and 800×600, measures the Analysis board at each and says whether it is square (#43). |
| `move` | On the Analysis board, e2–e5 must be refused and e2–e4 must land, with pictures before and after. |

The evidence folder must be new or empty. It receives `report.md`, a summary to paste into a pull request; `manifest.json`, with every step and answer, the build commit and the commit of the checkout that ran the script; and one folder of pictures per scenario. The run exits with 1 when any answer differs from the expected one, and the report lists those steps.

### Which system runs what

Browser tests and CI pictures do not prove these: each system has its own web view (WebKitGTK, WebView2, WKWebView), window frame, display scaling and way of entering moves. CI does not run the scenarios, because they need a desktop session with a debug build. Run them on each system a change can affect and attach the report and pictures to the pull request.

| Check | Linux | Windows | macOS |
|---|---|---|---|
| `launch`, `screens`, `sizes` | Run the scenarios | Run the scenarios | Run the scenarios |
| `move` | Mouse clicks on the squares | Mouse clicks on the squares | The board's move-entry form, not the mouse |
| Settings, the **Developer** menu, file dialogs, the updater and installers | Manual | Manual | Manual |
| Screen readers, a second monitor or a change of display scaling | Manual | Manual | Manual |
| Release builds contain no control code | CI package check | CI package check | CI package check |

## Limits

- It listens on this computer only and answers only with the key.
- It sees only the page of the Spot64 window, and runs only the actions above.
- It cannot click or type in Settings, and updates are refused while it is on.
- To type in a field, use its CSS selector, for example `type target=textarea text="1. e4 e5 *"` on **Import games**.
- `move` checks that the same piece reached the destination, so a promotion reports that the board did not confirm the move even when it was played.
- On macOS a window hidden behind others can give a stale picture; keep the Spot64 window in front during a run.

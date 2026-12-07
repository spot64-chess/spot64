# Control the desktop window

A debug build of the desktop app can be driven from the same computer: open a page, click, type, make a move, take a picture and read the log. It shows faults that appear only in the real window. Release builds do not contain this code, and the package check fails when one does.

## Turn it on

Start a debug build with `SPOT64_CONTROL=1`, or choose **Developer → Turn control on or off**. While control is on, the window title is **Spot64 Dev: CONTROL IS ON**. It is off again when the app closes.

A debug build has its own data folder (`org.spot64.desktop.debug`) and can run beside an installed Spot64. `SPOT64_DATA_DIR` names another folder.

On macOS 14 and later, each debug data folder has its own persistent WebKit store. Reopen the same folder to resume the same player. On older macOS versions each launch uses a private WebKit session and starts at Welcome.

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

## Limits

- It listens on this computer only and answers only with the key.
- It sees only the page of the Spot64 window, and runs only the actions above.
- It cannot click or type in Settings, and updates are refused while it is on.
- To type in a field, use its CSS selector, for example `type target=input text=Alex` on the Welcome screen.

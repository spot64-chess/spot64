//! Drive the main window from this computer. Debug builds only: `main.rs` compiles this
//! module under `debug_assertions`, so a release build does not contain it.
//!
//! Off until the developer turns it on in the menu or starts the app with
//! `SPOT64_CONTROL=1`. While it is on, the window title says so and
//! `control.json` in the data folder holds the port and the key. A client sends one JSON
//! line on a loopback connection and reads one JSON line back.

use crate::server::new_token;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    fs::{self, OpenOptions},
    io::{self, BufRead, BufReader, Read, Write},
    net::{Ipv4Addr, TcpListener, TcpStream},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering},
        mpsc, Mutex,
    },
    thread,
    time::Duration,
};
use tauri::{AppHandle, Manager, WebviewWindow};

const MAX_REQUEST: u64 = 64 * 1024;
const ANSWER_LIMIT: Duration = Duration::from_secs(20);
const LOG_TAIL: usize = 64 * 1024;
/// The string that `scripts/desktop-package-smoke.py` refuses in a packaged binary.
pub const MARK: &str = "spot64-debug-control-v1";

static ON: AtomicBool = AtomicBool::new(false);
static SESSION: AtomicU64 = AtomicU64::new(0);
static FILE: Mutex<Option<PathBuf>> = Mutex::new(None);

/// Updates are refused while a helper controls the window.
pub fn on() -> bool {
    ON.load(Ordering::Acquire)
}

#[derive(Deserialize)]
struct Call {
    key: String,
    #[serde(flatten)]
    action: Action,
}

#[derive(Deserialize)]
#[serde(tag = "do", rename_all = "lowercase")]
enum Action {
    Status,
    Open { path: String },
    Click { target: String },
    Type { target: String, text: String },
    Key { name: String },
    Read { target: Option<String> },
    Measure { target: String },
    Move { from: String, to: String },
    Size { width: f64, height: f64 },
    Picture,
    Log,
    Off,
}

/// Equal without an early exit, so the time says nothing about the key.
fn same(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0, |d, (x, y)| d | (x ^ y)) == 0
}

/// The parsed action, or why the line is refused.
fn accept(line: &str, key: &str) -> Result<Action, String> {
    let call: Call = serde_json::from_str(line).map_err(|_| "Unknown request".to_owned())?;
    if !same(&call.key, key) {
        return Err("Wrong key".to_owned());
    }
    Ok(call.action)
}

fn write_private(path: &Path, text: &str) -> io::Result<()> {
    let mut options = OpenOptions::new();
    options.write(true).create(true).truncate(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path)?.write_all(text.as_bytes())
}

pub fn turn_on(app: &AppHandle, data_dir: &Path) -> Result<(), String> {
    if on() {
        return Ok(());
    }
    // Loopback only: no other computer can reach this socket.
    let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))
        .map_err(|_| "Cannot open a loopback port".to_owned())?;
    let port = listener
        .local_addr()
        .map_err(|_| "Cannot read the loopback port".to_owned())?
        .port();
    let key = new_token().map_err(|_| "Cannot make a key".to_owned())?;
    let file = data_dir.join("control.json");
    let text = json!({ "mark": MARK, "port": port, "key": key }).to_string();
    write_private(&file, &text).map_err(|_| "Cannot write control.json".to_owned())?;
    *FILE.lock().map_err(|_| "Control state unavailable")? = Some(file);
    let session = SESSION.fetch_add(1, Ordering::AcqRel) + 1;
    ON.store(true, Ordering::Release);
    title(app);
    let (app, data_dir) = (app.clone(), data_dir.to_owned());
    thread::spawn(move || {
        for stream in listener.incoming() {
            if !on() || SESSION.load(Ordering::Acquire) != session {
                break;
            }
            if let Ok(stream) = stream {
                let _ = serve(&app, &data_dir, &key, stream);
            }
        }
    });
    Ok(())
}

pub fn turn_off(app: &AppHandle) {
    if !ON.swap(false, Ordering::AcqRel) {
        return;
    }
    // Only a file this process wrote; an empty one tells a client that control is off.
    if let Ok(mut file) = FILE.lock() {
        if let Some(path) = file.take() {
            let text = fs::read_to_string(&path).unwrap_or_default();
            let port = serde_json::from_str::<Value>(&text)
                .ok()
                .and_then(|value| value["port"].as_u64());
            let _ = write_private(&path, "");
            // Wake the listener, so that it sees the switch and closes its port.
            if let Some(port) = port.and_then(|port| u16::try_from(port).ok()) {
                let _ = TcpStream::connect((Ipv4Addr::LOCALHOST, port));
            }
        }
    }
    title(app);
}

pub fn title(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let text = if on() {
            "Spot64 Dev: CONTROL IS ON"
        } else {
            "Spot64 Dev"
        };
        let _ = window.set_title(text);
    }
}

fn serve(app: &AppHandle, data_dir: &Path, key: &str, mut stream: TcpStream) -> io::Result<()> {
    stream.set_read_timeout(Some(Duration::from_secs(5)))?;
    stream.set_write_timeout(Some(Duration::from_secs(5)))?;
    let mut line = String::new();
    BufReader::new(stream.try_clone()?.take(MAX_REQUEST)).read_line(&mut line)?;
    if !on() {
        return Ok(());
    }
    let answer = match accept(line.trim_end(), key).and_then(|action| run(app, data_dir, action)) {
        Ok(value) => json!({ "ok": true, "value": value }),
        Err(error) => json!({ "ok": false, "error": error }),
    };
    writeln!(stream, "{answer}")
}

fn run(app: &AppHandle, data_dir: &Path, action: Action) -> Result<Value, String> {
    let window = app
        .get_webview_window("main")
        .ok_or("The window is closed")?;
    let (name, a, b) = match action {
        Action::Status => return page(&window, "status", "", ""),
        Action::Off => {
            turn_off(app);
            return Ok(Value::Bool(true));
        }
        Action::Picture => return picture(&window, data_dir),
        Action::Log => return log_tail(&data_dir.join("logs").join("server.log")),
        Action::Size { width, height } => {
            window
                .set_size(tauri::LogicalSize::new(width, height))
                .map_err(|_| "Cannot change the window size")?;
            return Ok(Value::Bool(true));
        }
        Action::Move { from, to } => return play(&window, &from, &to),
        Action::Open { path } => {
            if !path.starts_with('/') || path.starts_with("//") {
                return Err("The path must be a page of Spot64, such as /play".to_owned());
            }
            ("open", path, String::new())
        }
        Action::Click { target } => ("click", target, String::new()),
        Action::Type { target, text } => ("type", target, text),
        Action::Key { name } => ("key", name, String::new()),
        Action::Read { target } => ("read", target.unwrap_or_default(), String::new()),
        Action::Measure { target } => ("measure", target, String::new()),
    };
    page(&window, name, &a, &b)
}

/// Run one fixed action in the page. The caller's text is data, never code.
fn page(window: &WebviewWindow, name: &str, a: &str, b: &str) -> Result<Value, String> {
    let arguments = json!([name, a, b]);
    let script = format!("({})(...{arguments})", include_str!("control.js").trim());
    let (sent, received) = mpsc::channel();
    window
        .eval_with_callback(script, move |text| {
            let _ = sent.send(text);
        })
        .map_err(|_| "The page cannot run the action".to_owned())?;
    let text = received
        .recv_timeout(ANSWER_LIMIT)
        .map_err(|_| "The page did not answer".to_owned())?;
    // The page answers with JSON text; the window library may quote it once more.
    let mut value: Value = serde_json::from_str(&text).map_err(|_| "Unreadable page answer")?;
    if let Some(inner) = value.as_str() {
        value = serde_json::from_str(inner).map_err(|_| "Unreadable page answer")?;
    }
    match value.get("error").and_then(Value::as_str) {
        Some(error) => Err(error.to_owned()),
        None => Ok(value["value"].clone()),
    }
}

fn log_tail(path: &Path) -> Result<Value, String> {
    let bytes = fs::read(path).map_err(|_| "Cannot read the server log".to_owned())?;
    let tail = &bytes[bytes.len().saturating_sub(LOG_TAIL)..];
    Ok(Value::String(String::from_utf8_lossy(tail).into_owned()))
}

/// Click the two squares with the mouse: a board takes no scripted clicks.
fn play(window: &WebviewWindow, from: &str, to: &str) -> Result<Value, String> {
    for square in [from, to] {
        let place = page(window, "square", square, "")?;
        let (Some(x), Some(y)) = (place["x"].as_f64(), place["y"].as_f64()) else {
            return Err("The page has no board".to_owned());
        };
        mouse_click(window, x, y)?;
        thread::sleep(Duration::from_millis(150));
    }
    Ok(Value::Bool(true))
}

#[cfg(target_os = "linux")]
fn mouse_click(window: &WebviewWindow, x: f64, y: f64) -> Result<(), String> {
    use gtk::{gdk, gdk::prelude::*, glib::translate::ToGlibPtrMut, prelude::*};
    let (sent, received) = mpsc::channel();
    window
        .with_webview(move |view| {
            let widget = view.inner();
            let pointer = widget
                .display()
                .default_seat()
                .and_then(|seat| seat.pointer());
            let clicked = match (widget.window(), pointer) {
                (Some(target), Some(pointer)) => {
                    for kind in [
                        gdk::EventType::MotionNotify,
                        gdk::EventType::ButtonPress,
                        gdk::EventType::ButtonRelease,
                    ] {
                        let mut event = gdk::Event::new(kind);
                        let raw: *mut gdk::ffi::GdkEvent = event.to_glib_none_mut().0;
                        // SAFETY: GDK allocated the event for this type, so the fields of
                        // its variant are valid; the event owns the window reference.
                        unsafe {
                            let window: *mut gdk::ffi::GdkWindow =
                                gtk::glib::translate::ToGlibPtr::to_glib_full(&target);
                            if kind == gdk::EventType::MotionNotify {
                                let motion = &mut (*raw).motion;
                                (motion.window, motion.x, motion.y) = (window, x, y);
                                motion.time = gtk::current_event_time();
                            } else {
                                let button = &mut (*raw).button;
                                (button.window, button.x, button.y) = (window, x, y);
                                button.button = 1;
                                if kind == gdk::EventType::ButtonRelease {
                                    button.state = gdk::ffi::GDK_BUTTON1_MASK;
                                }
                                button.time = gtk::current_event_time();
                            }
                        }
                        event.set_device(Some(&pointer));
                        gtk::main_do_event(&mut event);
                    }
                    true
                }
                _ => false,
            };
            let _ = sent.send(clicked);
        })
        .map_err(|_| "Cannot reach the window".to_owned())?;
    match received.recv_timeout(ANSWER_LIMIT) {
        Ok(true) => Ok(()),
        _ => Err("Cannot click in the window".to_owned()),
    }
}

/// One call of the browser's own protocol, which sends real input events.
#[cfg(windows)]
fn devtools(window: &WebviewWindow, method: &'static str, fields: Value) -> Result<Value, String> {
    use webview2_com::CallDevToolsProtocolMethodCompletedHandler;
    use windows_core::HSTRING;
    let (sent, received) = mpsc::channel();
    window
        .with_webview(move |view| {
            let failed = sent.clone();
            let handler = CallDevToolsProtocolMethodCompletedHandler::create(Box::new(
                move |status, text: String| {
                    let _ = sent.send(status.map(|()| text).ok());
                    Ok(())
                },
            ));
            let (method, fields) = (HSTRING::from(method), HSTRING::from(fields.to_string()));
            // SAFETY: the calls run on the thread that owns the view; both strings live
            // until the call returns.
            let called = unsafe {
                view.controller()
                    .CoreWebView2()
                    .and_then(|core| core.CallDevToolsProtocolMethod(&method, &fields, &handler))
            };
            if called.is_err() {
                let _ = failed.send(None);
            }
        })
        .map_err(|_| "Cannot reach the window".to_owned())?;
    match received.recv_timeout(ANSWER_LIMIT) {
        Ok(Some(text)) => serde_json::from_str(&text).map_err(|_| "Unreadable answer".to_owned()),
        _ => Err("The window refused the action".to_owned()),
    }
}

#[cfg(windows)]
fn mouse_click(window: &WebviewWindow, x: f64, y: f64) -> Result<(), String> {
    for kind in ["mouseMoved", "mousePressed", "mouseReleased"] {
        let button = if kind == "mouseMoved" { "none" } else { "left" };
        let fields = json!({ "type": kind, "x": x, "y": y, "button": button, "clickCount": 1 });
        devtools(window, "Input.dispatchMouseEvent", fields)?;
    }
    Ok(())
}

#[cfg(target_os = "macos")]
fn mouse_click(window: &WebviewWindow, x: f64, y: f64) -> Result<(), String> {
    use objc2_app_kit::{NSEvent, NSEventModifierFlags, NSEventType};
    use objc2_foundation::NSPoint;
    use objc2_web_kit::WKWebView;
    let (sent, received) = mpsc::channel();
    window
        .with_webview(move |view| {
            // SAFETY: Tauri passes its live WKWebView on the main thread.
            let clicked = unsafe { view.inner().cast::<WKWebView>().as_ref() }.and_then(|web| {
                let target = web.window()?;
                let place = web.convertPoint_toView(NSPoint::new(x, y), None);
                for kind in [NSEventType::LeftMouseDown, NSEventType::LeftMouseUp] {
                    let event = NSEvent::mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure(
                        kind,
                        place,
                        NSEventModifierFlags::empty(),
                        0.0,
                        target.windowNumber(),
                        None,
                        0,
                        1,
                        1.0,
                    )?;
                    target.sendEvent(&event);
                }
                Some(())
            });
            let _ = sent.send(clicked.is_some());
        })
        .map_err(|_| "Cannot reach the window".to_owned())?;
    match received.recv_timeout(ANSWER_LIMIT) {
        Ok(true) => Ok(()),
        _ => Err("Cannot click in the window".to_owned()),
    }
}

fn picture_path(data_dir: &Path) -> Result<PathBuf, String> {
    let folder = data_dir.join("control-pictures");
    crate::server::private_directory(&folder).map_err(|_| "Cannot make the picture folder")?;
    let name = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| "Cannot read the clock")?
        .as_millis();
    Ok(folder.join(format!("{name}.png")))
}

/// A picture of the page, as a PNG file in the data folder.
#[cfg(target_os = "linux")]
fn picture(window: &WebviewWindow, data_dir: &Path) -> Result<Value, String> {
    use webkit2gtk::{SnapshotOptions, SnapshotRegion, WebViewExt};
    let path = picture_path(data_dir)?;
    let target = path.clone();
    let (sent, received) = mpsc::channel();
    window
        .with_webview(move |view| {
            view.inner().snapshot(
                SnapshotRegion::Visible,
                SnapshotOptions::NONE,
                webkit2gtk::gio::Cancellable::NONE,
                move |surface| {
                    let result = surface.map_err(|_| ()).and_then(|surface| {
                        let mut file = fs::File::create(&target).map_err(|_| ())?;
                        surface.write_to_png(&mut file).map_err(|_| ())
                    });
                    let _ = sent.send(result.is_ok());
                },
            );
        })
        .map_err(|_| "Cannot reach the window".to_owned())?;
    match received.recv_timeout(ANSWER_LIMIT) {
        Ok(true) => Ok(json!({ "file": path })),
        _ => Err("Cannot take a picture of the window".to_owned()),
    }
}

#[cfg(windows)]
fn picture(window: &WebviewWindow, data_dir: &Path) -> Result<Value, String> {
    use base64::{engine::general_purpose::STANDARD, Engine};
    let path = picture_path(data_dir)?;
    let answer = devtools(window, "Page.captureScreenshot", json!({ "format": "png" }))?;
    let png = answer["data"]
        .as_str()
        .and_then(|text| STANDARD.decode(text).ok())
        .ok_or("Cannot take a picture of the window")?;
    fs::write(&path, png).map_err(|_| "Cannot write the picture")?;
    Ok(json!({ "file": path }))
}

#[cfg(target_os = "macos")]
fn picture(window: &WebviewWindow, data_dir: &Path) -> Result<Value, String> {
    use block2::RcBlock;
    use objc2_app_kit::{NSBitmapImageFileType, NSBitmapImageRep, NSImage};
    use objc2_foundation::{NSDictionary, NSError};
    use objc2_web_kit::WKWebView;
    let path = picture_path(data_dir)?;
    let target = path.clone();
    let (sent, received) = mpsc::channel();
    window
        .with_webview(move |view| {
            let done = RcBlock::new(move |image: *mut NSImage, _: *mut NSError| {
                // SAFETY: WebKit passes null or an image that lives through this call.
                let png = unsafe { image.as_ref() }.and_then(|image| {
                    let tiff = image.TIFFRepresentation()?;
                    let rep = NSBitmapImageRep::imageRepWithData(&tiff)?;
                    // SAFETY: an empty dictionary holds no value of a wrong type.
                    unsafe {
                        rep.representationUsingType_properties(
                            NSBitmapImageFileType::PNG,
                            &NSDictionary::new(),
                        )
                    }
                });
                let saved = png.is_some_and(|png| fs::write(&target, png.to_vec()).is_ok());
                let _ = sent.send(saved);
            });
            // SAFETY: Tauri passes its live WKWebView on the main thread.
            unsafe {
                if let Some(web) = view.inner().cast::<WKWebView>().as_ref() {
                    web.takeSnapshotWithConfiguration_completionHandler(None, &done);
                }
            }
        })
        .map_err(|_| "Cannot reach the window".to_owned())?;
    match received.recv_timeout(ANSWER_LIMIT) {
        Ok(true) => Ok(json!({ "file": path })),
        _ => Err("Cannot take a picture of the window".to_owned()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KEY: &str = "0123456789abcdef";

    #[test]
    fn a_request_needs_the_exact_key() {
        for key in [
            "",
            "0123456789abcdeX",
            "0123456789abcde",
            "0123456789abcdef0",
        ] {
            let line = json!({ "key": key, "do": "status" }).to_string();
            assert_eq!(accept(&line, KEY).err().as_deref(), Some("Wrong key"));
        }
        assert!(accept(r#"{"do":"status"}"#, KEY).is_err());
        let line = json!({ "key": KEY, "do": "status" }).to_string();
        assert!(matches!(accept(&line, KEY), Ok(Action::Status)));
    }

    #[test]
    fn only_the_listed_actions_exist() {
        for action in ["eval", "script", "update", "fetch", ""] {
            let line = json!({ "key": KEY, "do": action, "code": "1" }).to_string();
            assert!(accept(&line, KEY).is_err(), "{action}");
        }
    }

    #[test]
    fn control_listens_on_loopback_only() {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        assert!(listener.local_addr().unwrap().ip().is_loopback());
    }

    #[test]
    fn updates_are_refused_only_while_control_is_on() {
        assert!(crate::allow_update().is_ok());
        ON.store(true, Ordering::Release);
        let refused = crate::allow_update();
        ON.store(false, Ordering::Release);
        assert!(refused.is_err());
    }

    #[cfg(unix)]
    #[test]
    fn the_key_file_is_private() {
        use std::os::unix::fs::PermissionsExt;
        let path = std::env::temp_dir().join(format!("spot64-control-{}", std::process::id()));
        write_private(&path, "x").unwrap();
        let mode = fs::metadata(&path).unwrap().permissions().mode();
        fs::remove_file(&path).unwrap();
        assert_eq!(mode & 0o777, 0o600);
    }
}

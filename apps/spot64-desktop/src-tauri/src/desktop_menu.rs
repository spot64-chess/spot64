use std::sync::atomic::{AtomicU8, Ordering};
use tauri::{
    menu::{AboutMetadata, Menu, MenuItem, PredefinedMenuItem, Submenu},
    AppHandle, Emitter, Manager, Result,
};
use tauri_plugin_dialog::DialogExt;

const USER_GUIDE: &str = "https://github.com/spot64-chess/spot64/blob/main/docs/user-guide.md";
const NAVIGATION_EVENT: &str = "spot64-menu-route";
const ZOOM: [f64; 9] = [0.5, 0.67, 0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 2.0];
const ACTUAL_SIZE: u8 = 4;

pub(crate) fn install(app: &AppHandle) -> Result<()> {
    let item = |id, text, shortcut: Option<&str>| MenuItem::with_id(app, id, text, true, shortcut);
    let settings = item("settings", "Settings…", Some("CmdOrCtrl+,"))?;
    let check = item("check-for-updates", "Check for updates…", None)?;
    let feedback = item("feedback", "Send feedback", None)?;
    let guide = item("guide", "User guide", None)?;
    let about = PredefinedMenuItem::about(
        app,
        Some("About Spot64"),
        Some(AboutMetadata {
            name: Some(app.package_info().name.clone()),
            version: Some(app.package_info().version.to_string()),
            ..Default::default()
        }),
    )?;
    let separator = || PredefinedMenuItem::separator(app);
    #[cfg(target_os = "macos")]
    let menu = {
        let application = Submenu::with_items(
            app,
            "Spot64",
            true,
            &[
                &about,
                &separator()?,
                &settings,
                &check,
                &separator()?,
                &PredefinedMenuItem::services(app, Some("Services"))?,
                &separator()?,
                &PredefinedMenuItem::hide(app, Some("Hide Spot64"))?,
                &PredefinedMenuItem::hide_others(app, Some("Hide others"))?,
                &PredefinedMenuItem::show_all(app, Some("Show all"))?,
                &separator()?,
                &PredefinedMenuItem::quit(app, Some("Quit Spot64"))?,
            ],
        )?;
        let file = Submenu::with_items(
            app,
            "File",
            true,
            &[&PredefinedMenuItem::close_window(
                app,
                Some("Close window"),
            )?],
        )?;
        Menu::with_items(app, &[&application, &file])?
    };
    #[cfg(not(target_os = "macos"))]
    let menu = Menu::with_items(
        app,
        &[&Submenu::with_items(
            app,
            "File",
            true,
            &[
                &settings,
                &check,
                &separator()?,
                &item("quit", "Quit", Some("Ctrl+Q"))?,
            ],
        )?],
    )?;
    #[cfg(target_os = "macos")]
    let (undo, redo) = (
        PredefinedMenuItem::undo(app, Some("Undo"))?,
        PredefinedMenuItem::redo(app, Some("Redo"))?,
    );
    #[cfg(not(target_os = "macos"))]
    let (undo, redo) = (
        item("undo", "Undo", Some("Ctrl+Z"))?,
        item("redo", "Redo", Some("Ctrl+Y"))?,
    );
    #[cfg(not(target_os = "linux"))]
    let (cut, copy, paste, select_all) = (
        PredefinedMenuItem::cut(app, Some("Cut"))?,
        PredefinedMenuItem::copy(app, Some("Copy"))?,
        PredefinedMenuItem::paste(app, Some("Paste"))?,
        PredefinedMenuItem::select_all(app, Some("Select all"))?,
    );
    // The predefined items do nothing on Linux, and their shortcuts would keep
    // Ctrl+C and Ctrl+V from the page.
    #[cfg(target_os = "linux")]
    let (cut, copy, paste, select_all) = (
        item("cut", "Cut", Some("Ctrl+X"))?,
        item("copy", "Copy", Some("Ctrl+C"))?,
        item("paste", "Paste", Some("Ctrl+V"))?,
        item("select-all", "Select all", Some("Ctrl+A"))?,
    );
    menu.append(&Submenu::with_items(
        app,
        "Edit",
        true,
        &[
            &undo,
            &redo,
            &separator()?,
            &cut,
            &copy,
            &paste,
            &select_all,
        ],
    )?)?;
    #[cfg(target_os = "macos")]
    let fullscreen = PredefinedMenuItem::fullscreen(app, Some("Enter full screen"))?;
    #[cfg(not(target_os = "macos"))]
    let fullscreen = item("fullscreen", "Full screen", Some("F11"))?;
    menu.append(&Submenu::with_items(
        app,
        "View",
        true,
        &[
            &fullscreen,
            &separator()?,
            &item("zoom-in", "Zoom in", Some("CmdOrCtrl+="))?,
            &item("zoom-out", "Zoom out", Some("CmdOrCtrl+-"))?,
            &item("actual-size", "Actual size", Some("CmdOrCtrl+0"))?,
        ],
    )?)?;
    #[cfg(target_os = "macos")]
    let window = Submenu::with_items(
        app,
        "Window",
        true,
        &[
            &PredefinedMenuItem::minimize(app, Some("Minimise"))?,
            &PredefinedMenuItem::maximize(app, Some("Zoom"))?,
        ],
    )?;
    #[cfg(target_os = "macos")]
    {
        window.set_as_windows_menu_for_nsapp()?;
        menu.append(&window)?;
    }
    let help = Submenu::with_items(app, "Help", true, &[&guide, &feedback])?;
    #[cfg(not(target_os = "macos"))]
    help.append(&about)?;
    #[cfg(target_os = "macos")]
    help.set_as_help_menu_for_nsapp()?;
    menu.append(&help)?;
    #[cfg(debug_assertions)]
    menu.append(&Submenu::with_items(
        app,
        "Developer",
        true,
        &[&item("control", "Turn control on or off", None)?],
    )?)?;
    app.manage(AtomicU8::new(ACTUAL_SIZE));
    app.set_menu(menu)?;
    Ok(())
}

pub(crate) fn handle(app: &AppHandle, id: &str) -> Result<()> {
    match id {
        #[cfg(debug_assertions)]
        "control" => crate::toggle_control(app),
        #[cfg(not(target_os = "macos"))]
        "quit" => app.exit(0),
        "settings" => app.emit(NAVIGATION_EVENT, "/settings")?,
        "feedback" => app.emit(NAVIGATION_EVENT, "/settings#settings-send-feedback")?,
        "check-for-updates" => {
            app.emit(NAVIGATION_EVENT, "/settings#app-updates")?;
            let app = app.clone();
            tauri::async_runtime::spawn(async move {
                if let Err(error) = crate::updater::check_updates(app).await {
                    eprintln!("Cannot check for updates from the menu: {error}");
                }
            });
        }
        "guide" => {
            let app = app.clone();
            tauri::async_runtime::spawn_blocking(move || {
                if let Err(error) = crate::release_links::system_browser(USER_GUIDE) {
                    eprintln!("Cannot open the user guide: {error}");
                    app.dialog()
                        .message("Could not open the user guide. Try again.")
                        .show(|_| {});
                }
            });
        }
        _ => {
            if let Some(window) = app.get_webview_window("main") {
                match id {
                    "zoom-in" | "zoom-out" | "actual-size" => {
                        let scale = app.state::<AtomicU8>();
                        let step = scale.load(Ordering::Relaxed);
                        let next = match id {
                            "zoom-in" => (step + 1).min(ZOOM.len() as u8 - 1),
                            "zoom-out" => step.saturating_sub(1),
                            _ => ACTUAL_SIZE,
                        };
                        window.set_zoom(ZOOM[usize::from(next)])?;
                        scale.store(next, Ordering::Relaxed);
                    }
                    #[cfg(not(target_os = "macos"))]
                    "fullscreen" => window.set_fullscreen(!window.is_fullscreen()?)?,
                    #[cfg(target_os = "windows")]
                    "undo" => window.eval("document.execCommand('undo')")?,
                    #[cfg(target_os = "windows")]
                    "redo" => window.eval("document.execCommand('redo')")?,
                    #[cfg(target_os = "linux")]
                    "undo" => edit(&window, "Undo")?,
                    #[cfg(target_os = "linux")]
                    "redo" => edit(&window, "Redo")?,
                    #[cfg(target_os = "linux")]
                    "cut" => edit(&window, "Cut")?,
                    #[cfg(target_os = "linux")]
                    "copy" => edit(&window, "Copy")?,
                    #[cfg(target_os = "linux")]
                    "paste" => edit(&window, "Paste")?,
                    #[cfg(target_os = "linux")]
                    "select-all" => edit(&window, "SelectAll")?,
                    _ => {}
                }
            }
        }
    }
    Ok(())
}

/// Run one of WebKit's editing commands where the cursor is.
#[cfg(target_os = "linux")]
fn edit(window: &tauri::WebviewWindow, command: &'static str) -> Result<()> {
    window.with_webview(move |webview| {
        use webkit2gtk::WebViewExt;
        webview.inner().execute_editing_command(command);
    })
}

/// WebView2 keeps the keys typed in the page from the window, so the menu's own
/// shortcuts never see them. Take them from WebView2 instead.
#[cfg(target_os = "windows")]
pub(crate) fn follow_page_shortcuts(window: &tauri::WebviewWindow) -> Result<()> {
    use webview2_com::{
        AcceleratorKeyPressedEventHandler,
        Microsoft::Web::WebView2::Win32::{
            COREWEBVIEW2_KEY_EVENT_KIND, COREWEBVIEW2_KEY_EVENT_KIND_KEY_DOWN,
            COREWEBVIEW2_PHYSICAL_KEY_STATUS,
        },
    };

    let app = window.app_handle().clone();
    window.with_webview(move |webview| {
        let handler = AcceleratorKeyPressedEventHandler::create(Box::new(move |_, args| {
            let Some(args) = args else { return Ok(()) };
            let mut kind = COREWEBVIEW2_KEY_EVENT_KIND::default();
            let mut key = 0;
            let mut status = COREWEBVIEW2_PHYSICAL_KEY_STATUS::default();
            // SAFETY: WebView2 calls this on the window's thread, with arguments that
            // live until it returns.
            unsafe {
                args.KeyEventKind(&mut kind)?;
                args.VirtualKey(&mut key)?;
                args.PhysicalKeyStatus(&mut status)?;
            }
            if kind != COREWEBVIEW2_KEY_EVENT_KIND_KEY_DOWN || status.WasKeyDown.as_bool() {
                return Ok(());
            }
            let Some(id) = shortcut(key, held(0x11), held(0x12)) else {
                return Ok(());
            };
            // SAFETY: as above.
            unsafe { args.SetHandled(true)? };
            if let Err(error) = handle(&app, id) {
                eprintln!("Cannot complete the shortcut: {error}");
            }
            Ok(())
        }));
        let mut token = 0;
        // SAFETY: with_webview runs on the thread that owns the controller, which
        // keeps the handler.
        if let Err(error) = unsafe {
            webview
                .controller()
                .add_AcceleratorKeyPressed(&handler, &mut token)
        } {
            eprintln!("Cannot follow the page's shortcuts: {error}");
        }
    })
}

#[cfg(target_os = "windows")]
fn held(key: i32) -> bool {
    #[link(name = "user32")]
    extern "system" {
        fn GetKeyState(key: i32) -> i16;
    }
    // SAFETY: the call takes any key code and only reads the thread's key state.
    unsafe { GetKeyState(key) < 0 }
}

/// The menu command for a virtual key. AltGr counts as Ctrl and Alt, and types text.
#[cfg(target_os = "windows")]
fn shortcut(key: u32, ctrl: bool, alt: bool) -> Option<&'static str> {
    match (ctrl, alt, key) {
        (true, false, 0x51) => Some("quit"),
        (true, false, 0xBC) => Some("settings"),
        (true, false, 0xBB | 0x6B) => Some("zoom-in"),
        (true, false, 0xBD | 0x6D) => Some("zoom-out"),
        (true, false, 0x30 | 0x60) => Some("actual-size"),
        (false, false, 0x7A) => Some("fullscreen"),
        _ => None,
    }
}

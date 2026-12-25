use serde::{Deserialize, Serialize};
use std::{
    fs::{self, OpenOptions},
    future::{poll_fn, Future},
    io::Write,
    path::{Path, PathBuf},
    pin::pin,
    sync::{Arc, Mutex},
    task::Poll,
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use tauri::{
    async_runtime::{channel, Sender},
    AppHandle, Emitter, Manager, Runtime,
};
use tauri_plugin_updater::{Update, UpdaterExt};

const DOWNLOAD_URL: &str = "https://github.com/spot64-chess/spot64/releases/latest";
const PREVIEW_FEED: &str =
    "https://github.com/spot64-chess/spot64/releases/download/preview/latest.json";
const CHECK_INTERVAL: Duration = Duration::from_secs(24 * 60 * 60);
const STATUS_EVENT: &str = "spot64-update-status";

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub enum Phase {
    Idle,
    Checking,
    UpToDate,
    Available,
    Downloading,
    Ready,
    Installing,
    Failed,
    Unavailable,
}

impl Phase {
    fn permits(self, next: Self) -> bool {
        use Phase::*;
        matches!(
            (self, next),
            (Idle | UpToDate | Available | Failed, Checking)
                | (Checking, UpToDate | Available | Failed)
                | (Available | Failed, Downloading)
                | (Downloading, Available | Ready | Failed)
                | (Ready, Checking | Installing)
                | (Installing, Failed)
        )
    }
}

#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct UpdateStatus {
    revision: u64,
    state: Phase,
    installed_version: String,
    #[serde(skip)]
    preview_build: bool,
    available_version: Option<String>,
    percent: Option<u8>,
    last_checked: Option<u64>,
    check_automatically: bool,
    preview: bool,
    reason: Option<String>,
    download_url: &'static str,
    release_notes_url: String,
}

impl UpdateStatus {
    fn new(version: String, preferences: Preferences, unavailable: Option<String>) -> Self {
        Self {
            revision: 0,
            state: if unavailable.is_some() {
                Phase::Unavailable
            } else {
                Phase::Idle
            },
            installed_version: version,
            preview_build: matches!(option_env!("SPOT64_BUILD_CHANNEL"), Some("preview")),
            available_version: None,
            percent: None,
            last_checked: None,
            check_automatically: preferences.check_automatically,
            preview: preferences.preview,
            reason: unavailable,
            download_url: DOWNLOAD_URL,
            release_notes_url: DOWNLOAD_URL.to_owned(),
        }
    }

    fn transition(&mut self, phase: Phase) -> Result<(), String> {
        if !self.state.permits(phase) {
            return Err("An update operation is already in progress or is not ready".to_owned());
        }
        self.state = phase;
        if phase != Phase::Failed {
            self.reason = None;
        }
        Ok(())
    }

    fn waiting_for_stable(&self) -> bool {
        self.state == Phase::UpToDate && !self.preview && self.preview_build
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
struct Preferences {
    check_automatically: bool,
    preview: bool,
}

impl Default for Preferences {
    fn default() -> Self {
        Self {
            check_automatically: true,
            preview: false,
        }
    }
}

#[derive(Deserialize)]
#[serde(untagged)]
enum SavedPreferences {
    Current(Preferences),
    Legacy { automatic: bool },
}

fn load_preferences(path: &Path) -> Result<Preferences, String> {
    match fs::read(path) {
        Ok(bytes) => match serde_json::from_slice::<SavedPreferences>(&bytes)
            .map_err(|_| "Cannot read the saved update preference".to_owned())?
        {
            SavedPreferences::Current(preferences) => Ok(preferences),
            SavedPreferences::Legacy { automatic } => {
                let preferences = Preferences {
                    check_automatically: automatic,
                    preview: false,
                };
                save_preferences(path, preferences)?;
                Ok(preferences)
            }
        },
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(Preferences::default()),
        Err(_) => Err("Cannot read the saved update preference".to_owned()),
    }
}

fn save_preferences(path: &Path, preferences: Preferences) -> Result<(), String> {
    let pending = path.with_extension("pending");
    let bytes = serde_json::to_vec(&preferences)
        .map_err(|_| "Cannot encode the update preference".to_owned())?;
    let result = (|| -> std::io::Result<()> {
        let mut file = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .open(&pending)?;
        file.write_all(&bytes)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&pending, path)
    })();
    if result.is_err() {
        let _ = fs::remove_file(pending);
    }
    result.map_err(|_| "Cannot save the update preference".to_owned())
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum CheckSource {
    Manual,
    Scheduled,
    ChannelChange,
}

fn feed_override(preview: bool) -> Option<&'static str> {
    // Stable uses the existing, build-validated endpoint. Smoke builds must
    // retain their isolated, build-validated loopback endpoint.
    (preview && !cfg!(feature = "updater-test")).then_some(PREVIEW_FEED)
}

pub struct Controller<R: Runtime = tauri::Wry> {
    app: AppHandle<R>,
    status: UpdateStatus,
    preferences: PathBuf,
    update: Option<Update>,
    // Only bytes returned by the plugin's signature-verifying download reach Ready.
    bytes: Option<Vec<u8>>,
    cancel_download: Option<Sender<()>>,
}

pub type SharedUpdater = Arc<Mutex<Controller>>;

impl Controller {
    pub fn new(app: &AppHandle, data_dir: &Path) -> Self {
        let preferences = data_dir.join("updater.json");
        let saved = load_preferences(&preferences);
        let mut status = UpdateStatus::new(
            app.package_info().version.to_string(),
            saved.as_ref().copied().unwrap_or(Preferences {
                check_automatically: false,
                preview: false,
            }),
            unavailable_reason(app),
        );
        if let Err(reason) = saved {
            if status.state != Phase::Unavailable {
                status.state = Phase::Failed;
                status.reason = Some(reason);
            }
        }
        Self {
            status,
            app: app.clone(),
            preferences,
            update: None,
            bytes: None,
            cancel_download: None,
        }
    }
}

impl<R: Runtime> Controller<R> {
    fn publish(&mut self) {
        self.status.revision = self
            .status
            .revision
            .checked_add(1)
            .expect("Updater revision overflow");
        if let Err(error) = self.app.emit(STATUS_EVENT, &self.status) {
            eprintln!("Cannot emit updater status: {error}");
        }
        #[cfg(feature = "updater-test")]
        smoke::snapshot(&self.status);
    }

    fn begin_check(&mut self, source: CheckSource) -> bool {
        if (source == CheckSource::Scheduled && !self.status.check_automatically)
            || (self.status.state == Phase::Ready && source != CheckSource::ChannelChange)
        {
            return false;
        }
        if self.status.transition(Phase::Checking).is_err() {
            return false;
        }
        self.update = None;
        self.bytes = None;
        self.status.available_version = None;
        self.status.percent = None;
        self.status.release_notes_url = DOWNLOAD_URL.to_owned();
        self.publish();
        true
    }

    fn checked(&mut self, update: Option<Update>) {
        self.status.last_checked = Some(now_ms());
        if let Some(update) = update {
            self.status.available_version = Some(update.version.clone());
            // Construct our own trusted GitHub link, never a manifest-controlled URL.
            self.status.release_notes_url = format!(
                "https://github.com/spot64-chess/spot64/releases/tag/v{}",
                update.version
            );
            self.update = Some(update);
            self.status
                .transition(Phase::Available)
                .expect("check owns state");
        } else {
            self.status.release_notes_url = DOWNLOAD_URL.to_owned();
            self.status
                .transition(Phase::UpToDate)
                .expect("check owns state");
            if self.status.waiting_for_stable() {
                self.status.reason = Some(format!(
                    "You'll stay on {} until a Stable release passes it.",
                    self.status.installed_version
                ));
            }
        }
        self.publish();
    }

    fn failed(&mut self, reason: &str) {
        self.status
            .transition(Phase::Failed)
            .expect("operation owns state");
        self.status.reason = Some(reason.to_owned());
        self.status.percent = None;
        self.bytes = None;
        self.publish();
    }

    fn progress(&mut self, received: u64, total: Option<u64>) {
        let percent = total
            .filter(|total| *total > 0)
            .map(|total| ((u128::from(received) * 100 / u128::from(total)).min(99)) as u8);
        if self.status.percent != percent {
            self.status.percent = percent;
            self.publish();
        }
    }

    fn cancelled(&mut self) {
        self.status.percent = None;
        self.status
            .transition(Phase::Available)
            .expect("download owns state");
        self.publish();
    }

    fn ready(&mut self, bytes: Vec<u8>) {
        self.bytes = Some(bytes);
        self.status.percent = Some(100);
        self.status
            .transition(Phase::Ready)
            .expect("download owns state");
        self.publish();
    }
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}

fn controller(app: &AppHandle) -> SharedUpdater {
    app.state::<SharedUpdater>().inner().clone()
}

#[tauri::command]
pub fn update_status(app: AppHandle) -> Result<UpdateStatus, String> {
    controller(&app)
        .lock()
        .map(|state| state.status.clone())
        .map_err(|_| "Update state unavailable".to_owned())
}

#[tauri::command]
pub async fn check_updates(app: AppHandle) -> Result<UpdateStatus, String> {
    check(app, CheckSource::Manual).await
}

async fn check(app: AppHandle, source: CheckSource) -> Result<UpdateStatus, String> {
    let preview = {
        let shared = controller(&app);
        let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
        if !state.begin_check(source) {
            return Ok(state.status.clone());
        }
        state.status.preview
    };
    perform_check(app, preview).await
}

async fn perform_check(app: AppHandle, preview: bool) -> Result<UpdateStatus, String> {
    let shared = controller(&app);
    let builder = app.updater_builder().timeout(Duration::from_secs(120));
    let builder = match feed_override(preview) {
        Some(endpoint) => builder.endpoints(vec![endpoint.parse().expect("valid Preview URL")]),
        None => Ok(builder),
    };
    #[cfg(windows)]
    let builder = {
        let server = app.state::<crate::SharedServer>().inner().clone();
        // The plugin's default callback irreversibly tears down/hides the UI
        // BEFORE ShellExecute, even when the installer cannot launch. Keep our
        // child-exit cleanup, but let successful process exit release UI resources
        // so a failed installer launch can recover the still-live application.
        builder.map(|builder| builder.on_before_exit(move || server.stop_if_idle()))
    };
    let result = match builder.and_then(|builder| builder.build()) {
        Ok(updater) => updater.check().await,
        Err(error) => Err(error),
    };
    let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
    match result {
        Ok(update) => state.checked(update),
        Err(_) => {
            state.status.last_checked = Some(now_ms());
            state.failed("Could not check for updates. Check your connection.");
        }
    }
    Ok(state.status.clone())
}

fn permitted_download(update: &Update) -> bool {
    let url = &update.download_url;
    if !url.username().is_empty() || url.password().is_some() {
        return false;
    }
    #[cfg(feature = "updater-test")]
    {
        url.scheme() == "http"
            && matches!(url.host_str(), Some("127.0.0.1" | "[::1]" | "localhost"))
    }
    #[cfg(not(feature = "updater-test"))]
    {
        url.scheme() == "https"
    }
}

fn download_failure(error: &tauri_plugin_updater::Error) -> &'static str {
    use tauri_plugin_updater::Error;
    match error {
        Error::SignedVersionMismatch { .. } | Error::MissingSignedVersion => {
            "The update signature does not match this version."
        }
        Error::Minisign(_) | Error::Base64(_) | Error::SignatureUtf8(_) => {
            "Could not verify the update signature."
        }
        _ => "Could not download the update. Check your connection.",
    }
}

#[tauri::command]
pub async fn retry_update(app: AppHandle) -> Result<UpdateStatus, String> {
    let download = {
        let shared = controller(&app);
        let state = shared.lock().map_err(|_| "Update state unavailable")?;
        if state.status.state != Phase::Failed {
            return Ok(state.status.clone());
        }
        state.update.is_some()
    };
    if download {
        download_update(app).await
    } else {
        check_updates(app).await
    }
}

#[tauri::command]
pub fn cancel_update_download(app: AppHandle) -> Result<UpdateStatus, String> {
    let shared = controller(&app);
    let state = shared.lock().map_err(|_| "Update state unavailable")?;
    if let Some(cancel) = &state.cancel_download {
        let _ = cancel.try_send(());
    }
    Ok(state.status.clone())
}

#[tauri::command]
pub async fn download_update(app: AppHandle) -> Result<UpdateStatus, String> {
    crate::allow_update()?;
    let shared = controller(&app);
    let (update, mut cancelled) = {
        let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
        if state.update.is_none() || !matches!(state.status.state, Phase::Available | Phase::Failed)
        {
            return Ok(state.status.clone());
        }
        let (cancel, cancelled) = channel(1);
        state.cancel_download = Some(cancel);
        state.status.transition(Phase::Downloading)?;
        state.status.percent = Some(0);
        state.publish();
        (state.update.take().expect("update checked"), cancelled)
    };
    if !permitted_download(&update) {
        let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
        state.update = Some(update);
        state.cancel_download = None;
        state.failed("Could not open the update download.");
        return Ok(state.status.clone());
    }
    let progress = shared.clone();
    let mut received = 0_u64;
    let result = {
        // The plugin holds partial bytes only in this future. Dropping it
        // stops the transfer without writing or installing anything.
        let mut download = pin!(update.download(
            move |count, total| {
                received = received.saturating_add(count as u64);
                if let Ok(mut state) = progress.lock() {
                    state.progress(received, total);
                }
            },
            || {},
        ));
        let mut cancel = pin!(cancelled.recv());
        poll_fn(|cx| {
            if cancel.as_mut().poll(cx).is_ready() {
                Poll::Ready(None)
            } else {
                download.as_mut().poll(cx).map(Some)
            }
        })
        .await
    };
    let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
    state.cancel_download = None;
    state.update = Some(update);
    match result {
        // A cancellation racing the last chunk still wins until Ready is published.
        _ if cancelled.try_recv().is_ok() => state.cancelled(),
        None => state.cancelled(),
        Some(Ok(bytes)) => state.ready(bytes),
        Some(Err(error)) => state.failed(download_failure(&error)),
    }
    Ok(state.status.clone())
}

#[tauri::command]
pub async fn set_check_automatically(
    app: AppHandle,
    enabled: bool,
) -> Result<UpdateStatus, String> {
    crate::allow_update()?;
    let shared = controller(&app);
    let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
    if state.status.state != Phase::Unavailable {
        save_preferences(
            &state.preferences,
            Preferences {
                check_automatically: enabled,
                preview: state.status.preview,
            },
        )?;
        state.status.check_automatically = enabled;
        state.publish();
    }
    Ok(state.status.clone())
}

#[tauri::command]
pub async fn set_preview_updates(app: AppHandle, enabled: bool) -> Result<UpdateStatus, String> {
    crate::allow_update()?;
    let shared = controller(&app);
    {
        let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
        if state.status.state == Phase::Unavailable || state.status.preview == enabled {
            return Ok(state.status.clone());
        }
        if !state.status.state.permits(Phase::Checking) {
            return Err("Wait for the current update operation to finish.".to_owned());
        }
        save_preferences(
            &state.preferences,
            Preferences {
                check_automatically: state.status.check_automatically,
                preview: enabled,
            },
        )?;
        state.status.preview = enabled;
        // Discard any offer or downloaded update from the previous channel.
        assert!(state.begin_check(CheckSource::ChannelChange));
    }
    perform_check(app, enabled).await
}

#[tauri::command]
pub async fn restart_to_update(app: AppHandle) -> Result<UpdateStatus, String> {
    crate::allow_update()?;
    let shared = controller(&app);
    let (update, bytes) = {
        let mut state = shared.lock().map_err(|_| "Update state unavailable")?;
        if state.status.state != Phase::Ready {
            return Ok(state.status.clone());
        }
        state.status.transition(Phase::Installing)?;
        state.publish();
        (
            state.update.take().expect("ready update"),
            state.bytes.take().expect("verified ready bytes"),
        )
    };
    let server = app.state::<crate::SharedServer>().inner().clone();
    let install_server = server.clone();
    let result = tauri::async_runtime::spawn_blocking(move || {
        install_server
            .server
            .lock()
            .map_err(|_| "Server state unavailable".to_owned())?
            .stop_for_update()?;
        update
            .install(&bytes)
            .map_err(|_| "The update could not be installed".to_owned())
    })
    .await
    .unwrap_or_else(|_| Err("Update installation task failed".to_owned()));
    if result.is_err() {
        let recovery = tauri::async_runtime::spawn_blocking(move || {
            let mut server = server
                .server
                .lock()
                .map_err(|_| "Server state unavailable".to_owned())?;
            server.recover_after_update()
        })
        .await;
        let recovered = matches!(recovery, Ok(Ok(_)));
        let reason = if recovered {
            "Could not install the update."
        } else {
            "Could not install the update. Close and reopen Spot64."
        };
        shared
            .lock()
            .map_err(|_| "Update state unavailable")?
            .failed(reason);
        if recovered {
            // A recovered child has a fresh port/token. Reload only the local UI so
            // its connection bootstrap cannot keep using the stopped child's token.
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.eval("window.location.reload()");
            }
        }
        return update_status(app);
    }
    // Windows's verified installer exits and relaunches the app itself. Other
    // platforms reach here only after install succeeds, never on download alone.
    // An AppImage relaunches from the exit handler without the old bundle's paths.
    #[cfg(target_os = "linux")]
    if crate::relaunch::schedule(&app.env()) {
        app.exit(0);
        return update_status(app);
    }
    app.request_restart();
    update_status(app)
}

#[derive(Clone, Copy)]
enum Installation {
    LinuxPackage,
    AppImage,
    MacBundle,
    Windows,
}

fn installation_reason(
    installation: Installation,
    executable: &Path,
    writable: bool,
) -> Option<String> {
    if matches!(installation, Installation::LinuxPackage) {
        return Some("In-app updates are unavailable for Linux .deb installations. Download the latest package from GitHub.".to_owned());
    }
    if matches!(installation, Installation::MacBundle)
        && executable
            .components()
            .any(|part| part.as_os_str() == "AppTranslocation")
    {
        return Some("Move Spot64 to Applications and reopen it to enable updates (macOS App Translocation).".to_owned());
    }
    if !writable {
        return Some("The installation location is read-only. Move Spot64 to a writable location or download the latest release from GitHub.".to_owned());
    }
    None
}

fn writable_location(path: &Path) -> bool {
    if !fs::metadata(path).is_ok_and(|metadata| !metadata.permissions().readonly()) {
        return false;
    }
    let Some(parent) = path.parent() else {
        return false;
    };
    if !fs::metadata(parent).is_ok_and(|metadata| !metadata.permissions().readonly()) {
        return false;
    }
    let probe = parent.join(format!(".spot64-update-write-{}", std::process::id()));
    match OpenOptions::new().write(true).create_new(true).open(&probe) {
        Ok(file) => {
            drop(file);
            fs::remove_file(probe).is_ok()
        }
        Err(_) => false,
    }
}

fn unavailable_reason(app: &AppHandle) -> Option<String> {
    let Ok(executable) = tauri::process::current_binary(&app.env()) else {
        return Some(
            "Cannot locate the installed application. Download the latest release from GitHub."
                .to_owned(),
        );
    };
    #[cfg(target_os = "linux")]
    let appimage = app.env().appimage.is_some();
    #[cfg(not(target_os = "linux"))]
    let appimage = false;
    let installation = if cfg!(target_os = "linux") {
        if appimage {
            Installation::AppImage
        } else {
            Installation::LinuxPackage
        }
    } else if cfg!(target_os = "macos") {
        Installation::MacBundle
    } else {
        Installation::Windows
    };
    if let Some(reason) = installation_reason(installation, &executable, true) {
        return Some(reason);
    }
    let location = if matches!(installation, Installation::MacBundle) {
        executable
            .ancestors()
            .find(|path| path.extension().is_some_and(|extension| extension == "app"))
            .unwrap_or(&executable)
    } else {
        &executable
    };
    installation_reason(installation, &executable, writable_location(location))
}

pub fn start(app: AppHandle) {
    #[cfg(feature = "updater-test")]
    if smoke::start(app.clone()) {
        return;
    }
    thread::spawn(move || {
        thread::sleep(Duration::from_secs(10));
        loop {
            let _ = tauri::async_runtime::block_on(check(app.clone(), CheckSource::Scheduled));
            thread::sleep(CHECK_INTERVAL);
        }
    });
}

#[cfg(feature = "updater-test")]
mod smoke;

#[cfg(feature = "updater-test")]
pub(crate) use smoke::{observe_page_load, observe_ui, prepare_smoke_launch};

#[cfg(test)]
#[path = "../updater_config.rs"]
mod updater_config_tests;

#[cfg(test)]
mod tests {
    use super::*;
    use tauri::{
        test::{mock_builder, mock_context, noop_assets, MockRuntime},
        Listener,
    };

    fn state(phase: Phase) -> UpdateStatus {
        let mut state = UpdateStatus::new("0.6.1".to_owned(), Preferences::default(), None);
        state.state = phase;
        state
    }

    fn controller(phase: Phase) -> Controller<MockRuntime> {
        let app = mock_builder().build(mock_context(noop_assets())).unwrap();
        Controller {
            app: app.handle().clone(),
            status: state(phase),
            preferences: PathBuf::new(),
            update: None,
            bytes: None,
            cancel_download: None,
        }
    }

    #[test]
    fn publishes_authoritative_snapshots_in_revision_order() {
        let app = mock_builder().build(mock_context(noop_assets())).unwrap();
        let events = Arc::new(Mutex::new(Vec::new()));
        let received = events.clone();
        let listener = app.listen(STATUS_EVENT, move |event| {
            received
                .lock()
                .unwrap()
                .push(serde_json::from_str::<serde_json::Value>(event.payload()).unwrap());
        });
        let mut state = controller(Phase::Idle);
        state.app = app.handle().clone();
        assert_eq!(state.status.revision, 0);
        assert!(state.begin_check(CheckSource::Manual));
        assert!(!state.begin_check(CheckSource::Manual));
        state.checked(None);
        assert!(state.begin_check(CheckSource::Manual));
        state.failed("Cannot check for updates.");
        app.unlisten(listener);
        let events = events.lock().unwrap();
        assert_eq!(events.len(), 4);
        for (index, event) in events.iter().enumerate() {
            assert_eq!(event["revision"], (index + 1) as u64);
            assert_eq!(event["installedVersion"], "0.6.1");
            assert!(event.get("installed_version").is_none());
        }
        assert_eq!(events[0]["state"], "checking");
        assert_eq!(events[1]["state"], "upToDate");
        assert_eq!(events[2]["state"], "checking");
        assert_eq!(events[3]["state"], "failed");
        assert_eq!(events[3], serde_json::to_value(&state.status).unwrap());
    }

    #[test]
    fn publishes_progress_only_when_percent_changes_and_preserves_verified_terminal_state() {
        let mut state = controller(Phase::Downloading);
        let events = Arc::new(Mutex::new(Vec::new()));
        let received = events.clone();
        let listener = state.app.listen(STATUS_EVENT, move |event| {
            received
                .lock()
                .unwrap()
                .push(serde_json::from_str::<serde_json::Value>(event.payload()).unwrap());
        });
        state.progress(1, Some(1000));
        state.progress(2, Some(1000));
        state.progress(500, Some(1000));
        state.progress(501, Some(1000));
        state.progress(1000, Some(1000));
        state.ready(vec![1, 2, 3]);
        state.app.unlisten(listener);
        let events = events.lock().unwrap();
        assert_eq!(
            events
                .iter()
                .map(|event| event["percent"].as_u64().unwrap())
                .collect::<Vec<_>>(),
            vec![0, 50, 99, 100]
        );
        assert_eq!(state.status.revision, 4);
        assert_eq!(events[3]["state"], "ready");
        assert_eq!(events[3], serde_json::to_value(&state.status).unwrap());
        assert_eq!(state.bytes.as_deref(), Some([1, 2, 3].as_slice()));
    }

    #[test]
    fn every_state_transition_is_explicit_and_invalid_transitions_do_not_mutate() {
        use Phase::*;
        let phases = [
            Idle,
            Checking,
            UpToDate,
            Available,
            Downloading,
            Ready,
            Installing,
            Failed,
            Unavailable,
        ];
        let allowed = [
            (Idle, Checking),
            (UpToDate, Checking),
            (Available, Checking),
            (Failed, Checking),
            (Checking, UpToDate),
            (Checking, Available),
            (Checking, Failed),
            (Available, Downloading),
            (Ready, Checking),
            (Failed, Downloading),
            (Downloading, Available),
            (Downloading, Ready),
            (Downloading, Failed),
            (Ready, Installing),
            (Installing, Failed),
        ];
        for from in phases {
            for to in phases {
                let mut status = state(from);
                assert_eq!(
                    status.transition(to).is_ok(),
                    allowed.contains(&(from, to)),
                    "{from:?} -> {to:?}"
                );
                assert_eq!(
                    status.state,
                    if allowed.contains(&(from, to)) {
                        to
                    } else {
                        from
                    }
                );
            }
        }
    }

    #[test]
    fn scheduled_checks_do_not_override_a_saved_opt_out() {
        let mut updater = controller(Phase::Idle);
        updater.status.check_automatically = false;
        assert!(!updater.begin_check(CheckSource::Scheduled));
        assert_eq!(updater.status.state, Phase::Idle);
        assert!(updater.begin_check(CheckSource::Manual));
        updater.checked(None);
        updater.status.check_automatically = true;
        assert!(updater.begin_check(CheckSource::Scheduled));
    }

    #[test]
    fn cancellation_keeps_the_offer_without_download_progress_or_verified_bytes() {
        let mut updater = controller(Phase::Downloading);
        updater.status.available_version = Some("0.6.2".to_owned());
        updater.progress(4, Some(10));
        updater.cancelled();
        assert_eq!(updater.status.state, Phase::Available);
        assert_eq!(updater.status.available_version.as_deref(), Some("0.6.2"));
        assert_eq!(updater.status.percent, None);
        assert!(updater.bytes.is_none());
    }

    #[test]
    fn duplicate_check_and_check_during_download_or_ready_preserve_work() {
        for phase in [
            Phase::Checking,
            Phase::Downloading,
            Phase::Ready,
            Phase::Installing,
            Phase::Unavailable,
        ] {
            let mut state = controller(phase);
            state.bytes = Some(vec![1, 2, 3]);
            assert!(!state.begin_check(CheckSource::Manual));
            assert_eq!(state.status.state, phase);
            assert_eq!(state.bytes, Some(vec![1, 2, 3]));
        }
    }

    #[test]
    fn failed_operations_clear_payloads_and_check_can_retry() {
        for phase in [Phase::Checking, Phase::Downloading, Phase::Installing] {
            let mut state = controller(phase);
            state.bytes = Some(vec![1]);
            state.failed("failure");
            assert!(state.bytes.is_none());
            assert_eq!(state.status.reason.as_deref(), Some("failure"));
            assert!(state.begin_check(CheckSource::Manual));
            assert!(state.status.reason.is_none());
        }
    }

    #[test]
    fn progress_waits_for_verification_before_ready() {
        let mut state = controller(Phase::Downloading);
        state.progress(4, None);
        assert_eq!(state.status.percent, None);
        state.progress(5, Some(10));
        assert_eq!(state.status.percent, Some(50));
        state.progress(12, Some(10));
        assert_eq!(state.status.percent, Some(99));
        assert_eq!(state.status.state, Phase::Downloading);
        state.ready(vec![1, 2]);
        assert_eq!(state.status.state, Phase::Ready);
        assert_eq!(state.status.percent, Some(100));
        assert_eq!(state.bytes, Some(vec![1, 2]));
    }

    #[test]
    fn no_update_records_check_time_and_up_to_date() {
        let mut state = controller(Phase::Checking);
        state.checked(None);
        assert_eq!(state.status.state, Phase::UpToDate);
        assert!(state.status.last_checked.is_some());
    }

    #[test]
    fn preferences_default_to_automatic_stable_and_migrate_legacy_settings() {
        let mut random = [0_u8; 16];
        getrandom::fill(&mut random).unwrap();
        let directory = std::env::temp_dir().join(format!("spot64-update-{random:x?}"));
        fs::create_dir(&directory).unwrap();
        let path = directory.join("updater.json");
        assert_eq!(
            load_preferences(&path).unwrap(),
            Preferences {
                check_automatically: true,
                preview: false,
            }
        );
        for automatic in [false, true] {
            fs::write(
                &path,
                serde_json::json!({ "automatic": automatic }).to_string(),
            )
            .unwrap();
            let expected = Preferences {
                check_automatically: automatic,
                preview: false,
            };
            assert_eq!(load_preferences(&path).unwrap(), expected);
            assert_eq!(
                serde_json::from_slice::<serde_json::Value>(&fs::read(&path).unwrap()).unwrap(),
                serde_json::json!({ "check_automatically": automatic, "preview": false }),
            );
        }
        for check_automatically in [false, true] {
            for preview in [false, true] {
                let expected = Preferences {
                    check_automatically,
                    preview,
                };
                save_preferences(&path, expected).unwrap();
                assert_eq!(load_preferences(&path).unwrap(), expected);
            }
        }
        fs::write(&path, b"broken").unwrap();
        assert!(load_preferences(&path).is_err());
        fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn stable_retains_the_configured_feed_and_preview_overrides_it() {
        let config: serde_json::Value =
            serde_json::from_str(include_str!("../tauri.conf.json")).unwrap();
        assert_eq!(
            config["plugins"]["updater"]["endpoints"][0],
            "https://github.com/spot64-chess/spot64/releases/latest/download/latest.json"
        );
        assert_eq!(feed_override(false), None);
        if cfg!(feature = "updater-test") {
            assert_eq!(feed_override(true), None);
        } else {
            assert_eq!(
                feed_override(true),
                Some(
                    "https://github.com/spot64-chess/spot64/releases/download/preview/latest.json"
                )
            );
        }
    }

    #[test]
    fn disabling_automatic_checks_skips_scheduled_network_work_but_not_manual_checks() {
        let mut state = controller(Phase::Idle);
        state.status.check_automatically = false;
        assert!(!state.begin_check(CheckSource::Scheduled));
        assert_eq!(state.status.state, Phase::Idle);
        assert_eq!(state.status.revision, 0);
        assert!(state.begin_check(CheckSource::Manual));
        state.checked(None);
        assert!(!state.begin_check(CheckSource::Scheduled));
        state.status.check_automatically = true;
        assert!(state.begin_check(CheckSource::Scheduled));
    }

    #[test]
    fn changing_channel_discards_an_old_ready_update_and_checks_the_new_feed() {
        let mut state = controller(Phase::Ready);
        state.bytes = Some(vec![1, 2, 3]);
        state.status.available_version = Some("0.6.2".to_owned());
        state.status.percent = Some(100);
        state.status.check_automatically = false;
        assert!(state.begin_check(CheckSource::ChannelChange));
        assert_eq!(state.status.state, Phase::Checking);
        assert!(state.bytes.is_none());
        assert!(state.status.available_version.is_none());
        assert!(state.status.percent.is_none());
    }

    #[test]
    fn a_preview_waits_only_for_stable_when_no_newer_release_was_found() {
        let mut state = controller(Phase::Checking);
        state.status.installed_version = "0.6.1".to_owned();
        state.status.preview_build = true;
        assert!(!state.status.waiting_for_stable());
        state.checked(None);
        assert_eq!(
            state.status.reason.as_deref(),
            Some("You'll stay on 0.6.1 until a Stable release passes it.")
        );
        state.status.preview = true;
        assert!(state.begin_check(CheckSource::Manual));
        state.checked(None);
        assert!(state.status.reason.is_none());
        state.status.preview = false;
        state.status.preview_build = false;
        assert!(state.begin_check(CheckSource::Manual));
        state.checked(None);
        assert!(state.status.reason.is_none());
    }

    #[test]
    fn every_unavailable_reason_has_a_remediation() {
        assert!(installation_reason(
            Installation::LinuxPackage,
            Path::new("/usr/bin/spot64"),
            true
        )
        .unwrap()
        .contains(".deb"));
        assert!(installation_reason(
            Installation::MacBundle,
            Path::new("/private/var/folders/x/AppTranslocation/y/Spot64.app/Contents/MacOS/spot64"),
            true
        )
        .unwrap()
        .contains("Applications"));
        for kind in [
            Installation::AppImage,
            Installation::MacBundle,
            Installation::Windows,
        ] {
            assert!(installation_reason(kind, Path::new("/apps/Spot64"), false)
                .unwrap()
                .contains("read-only"));
            assert!(installation_reason(kind, Path::new("/apps/Spot64"), true).is_none());
        }
        let status = UpdateStatus::new(
            "0.6.1".to_owned(),
            Preferences::default(),
            Some("unavailable".to_owned()),
        );
        assert_eq!(status.state, Phase::Unavailable);
        assert_eq!(status.download_url, DOWNLOAD_URL);
    }

    #[test]
    fn network_failures_cannot_be_mistaken_for_signature_rejections() {
        assert!(
            !download_failure(&tauri_plugin_updater::Error::Network("offline".to_owned()))
                .contains("signature")
        );
        assert!(download_failure(&tauri_plugin_updater::Error::Minisign(
            minisign_verify::Error::InvalidSignature
        ))
        .contains("signature"));
        assert!(
            download_failure(&tauri_plugin_updater::Error::SignatureUtf8(
                "redacted".to_owned()
            ))
            .contains("signature")
        );
    }

    #[test]
    fn signed_version_failures_are_signature_rejections() {
        for error in [
            tauri_plugin_updater::Error::SignedVersionMismatch {
                signed: "0.6.1".to_owned(),
                announced: "0.6.2".to_owned(),
            },
            tauri_plugin_updater::Error::MissingSignedVersion,
        ] {
            assert!(download_failure(&error).contains("signature"));
            assert!(download_failure(&error).contains("version"));
        }
    }

    #[test]
    fn real_read_only_installation_is_detected_without_overwriting_anything() {
        let mut random = [0_u8; 16];
        getrandom::fill(&mut random).unwrap();
        let directory = std::env::temp_dir().join(format!("spot64-readonly-{random:x?}"));
        fs::create_dir(&directory).unwrap();
        let executable = directory.join("Spot64");
        fs::write(&executable, b"fixture").unwrap();
        assert!(writable_location(&executable));
        let original = fs::metadata(&executable).unwrap().permissions();
        let mut read_only = original.clone();
        read_only.set_readonly(true);
        fs::set_permissions(&executable, read_only).unwrap();
        assert!(!writable_location(&executable));
        fs::set_permissions(&executable, original).unwrap();
        assert_eq!(fs::read(&executable).unwrap(), b"fixture");
        fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn serialized_contract_is_camel_case() {
        let value = serde_json::to_value(state(Phase::UpToDate)).unwrap();
        assert_eq!(value["state"], "upToDate");
        for key in [
            "installedVersion",
            "availableVersion",
            "lastChecked",
            "downloadUrl",
            "releaseNotesUrl",
        ] {
            assert!(value.get(key).is_some());
        }
    }
}

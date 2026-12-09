//! Relaunch an AppImage after an update with the environment it had before
//! its own AppRun changed it.
//!
//! The AppImage runtime, AppImageKit's AppRun and the linuxdeploy GTK hook
//! point library, data and module paths into the mounted AppImage. A child
//! started with those values loads the old bundle's libraries: on hosts whose
//! `/usr/bin/env` needs a newer system libsystemd, the new AppRun then fails
//! before bash starts. Tauri's own restart passes the whole environment on.
use std::{
    ffi::{OsStr, OsString},
    os::unix::ffi::{OsStrExt, OsStringExt},
    path::{Path, PathBuf},
    process::Command,
    sync::OnceLock,
};

/// AppRun puts `$APPDIR` entries in front of these lists and keeps the old value last.
const PREPENDED: [&str; 9] = [
    "PATH",
    "LD_LIBRARY_PATH",
    "PYTHONPATH",
    "XDG_DATA_DIRS",
    "PERLLIB",
    "GSETTINGS_SCHEMA_DIR",
    "QT_PLUGIN_PATH",
    "GST_PLUGIN_SYSTEM_PATH",
    "GST_PLUGIN_SYSTEM_PATH_1_0",
];

/// The runtime, AppRun or the GTK hook set these outright. The new AppImage sets them again.
const REPLACED: [&str; 14] = [
    "APPDIR",
    "APPIMAGE",
    "ARGV0",
    "OWD",
    "PYTHONHOME",
    "PYTHONDONTWRITEBYTECODE",
    "GTK_DATA_PREFIX",
    "GTK_THEME",
    "GI_TYPELIB_PATH",
    "GIO_MODULE_DIR",
    "GTK_EXE_PREFIX",
    "GTK_PATH",
    "GTK_IM_MODULE_FILE",
    "GDK_PIXBUF_MODULE_FILE",
];

#[derive(Debug, PartialEq, Eq)]
pub struct Relaunch {
    pub program: PathBuf,
    pub args: Vec<OsString>,
    pub environment: Vec<(OsString, OsString)>,
    pub directory: PathBuf,
}

impl Relaunch {
    /// Plans the relaunch of `appimage` from the current process state.
    /// Returns `None` when the process does not run from a mounted AppImage.
    pub fn plan(
        appimage: &Path,
        args: &[OsString],
        variables: impl IntoIterator<Item = (OsString, OsString)>,
    ) -> Option<Self> {
        let variables: Vec<_> = variables.into_iter().collect();
        let value = |name: &str| {
            variables
                .iter()
                .find(|(key, _)| key == name)
                .map(|(_, value)| value.clone())
        };
        let appdir = PathBuf::from(value("APPDIR").filter(|dir| !dir.is_empty())?);
        // The GTK hook inserts `$APPDIR/usr/share:/usr/share:` in front of XDG_DATA_DIRS.
        let gtk_hook = value("GTK_DATA_PREFIX").is_some_and(|prefix| Path::new(&prefix) == appdir);
        let mut environment: Vec<_> = variables
            .iter()
            .filter(|(key, _)| key != "PWD" && !REPLACED.iter().any(|name| key == name))
            .filter_map(|(key, value)| {
                if !PREPENDED.iter().any(|name| key == name) {
                    return Some((key.clone(), value.clone()));
                }
                let gtk_share = gtk_hook && key == "XDG_DATA_DIRS";
                restore_list(value, &appdir, gtk_share).map(|value| (key.clone(), value))
            })
            .collect();
        // AppRun changes into `$APPDIR/usr`, which disappears when this process exits.
        let directory = value("OWD")
            .map(PathBuf::from)
            .filter(|dir| dir.is_absolute() && !dir.starts_with(&appdir) && dir.is_dir())
            .or_else(|| value("HOME").map(PathBuf::from).filter(|dir| dir.is_dir()))
            .unwrap_or_else(|| PathBuf::from("/"));
        // AppRun's bash exported PWD as `$APPDIR/usr`.
        environment.push(("PWD".into(), directory.clone().into()));
        Some(Self {
            program: appimage.to_owned(),
            args: args.iter().skip(1).cloned().collect(),
            environment,
            directory,
        })
    }

    pub fn spawn(&self) -> std::io::Result<()> {
        Command::new(&self.program)
            .args(&self.args)
            .env_clear()
            .envs(self.environment.iter().map(|(key, value)| (key, value)))
            .current_dir(&self.directory)
            .spawn()
            .map(drop)
    }
}

/// Drops the leading entries inside `appdir`; `None` when nothing of the user's value is left.
fn restore_list(value: &OsStr, appdir: &Path, gtk_share: bool) -> Option<OsString> {
    let mut entries: Vec<&[u8]> = value.as_bytes().split(|byte| *byte == b':').collect();
    let inside =
        |entry: &[u8]| !entry.is_empty() && Path::new(OsStr::from_bytes(entry)).starts_with(appdir);
    let mut start = entries.iter().take_while(|entry| inside(entry)).count();
    if gtk_share
        && entries
            .get(start)
            .is_some_and(|entry| *entry == b"/usr/share")
    {
        start += 1;
    }
    entries.drain(..start);
    if entries.iter().all(|entry| entry.is_empty()) {
        return None;
    }
    Some(OsString::from_vec(entries.join(&b':')))
}

static SCHEDULED: OnceLock<Relaunch> = OnceLock::new();

/// Records the relaunch for the exit handler. Returns false when Tauri's restart must be used.
pub fn schedule(env: &tauri::Env) -> bool {
    let Some(appimage) = env.appimage.as_ref() else {
        return false;
    };
    let Some(plan) = Relaunch::plan(Path::new(appimage), &env.args_os, std::env::vars_os()) else {
        return false;
    };
    // A second restart request in the same process keeps the first plan.
    let _ = SCHEDULED.set(plan);
    true
}

pub fn scheduled() -> Option<&'static Relaunch> {
    SCHEDULED.get()
}

#[cfg(test)]
mod tests {
    use super::*;

    const APPDIR: &str = "/tmp/.mount_Spot64Old";

    fn pairs(values: &[(&str, &str)]) -> Vec<(OsString, OsString)> {
        values
            .iter()
            .map(|(key, value)| (OsString::from(key), OsString::from(value)))
            .collect()
    }

    /// The environment AppImageKit's AppRun and the linuxdeploy GTK hook leave
    /// for a user whose own environment is `original`.
    fn after_apprun(original: &[(&str, &str)]) -> Vec<(OsString, OsString)> {
        let get = |name: &str| {
            original
                .iter()
                .find(|(key, _)| *key == name)
                .map_or("", |(_, value)| value)
        };
        let a = APPDIR;
        let mut values: Vec<(String, String)> = original
            .iter()
            .filter(|(key, _)| !PREPENDED.contains(key))
            .map(|(key, value)| ((*key).to_owned(), (*value).to_owned()))
            .collect();
        let hooked_share = format!("{a}/usr/share:/usr/share:{}", get("XDG_DATA_DIRS"));
        let hooked_schemas = format!("{a}//usr/share/glib-2.0/schemas");
        values.retain(|(key, _)| key != "PWD" && !REPLACED.contains(&key.as_str()));
        values.extend([
            ("APPDIR".into(), a.into()),
            ("APPIMAGE".into(), "/home/u/Apps/Spot64.AppImage".into()),
            ("ARGV0".into(), "./Spot64.AppImage".into()),
            ("OWD".into(), "/".into()),
            ("PWD".into(), format!("{a}/usr")),
            ("GTK_DATA_PREFIX".into(), a.into()),
            ("GTK_THEME".into(), "Adwaita:dark".into()),
            ("GTK_PATH".into(), format!("{a}//usr/lib/gtk-3.0")),
            ("GDK_PIXBUF_MODULE_FILE".into(), format!("{a}//usr/lib/gdk-pixbuf-2.0/2.10.0/loaders.cache")),
            ("PYTHONHOME".into(), format!("{a}/usr/")),
            ("PYTHONDONTWRITEBYTECODE".into(), "1".into()),
            ("PATH".into(), format!("{a}/usr/bin/:{a}/usr/sbin/:{a}/usr/games/:{a}/bin/:{a}/sbin/:{}", get("PATH"))),
            ("LD_LIBRARY_PATH".into(), format!("{a}/usr/lib/:{a}/usr/lib/i386-linux-gnu/:{a}/usr/lib/x86_64-linux-gnu/:{a}/usr/lib32/:{a}/usr/lib64/:{a}/lib/:{a}/lib/i386-linux-gnu/:{a}/lib/x86_64-linux-gnu/:{a}/lib32/:{a}/lib64/:{}", get("LD_LIBRARY_PATH"))),
            ("PYTHONPATH".into(), format!("{a}/usr/share/pyshared/:{}", get("PYTHONPATH"))),
            ("XDG_DATA_DIRS".into(), format!("{a}/usr/share/:{hooked_share}")),
            ("PERLLIB".into(), format!("{a}/usr/share/perl5/:{a}/usr/lib/perl5/:{}", get("PERLLIB"))),
            ("GSETTINGS_SCHEMA_DIR".into(), format!("{a}/usr/share/glib-2.0/schemas/:{hooked_schemas}")),
            ("QT_PLUGIN_PATH".into(), format!("{a}/usr/lib/qt4/plugins/:{a}/usr/lib/qt5/plugins/:{}", get("QT_PLUGIN_PATH"))),
            ("GST_PLUGIN_SYSTEM_PATH".into(), format!("{a}/usr/lib/gstreamer:{}", get("GST_PLUGIN_SYSTEM_PATH"))),
            ("GST_PLUGIN_SYSTEM_PATH_1_0".into(), format!("{a}/usr/lib/gstreamer-1.0:{}", get("GST_PLUGIN_SYSTEM_PATH_1_0"))),
        ]);
        values
            .into_iter()
            .map(|(key, value)| (key.into(), value.into()))
            .collect()
    }

    fn sorted(mut values: Vec<(OsString, OsString)>) -> Vec<(OsString, OsString)> {
        values.sort();
        values
    }

    fn plan(variables: Vec<(OsString, OsString)>) -> Relaunch {
        let args = [
            OsString::from("/tmp/.mount_Spot64Old/usr/bin/spot64-desktop"),
            OsString::from("--flag"),
        ];
        Relaunch::plan(Path::new("/home/u/Apps/Spot64.AppImage"), &args, variables).unwrap()
    }

    #[test]
    fn relaunch_restores_the_environment_from_before_apprun() {
        let original = [
            ("HOME", "/home/u"),
            ("PATH", "/usr/local/bin:/usr/bin"),
            ("XDG_DATA_DIRS", "/usr/local/share:/usr/share"),
            ("LD_LIBRARY_PATH", "/opt/lib"),
            ("APPIMAGE_EXTRACT_AND_RUN", "1"),
            ("SPOT64_DATA_DIR", "/home/u/data"),
        ];
        let relaunch = plan(after_apprun(&original));
        let mut expected = pairs(&original);
        expected.push(("PWD".into(), "/".into()));
        assert_eq!(sorted(relaunch.environment), sorted(expected));
        assert_eq!(relaunch.program, Path::new("/home/u/Apps/Spot64.AppImage"));
        assert_eq!(relaunch.args, [OsString::from("--flag")]);
    }

    #[test]
    fn relaunch_unsets_variables_the_user_did_not_have() {
        // The test report's case: no LD_LIBRARY_PATH before launch, so none after.
        let original = [("HOME", "/"), ("PATH", "/usr/bin:/bin")];
        let relaunch = plan(after_apprun(&original));
        let mut expected = pairs(&original);
        expected.push(("PWD".into(), "/".into()));
        assert_eq!(sorted(relaunch.environment.clone()), sorted(expected));
        assert!(!relaunch
            .environment
            .iter()
            .any(|(_, value)| value.to_string_lossy().contains(APPDIR)));
    }

    #[test]
    fn relaunch_leaves_the_old_mount_as_working_directory() {
        let home = std::env::temp_dir();
        let home = home.to_str().unwrap();
        let mut variables = after_apprun(&[("HOME", home)]);
        variables.retain(|(key, _)| key != "OWD");
        variables.push(("OWD".into(), format!("{APPDIR}/usr").into()));
        assert_eq!(plan(variables).directory, Path::new(home));
        // A launch from a folder that still exists returns there.
        assert_eq!(
            plan(after_apprun(&[("HOME", home)])).directory,
            Path::new("/")
        );
    }

    #[test]
    fn processes_outside_a_mounted_appimage_use_the_tauri_restart() {
        let args = [OsString::from("spot64-desktop")];
        assert!(Relaunch::plan(
            Path::new("/x.AppImage"),
            &args,
            pairs(&[("PATH", "/usr/bin")])
        )
        .is_none());
    }

    #[test]
    fn list_restore_keeps_user_entries_after_the_appimage_prefix() {
        let appdir = Path::new(APPDIR);
        let value = OsString::from(format!(
            "{APPDIR}/usr/lib/:{APPDIR}//lib64/:/opt/a:{APPDIR}/kept"
        ));
        assert_eq!(
            restore_list(&value, appdir, false),
            Some(format!("/opt/a:{APPDIR}/kept").into())
        );
        assert_eq!(
            restore_list(OsStr::new("/tmp/.mount_Spot64Older/lib"), appdir, false),
            Some("/tmp/.mount_Spot64Older/lib".into())
        );
        assert_eq!(restore_list(OsStr::new("/usr/share"), appdir, true), None);
    }
}

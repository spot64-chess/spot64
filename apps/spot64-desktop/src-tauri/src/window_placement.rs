use serde::Deserialize;
use std::{collections::HashMap, fs::File, io::BufReader};
use tauri::{LogicalSize, Manager, Monitor, PhysicalPosition, PhysicalSize, WebviewWindow};
use tauri_plugin_window_state::{AppHandleExt, StateFlags, WindowExt};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Frame {
    position: PhysicalPosition<i32>,
    size: PhysicalSize<u32>,
}

#[derive(Deserialize)]
struct SavedFrame {
    width: u32,
    height: u32,
    x: i32,
    y: i32,
    prev_x: i32,
    prev_y: i32,
    maximized: bool,
}

impl SavedFrame {
    fn load(window: &WebviewWindow) -> tauri::Result<Option<Frame>> {
        let app = window.app_handle();
        let path = app.path().app_config_dir()?.join(app.filename());
        let states = File::open(path).ok().and_then(|file| {
            serde_json::from_reader::<_, HashMap<String, Self>>(BufReader::new(file)).ok()
        });
        Ok(states
            .and_then(|mut states| states.remove(window.label()))
            .filter(|state| state.width > 0 && state.height > 0)
            .map(Self::normal))
    }

    fn normal(self) -> Frame {
        Frame {
            position: if self.maximized {
                PhysicalPosition::new(self.prev_x, self.prev_y)
            } else {
                PhysicalPosition::new(self.x, self.y)
            },
            size: PhysicalSize::new(self.width, self.height),
        }
    }
}

impl Frame {
    fn work_area(monitor: &Monitor) -> Self {
        let area = monitor.work_area();
        Self {
            position: area.position,
            size: area.size,
        }
    }

    fn exceeds(self, screen: Self) -> bool {
        self.size.width > screen.size.width || self.size.height > screen.size.height
    }

    fn overlap(self, other: Self) -> u64 {
        fn length(a: i32, a_len: u32, b: i32, b_len: u32) -> u64 {
            let start = i64::from(a.max(b));
            let end = (i64::from(a) + i64::from(a_len)).min(i64::from(b) + i64::from(b_len));
            end.saturating_sub(start).max(0) as u64
        }
        length(
            self.position.x,
            self.size.width,
            other.position.x,
            other.size.width,
        ) * length(
            self.position.y,
            self.size.height,
            other.position.y,
            other.size.height,
        )
    }

    fn fit(self, screen: Self, minimum: PhysicalSize<u32>) -> Self {
        fn axis(
            pos: i32,
            length: u32,
            start: i32,
            capacity: u32,
            minimum: u32,
            centre: bool,
        ) -> (i32, u32) {
            let length = length.clamp(minimum.min(capacity), capacity);
            let remaining = i64::from(capacity - length);
            let start = i64::from(start);
            let position = if centre {
                start + remaining / 2
            } else {
                i64::from(pos).clamp(start, start + remaining)
            };
            (position as i32, length)
        }
        let centre = self.overlap(screen) == 0;
        let (x, width) = axis(
            self.position.x,
            self.size.width,
            screen.position.x,
            screen.size.width,
            minimum.width,
            centre,
        );
        let (y, height) = axis(
            self.position.y,
            self.size.height,
            screen.position.y,
            screen.size.height,
            minimum.height,
            centre,
        );
        Self {
            position: PhysicalPosition::new(x, y),
            size: PhysicalSize::new(width, height),
        }
    }
}

fn best_screen<'a>(
    saved: Frame,
    screens: impl Iterator<Item = &'a Monitor>,
    primary: Option<&'a Monitor>,
) -> Option<&'a Monitor> {
    screens
        .max_by_key(|screen| saved.overlap(Frame::work_area(screen)))
        .filter(|screen| saved.overlap(Frame::work_area(screen)) != 0)
        .or(primary)
}

pub(crate) fn restore(window: &WebviewWindow, minimum: LogicalSize<f64>) -> tauri::Result<()> {
    window.restore_state(StateFlags::DECORATIONS)?;
    // The plugin persists the normal content size. Read it before asking the OS to
    // resize: a queued macOS resize has not changed the reported frame yet.
    let saved = SavedFrame::load(window)?;
    let frame = match saved {
        Some(saved) => saved,
        None => Frame {
            position: window.outer_position()?,
            size: window.inner_size()?,
        },
    };
    let screens = window.available_monitors()?;
    let primary = window.primary_monitor()?;
    if let Some(screen) = best_screen(frame, screens.iter(), primary.as_ref().or(screens.first())) {
        // A window without a saved place is centred already; touch it only if the
        // screen is too small for it.
        if saved.is_some() || frame.exceeds(Frame::work_area(screen)) {
            fit_window(window, frame, screen, minimum)?;
        }
    }
    window.restore_state(StateFlags::MAXIMIZED | StateFlags::FULLSCREEN)
}

fn fit_window(
    window: &WebviewWindow,
    saved: Frame,
    screen: &Monitor,
    minimum: LogicalSize<f64>,
) -> tauri::Result<()> {
    let inner = window.inner_size()?;
    let outer = window.outer_size()?;
    let scale = screen.scale_factor();
    let border = PhysicalSize::new(
        outer.width.saturating_sub(inner.width),
        outer.height.saturating_sub(inner.height),
    )
    .to_logical::<f64>(window.scale_factor()?)
    .to_physical::<u32>(scale);
    let outer_size = |inner: PhysicalSize<u32>| {
        PhysicalSize::new(
            inner.width.saturating_add(border.width),
            inner.height.saturating_add(border.height),
        )
    };
    let inner_size = |outer: PhysicalSize<u32>| {
        PhysicalSize::new(
            outer.width.saturating_sub(border.width),
            outer.height.saturating_sub(border.height),
        )
    };
    let outer_min = outer_size(minimum.to_physical(scale));
    let area = Frame::work_area(screen);
    let fitted = Frame {
        size: outer_size(saved.size),
        ..saved
    }
    .fit(area, outer_min);
    if outer_min.width > area.size.width || outer_min.height > area.size.height {
        let minimum = inner_size(PhysicalSize::new(
            outer_min.width.min(area.size.width),
            outer_min.height.min(area.size.height),
        ));
        window.set_min_size(Some(minimum.to_logical::<f64>(scale)))?;
    }
    let size = inner_size(fitted.size);
    #[cfg(target_os = "macos")]
    {
        // The setter otherwise converts physical coordinates using the old display's scale.
        window.set_position(fitted.position.to_logical::<f64>(scale))?;
        window.set_size(size.to_logical::<f64>(scale))?;
    }
    #[cfg(not(target_os = "macos"))]
    {
        window.set_position(fitted.position)?;
        window.set_size(size)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn frame(x: i32, y: i32, width: u32, height: u32) -> Frame {
        Frame {
            position: PhysicalPosition::new(x, y),
            size: PhysicalSize::new(width, height),
        }
    }

    #[test]
    fn restores_the_normal_frame_from_a_maximised_save() {
        let saved: SavedFrame = serde_json::from_str(
            r#"{"width":1000,"height":680,"x":0,"y":24,"prev_x":-1100,"prev_y":85,"maximized":true,"fullscreen":false}"#,
        )
        .unwrap();
        assert_eq!(saved.normal(), frame(-1100, 85, 1000, 680));
    }

    #[test]
    fn keeps_frame_on_secondary_display_with_negative_coordinates() {
        let primary = frame(0, 24, 1920, 1056);
        let left = frame(-1280, 24, 1280, 760);
        let saved = frame(-1100, 85, 1000, 680);
        assert!(saved.overlap(left) > saved.overlap(primary));
        assert_eq!(saved.fit(left, PhysicalSize::new(960, 560)), saved);
    }

    #[test]
    fn fits_a_frame_straddling_the_top_and_right_of_a_display() {
        let screen = frame(1920, 32, 1440, 820);
        let saved = frame(2900, 10, 1120, 850);
        assert_eq!(
            saved.fit(screen, PhysicalSize::new(960, 560)),
            frame(2240, 32, 1120, 820)
        );
    }

    #[test]
    fn centres_a_disconnected_frame_and_respects_the_remaining_work_area() {
        let screen = frame(0, 24, 1280, 700);
        let saved = frame(-2680, -50, 1100, 1000);
        assert_eq!(
            saved.fit(screen, PhysicalSize::new(960, 560)),
            frame(90, 24, 1100, 700)
        );
    }

    #[test]
    fn only_a_screen_too_small_for_the_first_window_moves_it() {
        let first = frame(83, 0, 1200, 820);
        let laptop = frame(0, 0, 1366, 728);
        assert!(!first.exceeds(frame(0, 24, 1440, 820)));
        assert!(first.exceeds(laptop));
        assert_eq!(
            first.fit(laptop, PhysicalSize::new(960, 560)),
            frame(83, 0, 1200, 728)
        );
    }

    #[test]
    fn prefers_fitting_over_the_minimum_on_a_small_display() {
        let screen = frame(50, 25, 800, 500);
        let saved = frame(50, 25, 1200, 820);
        assert_eq!(saved.fit(screen, PhysicalSize::new(960, 560)), screen);
    }
}

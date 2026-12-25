use tauri::{LogicalSize, Monitor, PhysicalPosition, PhysicalSize, WebviewWindow};
use tauri_plugin_window_state::{StateFlags, WindowExt};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Frame {
    position: PhysicalPosition<i32>,
    size: PhysicalSize<u32>,
}

impl Frame {
    fn work_area(monitor: &Monitor) -> Self {
        let area = monitor.work_area();
        Self {
            position: area.position,
            size: area.size,
        }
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
    // Restore the normal frame before maximising or entering full screen. The
    // plugin still owns placement, modes, and the saved state file.
    window.restore_state(StateFlags::POSITION | StateFlags::SIZE | StateFlags::DECORATIONS)?;
    let saved = Frame {
        position: window.outer_position()?,
        size: window.outer_size()?,
    };
    let screens = window.available_monitors()?;
    let primary = window.primary_monitor()?;
    if let Some(screen) = best_screen(saved, screens.iter(), primary.as_ref().or(screens.first())) {
        let inner = window.inner_size()?;
        let width_frame = saved.size.width.saturating_sub(inner.width);
        let height_frame = saved.size.height.saturating_sub(inner.height);
        let min = minimum.to_physical::<u32>(screen.scale_factor());
        let outer_min = PhysicalSize::new(min.width + width_frame, min.height + height_frame);
        let area = Frame::work_area(screen);
        let fitted = saved.fit(area, outer_min);
        if outer_min.width > area.size.width || outer_min.height > area.size.height {
            window.set_min_size(Some(PhysicalSize::new(
                min.width.min(area.size.width.saturating_sub(width_frame)),
                min.height
                    .min(area.size.height.saturating_sub(height_frame)),
            )))?;
        }
        if fitted.size != saved.size {
            window.set_size(PhysicalSize::new(
                fitted.size.width.saturating_sub(width_frame),
                fitted.size.height.saturating_sub(height_frame),
            ))?;
        }
        if fitted.position != saved.position {
            window.set_position(fitted.position)?;
        }
    }
    window.restore_state(StateFlags::MAXIMIZED | StateFlags::FULLSCREEN)?;
    window.show()?;
    window.set_focus()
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
    fn prefers_fitting_over_the_minimum_on_a_small_display() {
        let screen = frame(50, 25, 800, 500);
        let saved = frame(50, 25, 1200, 820);
        assert_eq!(saved.fit(screen, PhysicalSize::new(960, 560)), screen);
    }
}

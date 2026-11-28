"""Desktop Applications: Windows / macOS software only."""
from __future__ import annotations

from core.platform_manager import OS_LABELS
from ui.applications_page import LibraryPage, Notice


class DesktopAppsPage(LibraryPage):
    title = "Desktop Applications"
    subtitle = "JPHON software for Windows and macOS. Install buttons appear only when a real installer is published for your computer."
    base = "desktop"

    def extra_top(self) -> None:
        info = self.ctrl.info
        if info.supported:
            text = (f"Showing installers for {OS_LABELS[info.os]} ({info.arch}). Applications without a published "
                    f"installer for this platform show “Not Available for This Platform”.")
        else:
            text = info.reason
        self.body.addWidget(Notice(text))

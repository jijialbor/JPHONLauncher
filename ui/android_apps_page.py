"""Android Applications: information and official download links only — never installed here."""
from __future__ import annotations

from ui.applications_page import LibraryPage, Notice


class AndroidAppsPage(LibraryPage):
    title = "Android Applications"
    subtitle = "JPHON apps for Android phones and tablets."
    base = "android"
    show_filters = False

    def extra_top(self) -> None:
        self.body.addWidget(Notice(
            "Android applications are installed on your Android device, not on this computer. "
            "Open an application to see its details and its official download link when one is available."))

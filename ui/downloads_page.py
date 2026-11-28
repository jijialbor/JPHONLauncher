"""Downloads: Downloading / Queued / Completed / Failed, updated live."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QProgressBar, QVBoxLayout

from core.download_manager import (CANCELLED, COMPLETED, DOWNLOADING, FAILED, PAUSED, QUEUED, VERIFYING,
                                   DownloadTask)
from core.paths import resource
from ui.components import widgets as w
from ui.components.page import Page, clear_layout

SECTIONS = [
    ("Downloading", (DOWNLOADING, VERIFYING, PAUSED)),
    ("Queued", (QUEUED,)),
    ("Completed", (COMPLETED,)),
    ("Failed", (FAILED,)),
]
OS_NAMES = {"windows": "Windows", "macos": "macOS"}


class DownloadRow(QFrame):
    def __init__(self, page: "DownloadsPage", task: DownloadTask):
        super().__init__()
        self.page, self.task = page, task
        self.setObjectName("Panel")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(12)
        app = page.ctrl.catalog.get(task.app_id)
        icon = page.ctrl.catalogs.local_asset(app.icon) if app else resource("assets", "icons", "jphon_launcher_256.png")
        h.addWidget(w.AppIcon(icon, 40))
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(w.label(f"{task.app_name} {task.version}", "CardTitle"))
        col.addWidget(w.label(f"{OS_NAMES.get(task.os, task.os)}  ·  {task.asset.name}", "Small"))
        h.addLayout(col, 1)
        self.pill = w.Pill()
        h.addWidget(self.pill)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        h.addLayout(self.actions)
        v.addLayout(h)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        v.addWidget(self.bar)
        self.detail = w.label("", "Small", wrap=True)
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.detail)
        self._state = None
        self.update_view()

    def update_view(self) -> None:
        t = self.task
        self.bar.setValue(int(t.progress * 1000) if t.status != COMPLETED else 1000)
        self.bar.setVisible(t.status in (DOWNLOADING, VERIFYING, PAUSED, QUEUED))
        size = f"{w.human_size(t.downloaded)} of {w.human_size(t.total or t.asset.size)}"
        if t.status == DOWNLOADING:
            self.pill.set(f"{int(t.progress * 100)}%", "accent")
            self.detail.setText(f"{size}  ·  {w.human_speed(t.speed)}  ·  {w.human_eta(t.eta_seconds)} remaining"
                                + (f"  ·  {t.error}" if t.error else ""))
        elif t.status == VERIFYING:
            self.pill.set("Verifying", "accent")
            self.detail.setText("Checking SHA-256…")
        elif t.status == PAUSED:
            self.pill.set("Paused", "warn")
            self.detail.setText(size)
        elif t.status == QUEUED:
            self.pill.set("Queued", "muted")
            self.detail.setText(f"Waiting for a free download slot  ·  {w.human_size(t.asset.size)}")
        elif t.status == COMPLETED:
            self.pill.set("Verified" if t.verified else "Completed", "ok" if t.verified else "warn")
            sig = {"valid": "digitally signed", "unsigned": "not code-signed", "invalid": "INVALID signature",
                   "unknown": "signature not checked"}.get(t.signature, "")
            self.detail.setText(f"{w.human_size(t.total)}  ·  SHA-256 {t.sha256[:16]}…" + (f"  ·  {sig}" if sig else ""))
        elif t.status == FAILED:
            self.pill.set("Failed", "bad")
            self.detail.setText(t.error)
        if self._state != t.status:
            self._state = t.status
            self._build_actions()

    def _build_actions(self) -> None:
        clear_layout(self.actions)
        ctrl, t, r = self.page.ctrl, self.task, self.page.router
        tips = {"x": "Cancel download", "folder": "Show in folder", "trash": "Remove from list and delete file"}

        def add(text, obj, ic, fn):
            b = w.button(text, obj, ic, fn)
            if not text:
                b.setToolTip(tips.get(ic, ""))
            self.actions.addWidget(b)
        if t.status == DOWNLOADING:
            add("Pause", None, "pause", lambda: ctrl.downloads.pause(t.id))
            add("", "Ghost", "x", lambda: ctrl.downloads.cancel(t.id))
        elif t.status in (PAUSED,):
            add("Resume", "Primary", "play", lambda: ctrl.downloads.resume(t.id))
            add("", "Ghost", "x", lambda: ctrl.downloads.cancel(t.id))
        elif t.status == QUEUED:
            add("", "Ghost", "x", lambda: ctrl.downloads.cancel(t.id))
        elif t.status == COMPLETED:
            if t.purpose == "launcher":
                add("Restart & Update", "Primary", "refresh", lambda: r.apply_launcher_update(t))
            else:
                add("Install", "Primary", "download", lambda: ctrl.install_downloaded(t.id))
            add("", "Ghost", "folder", lambda: r.open_folder(str(t.dest)))
            add("", "Ghost", "trash", lambda: self.page.remove(t.id, delete_file=True))
        elif t.status == FAILED:
            add("Retry", "Primary", "refresh", lambda: ctrl.downloads.retry(t.id))
            add("", "Ghost", "trash", lambda: self.page.remove(t.id, delete_file=True))


class DownloadsPage(Page):
    title = "Downloads"
    subtitle = "Installers are verified with SHA-256 before they can be installed."

    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        self.head_actions.addWidget(w.button("Open Download Folder", None, "folder",
                                             lambda: router.open_folder(str(ctrl.settings.download_dir))))
        self.head_actions.addWidget(w.button("Clear Completed", None, "trash", self._clear))
        self.rows: dict[str, DownloadRow] = {}
        self.section_boxes: dict[str, QVBoxLayout] = {}
        self.section_titles = {}
        for name, _ in SECTIONS:
            title = w.label(name, "SectionTitle")
            self.section_titles[name] = title
            self.body.addWidget(title)
            box = QVBoxLayout()
            box.setSpacing(10)
            self.section_boxes[name] = box
            self.body.addLayout(box)
        self.empty = w.EmptyState("download", "No downloads yet", "Install an application and its download appears here.")
        self.body.addWidget(self.empty)
        self.body.addStretch(1)
        self.refresh()

    def _clear(self):
        self.ctrl.downloads.clear_finished()
        self.refresh()

    def remove(self, task_id: str, delete_file: bool = False):
        if delete_file:
            self.ctrl.downloads.delete_file(task_id)
        self.ctrl.downloads.remove(task_id)
        self.refresh()

    def _section_of(self, status: str) -> str | None:
        return next((n for n, states in SECTIONS if status in states), None)

    def refresh(self) -> None:
        for box in self.section_boxes.values():
            clear_layout(box)
        self.rows = {}
        tasks = [t for t in self.ctrl.downloads.tasks.values() if t.status != CANCELLED]
        tasks.sort(key=lambda t: t.created_at, reverse=True)
        for t in tasks:
            sec = self._section_of(t.status)
            if sec:
                row = DownloadRow(self, t)
                self.rows[t.id] = row
                self.section_boxes[sec].addWidget(row)
        for name, box in self.section_boxes.items():
            self.section_titles[name].setVisible(box.count() > 0)
        self.empty.setVisible(not self.rows)

    def on_task(self, task: DownloadTask) -> None:
        row = self.rows.get(task.id)
        if row is None or self._section_of(task.status) != self._section_of(row._state or task.status) \
                or task.status == CANCELLED:
            self.refresh()
        else:
            row.update_view()

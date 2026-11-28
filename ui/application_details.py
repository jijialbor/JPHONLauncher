"""Application details page."""
from __future__ import annotations

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QFormLayout, QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from core import app_controller as ac
from core.platform_manager import OS_LABELS
from ui import theme
from ui.components import widgets as w
from ui.components.app_card import presentation
from ui.components.page import Page, clear_layout
from ui.updates_page import notes_view


class ApplicationDetailsPage(Page):
    def __init__(self, ctrl, router, parent=None):
        super().__init__(ctrl, router, parent)
        self.app = None
        back = w.button("Back", "Ghost", "chevron-left", router.back)
        self.body.addWidget(back, 0, Qt.AlignLeft)
        self.header = QHBoxLayout()
        self.header.setSpacing(20)
        self.body.addLayout(self.header)
        self.columns = QHBoxLayout()
        self.columns.setSpacing(18)
        self.left = QVBoxLayout()
        self.left.setSpacing(16)
        self.right = QVBoxLayout()
        self.right.setSpacing(16)
        self.columns.addLayout(self.left, 3)
        self.columns.addLayout(self.right, 2)
        self.body.addLayout(self.columns)
        self.body.addStretch(1)

    def show_app(self, app_id: str) -> None:
        self.app = self.ctrl.catalog.get(app_id)
        self.refresh()
        self.scroll.verticalScrollBar().setValue(0)

    def refresh_app(self, app_id: str) -> None:
        if self.app and self.app.id == app_id:
            self.refresh()

    def refresh(self) -> None:
        app = self.app
        if not app:
            return
        ctrl = self.ctrl
        clear_layout(self.header)
        clear_layout(self.left)
        clear_layout(self.right)
        st = ctrl.state(app.id)
        inst = ctrl.installed.get(app.id)

        # header -----------------------------------------------------------------
        self.header.addWidget(w.AppIcon(ctrl.catalogs.local_asset(app.icon), 96), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        col.addWidget(w.label(app.name, "HeroTitle"))
        col.addWidget(w.label(f"{app.category}  ·  {app.raw.get('publisher', 'JPHON Software')}", "Muted"))
        pill_text, pill_kind, _, _ = presentation(ctrl, app)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(w.Pill("Desktop" if app.is_desktop else "Android", "accent"))
        row.addWidget(w.Pill(pill_text, pill_kind))
        row.addStretch(1)
        col.addLayout(row)
        col.addSpacing(6)
        col.addLayout(self._actions(app, st, inst))
        self.header.addLayout(col, 1)

        # left column -------------------------------------------------------------
        self.left.addWidget(self._panel("About", [w.label(app.description, None, wrap=True)]))
        if app.features:
            items = []
            for f in app.features:
                items.append(w.label(f"•  {f}", None, wrap=True))
            self.left.addWidget(self._panel("Features", items))
        self.left.addWidget(self._panel("Screenshots", [self._screenshots(app)]))
        notes = st.release.notes if st.release else app.raw.get("release_notes", "")
        title = f"Release notes — {st.release.name}" if st.release else "Release notes"
        self.left.addWidget(self._panel(title, [notes_view(notes or "", 320)] if (notes or st.release)
                                        else [w.label("No release has been published yet.", "Muted")]))

        # right column ------------------------------------------------------------
        info = QFormLayout()
        info.setHorizontalSpacing(18)
        info.setVerticalSpacing(9)

        def add(k, v):
            lv = w.label(v or "—", None, wrap=True)
            lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
            info.addRow(w.label(k, "Muted"), lv)
        add("Platform", "Desktop (Windows / macOS)" if app.is_desktop else "Android")
        if app.is_desktop:
            avail = ctrl.os_availability(app)
            txt = {"available": "installer published", "not_published": "no installer published yet",
                   "unknown": "checking…"}
            add("Supported OS", "\n".join(f"{OS_LABELS[k]}: {txt[v]}" for k, v in avail.items()) or "—")
        add("Latest version", st.release.version if st.release else "")
        add("Released", st.release.published_date if st.release else "")
        asset = st.asset or (st.os_assets.get("android") if app.is_android else None)
        add("Download size", w.human_size(asset.size) if asset else "")
        if app.is_desktop:
            add("Package", f"{asset.name} ({asset.arch})" if asset else "")
            add("Checksum", "SHA-256 published" if asset and asset.sha256 else ("not published" if asset else ""))
        add("Availability", st.text if app.is_desktop else self._android_availability(app, st))
        if inst:
            add("Installed version", inst.installed_version or "unknown")
            add("Location", inst.executable_path)
        gh = app.github
        if gh:
            add("Repository", f"github.com/{gh['owner']}/{gh['repo']}")
        info_w = QWidget()
        info_w.setLayout(info)
        self.right.addWidget(self._panel("Information", [info_w]))
        reqs = app.system_requirements
        if reqs:
            items = [w.label(f"{OS_LABELS.get(k, k.capitalize()) if k != 'android' else 'Android'}: {v}", None, wrap=True)
                     for k, v in reqs.items()]
            self.right.addWidget(self._panel("System requirements", items))
        self.right.addStretch(1)

    # helpers ------------------------------------------------------------------------
    def _android_availability(self, app, st) -> str:
        a = app.android
        if app.status == "coming_soon" or not (a.get("download_page") or a.get("store_url")):
            return "Coming soon"
        v = f" (version {st.release.version})" if st.release else ""
        return f"Available for Android{v}"

    def _actions(self, app, st, inst) -> QHBoxLayout:
        ctrl, r = self.ctrl, self.router
        row = QHBoxLayout()
        row.setSpacing(8)
        if app.is_android:
            a = app.android
            link = a.get("store_url") or a.get("download_page")
            if link:
                row.addWidget(w.button("Get it for Android", "Primary", "android",
                                       lambda: QDesktopServices.openUrl(QUrl(link))))
            else:
                b = w.button("Coming Soon", None, "clock")
                b.setEnabled(False)
                row.addWidget(b)
            if app.website:
                row.addWidget(w.button("Website", None, "external", lambda: QDesktopServices.openUrl(QUrl(app.website))))
            row.addStretch(1)
            return row
        status = ctrl.app_status(app)
        busy = status in (ac.S_INSTALLING, ac.S_DOWNLOADING)
        if status == ac.S_AVAILABLE:
            row.addWidget(w.button("Install", "Primary", "download", lambda: r.do_action(app.id, "install")))
        elif status == ac.S_READY:
            row.addWidget(w.button("Install Now", "Primary", "download", lambda: r.do_action(app.id, "install_now")))
        elif status in (ac.S_DOWNLOADING, ac.S_INSTALLING):
            b = w.button(presentation(ctrl, app)[0], None, "download", lambda: r.navigate("downloads"))
            row.addWidget(b)
        if inst:
            ob = w.button("Open", "Primary" if status != ac.S_UPDATE else None, "play", lambda: ctrl.open_app(app.id))
            ob.setEnabled(not busy)
            row.addWidget(ob)
            if status == ac.S_UPDATE:
                row.addWidget(w.button(f"Update to {st.version}", "Primary", "refresh", lambda: r.do_action(app.id, "update")))
            rb = w.button("Repair", None, "wrench", lambda: r.do_action(app.id, "repair"))
            rb.setEnabled(bool(st.asset) and not busy)
            rb.setToolTip("Download and run this version's installer again" if st.asset
                          else "Repair needs a published installer for this platform")
            row.addWidget(rb)
            ub = w.button("Uninstall", "Danger", "trash", lambda: r.do_action(app.id, "uninstall"))
            ub.setEnabled(not busy)
            row.addWidget(ub)
        elif status in (ac.S_NOT_PLATFORM, ac.S_NO_RELEASE, ac.S_COMING_SOON, ac.S_ERROR, ac.S_UNSUPPORTED_OS):
            b = w.button({ac.S_NOT_PLATFORM: "Not Available for This Platform"}.get(status, st.text or "Unavailable"))
            b.setEnabled(False)
            row.addWidget(b)
        if not inst and app.platform_config(ctrl.info.os):
            row.addWidget(w.button("Locate Existing…", "Ghost", "locate", lambda: r.locate(app.id)))
        if app.website:
            row.addWidget(w.button("Website", "Ghost", "external", lambda: QDesktopServices.openUrl(QUrl(app.website))))
        row.addStretch(1)
        return row

    def _panel(self, title: str, widgets: list) -> QFrame:
        f = QFrame()
        f.setObjectName("Panel")
        v = QVBoxLayout(f)
        v.setContentsMargins(20, 16, 20, 18)
        v.setSpacing(10)
        v.addWidget(w.label(title, "SectionTitle"))
        for x in widgets:
            v.addWidget(x)
        return f

    def _screenshots(self, app) -> QWidget:
        shots = [self.ctrl.catalogs.local_asset(s) for s in app.screenshots if not s.startswith("https://")]
        shots = [s for s in shots if s]
        if not shots:
            return w.label("Screenshots have not been added to the catalog yet.", "Muted")
        area = QScrollArea()
        area.setFrameShape(QScrollArea.NoFrame)
        area.setFixedHeight(210)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        h = QHBoxLayout(holder)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        for p in shots:
            lbl = QLabel()
            pm = QPixmap(str(p))
            if not pm.isNull():
                lbl.setPixmap(pm.scaledToHeight(190, Qt.SmoothTransformation))
                lbl.setStyleSheet(f"border: 1px solid {theme.current().border}; border-radius: 8px;")
                h.addWidget(lbl)
        h.addStretch(1)
        area.setWidget(holder)
        area.setWidgetResizable(True)
        return area

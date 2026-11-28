"""In-app notification center (bell menu) plus optional system-tray balloons."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from PySide6.QtCore import QObject, Signal

INFO, SUCCESS, WARNING, ERROR = "info", "success", "warning", "error"


@dataclass
class Notification:
    title: str
    message: str
    level: str = INFO
    app_id: str = ""
    time: datetime = field(default_factory=datetime.now)
    read: bool = False


class NotificationCenter(QObject):
    changed = Signal()
    posted = Signal(object)  # Notification

    def __init__(self, limit: int = 100):
        super().__init__()
        self.items: list[Notification] = []
        self.limit = limit

    def post(self, title: str, message: str, level: str = INFO, app_id: str = "") -> Notification:
        n = Notification(title, message, level, app_id)
        self.items.insert(0, n)
        del self.items[self.limit:]
        self.posted.emit(n)
        self.changed.emit()
        return n

    @property
    def unread(self) -> int:
        return sum(1 for n in self.items if not n.read)

    def mark_all_read(self) -> None:
        for n in self.items:
            n.read = True
        self.changed.emit()

    def clear(self) -> None:
        self.items.clear()
        self.changed.emit()

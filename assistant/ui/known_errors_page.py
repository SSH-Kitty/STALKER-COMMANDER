"""Known errors page: paste an error or type a word, see the known fix."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from commander_gui.i18n import tr
from commander_gui.ui.context_menu import menu_icon

from .. import known_errors
from ..findings import FIX_CONFIRMED
from . import theme
from .widgets import _caption, _dot_icon, _fix_row, _wrapped


class KnownErrorsPage(QWidget):
    """Search box and match list on the left, the chosen fix on the right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._matches: list[dict] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(8)
        self.query = QPlainTextEdit()
        self.query.setObjectName("knownQuery")
        self.query.setPlaceholderText(
            tr("Paste an error from a log, or type a word to search.")
        )
        self.query.setFixedHeight(110)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.refresh)
        self.query.textChanged.connect(self._timer.start)
        left.addWidget(self.query)
        self.count_label = _wrapped("dim")
        left.addWidget(self.count_label)
        self.results = QListWidget()
        self.results.setObjectName("logList")
        self.results.setWordWrap(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.currentRowChanged.connect(self._show_row)
        self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self._menu)
        left.addWidget(self.results, 1)
        holder = QWidget()
        holder.setLayout(left)
        holder.setFixedWidth(420)
        layout.addWidget(holder)

        card = QFrame()
        card.setObjectName("card")
        detail = QVBoxLayout(card)
        detail.setContentsMargins(18, 14, 18, 14)
        detail.setSpacing(10)
        caption = _caption(tr("What it means"))
        caption.setObjectName("meaningCaption")
        detail.addWidget(caption)
        self.title = _wrapped("panelTitle", selectable=True)
        detail.addWidget(self.title)
        self.fix_holder = QVBoxLayout()
        self.fix_holder.setContentsMargins(0, 0, 0, 0)
        detail.addLayout(self.fix_holder)
        self.meta = _wrapped("dim", selectable=True)
        detail.addWidget(self.meta)
        detail.addStretch(1)
        layout.addWidget(card, 1)
        self.refresh()

    def refresh(self) -> None:
        text = self.query.toPlainText()
        self._matches = known_errors.search(text)
        self.results.blockSignals(True)
        self.results.clear()
        for entry in self._matches:
            color = theme.token("accent" if entry["confidence"] == FIX_CONFIRMED else "warn")
            item = QListWidgetItem(_dot_icon(QColor(color)), known_errors.text(entry, "title"))
            self.results.addItem(item)
        self.results.blockSignals(False)
        if text.strip():
            self.count_label.setText(
                tr("{count} known errors match.", count=len(self._matches))
                if self._matches
                else tr("No known error matches this.")
            )
        else:
            self.count_label.setText(
                tr(
                    "{count} known errors from the GAMMA Discord.",
                    count=sum(e.get("source") != "commander" for e in self._matches),
                )
            )
        if self._matches:
            self.results.setCurrentRow(0)
        self._show_row(self.results.currentRow())

    def _menu(self, pos) -> None:
        row = self.results.indexAt(pos).row()
        if not 0 <= row < len(self._matches):
            return
        self.results.setCurrentRow(row)
        entry = self._matches[row]
        title, fix = known_errors.text(entry, "title"), known_errors.text(entry, "fix")
        copy = QGuiApplication.clipboard().setText
        menu = QMenu(self)
        menu.addAction(menu_icon("copy"), tr("Copy fix"), lambda: copy(fix))
        menu.addAction(menu_icon("copy"), tr("Copy error and fix"), lambda: copy(f"{title}\n{fix}"))
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(self.results.viewport().mapToGlobal(pos))

    def _show_row(self, row: int) -> None:
        while self.fix_holder.count():
            widget = self.fix_holder.takeAt(0).widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        if not 0 <= row < len(self._matches):
            self.title.setText(tr("Pick an error in the list to see the fix."))
            self.meta.hide()
            return
        entry = self._matches[row]
        self.title.setText(known_errors.text(entry, "title"))
        self.fix_holder.addWidget(_fix_row(entry["confidence"], known_errors.text(entry, "fix")))
        platform = known_errors.PLATFORM_LABELS.get(entry.get("platform", "any"), "Windows and Linux")
        parts = [
            tr(entry["category"]) if entry.get("category") else "",
            tr(platform),
            tr("Reported by about {count} players", count=entry["people"]) if entry.get("people") else "",
        ]
        if entry.get("first_seen") and entry.get("last_seen"):
            parts.append(tr("Reported {first} to {last}", first=entry["first_seen"], last=entry["last_seen"]))
        if "since_095" in entry:
            parts.append(
                tr("Still reported on GAMMA 0.9.5 and newer")
                if entry["since_095"]
                else tr("Not reported since GAMMA 0.9.5")
            )
        self.meta.setText("\n".join(part for part in parts if part))
        self.meta.show()


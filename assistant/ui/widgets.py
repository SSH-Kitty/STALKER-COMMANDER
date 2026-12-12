"""Reusable widgets: drop zone, Overview tiles, findings table, the two finding
panels and the Log files page."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from commander_gui.i18n import tr

from ..dump import DumpArchive, DumpError, DumpFile, human_size
from ..findings import (
    FIX_CONFIRMED,
    FIX_MAYBE,
    Finding,
    Severity,
    severity_label,
)
from . import theme
from .common import WrapGroup


class DropZone(QFrame):
    """Drag-and-drop / click-to-browse box for log-dump zip archives."""

    dropped = Signal(object)  # list[Path]
    rejected_drop = Signal(str)
    clicked_browse = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(220)
        self._hover = False
        self._pressed = False
        self._reject = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def flash_reject(self) -> None:
        """Paint a red dashed border briefly (custom paintEvent state)."""
        self._reject = True
        self._hover = False
        self.update()
        QTimer.singleShot(700, self._clear_reject)

    def _clear_reject(self) -> None:
        self._reject = False
        self.update()

    # --- drag & drop -----------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if not mime.hasUrls():
            event.ignore()
            return
        # Accept any file drag so dropEvent always fires and wrong-file drops
        # can give feedback; only zip drags get the green hover highlight.
        event.acceptProposedAction()
        self._hover = bool(_zip_paths(mime))
        self.update()

    def dragLeaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._hover = False
        paths = _zip_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.dropped.emit(paths)
            return
        event.acceptProposedAction()
        self.flash_reject()
        self.rejected_drop.emit(tr("Only .zip archives can be analyzed."))

    # --- click handling ----------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            was_pressed = self._pressed
            self._pressed = False
            event.accept()
            # Only treat as a click when the press started here too, so a
            # drag-release from elsewhere cannot trigger the dialog.
            if was_pressed:
                self.clicked_browse.emit()
            return
        super().mouseReleaseEvent(event)

    # --- painting ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = 12.0
        rect = self.rect().adjusted(1, 1, -2, -2)

        # Card body (solid fill like COMMANDER's #card panels).
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            QColor(
                "#2d1a18"
                if self._reject
                    else theme.token("CARD")
                if not self._hover
                else "#22301f"
            )
        )
        painter.drawRoundedRect(rect, radius, radius)

        # Dashed border: red on reject-flash, accent on hover, quiet otherwise.
        if self._reject:
            pen_color = theme.token("RED")
        elif self._hover:
            pen_color = theme.token("ACCENT")
        else:
            pen_color = theme.token("BORDER")
        pen = QPen(QColor(pen_color), 2, Qt.PenStyle.DashLine)
        pen.setDashPattern([5, 4])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(5, 5, -5, -5), radius - 3, radius - 3)

        if self._reject:
            title_color = theme.token("RED")
        elif self._hover:
            title_color = theme.token("ACCENT")
        else:
            title_color = theme.token("TEXT")
        sub_color = theme.token("DIM")

        third = max(1, rect.height() // 3)

        # Drawn down-arrow icon in the upper zone.
        cx = rect.center().x()
        arrow_top = rect.top() + int(third * 0.55)
        arrow_size = 13
        icon_color = QColor(theme.token("ACCENT")) if self._hover else QColor(theme.token("DIM"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(icon_color)
        from PySide6.QtCore import QPointF

        painter.drawPolygon(
            [
                QPointF(cx - arrow_size, arrow_top),
                QPointF(cx + arrow_size, arrow_top),
                QPointF(cx, arrow_top + int(arrow_size * 1.2)),
            ]
        )

        # Title in the middle zone.
        painter.setPen(QColor(title_color))
        font = painter.font()
        font.setPointSize(15)
        font.setBold(True)
        painter.setFont(font)
        title_rect = rect.adjusted(24, third, -24, -(third - 10))
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
            tr("Drop a COMMANDER log dump ZIP here"),
        )

        # Subtitle in the lower zone.
        painter.setPen(QColor(sub_color))
        small = painter.font()
        small.setBold(False)
        small.setPointSize(11)
        painter.setFont(small)
        sub_rect = rect.adjusted(24, 2 * third - 8, -24, -14)
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            tr("or click to browse. Every log inside is analyzed automatically"),
        )


def _zip_paths(mime: QMimeData) -> list[Path]:
    if not mime.hasUrls():
        return []
    paths: list[Path] = []
    for url in mime.urls():
        local = url.toLocalFile()
        if local and local.lower().endswith(".zip"):
            candidate = Path(local)
            if candidate.is_file():
                paths.append(candidate)
    return paths


#: Value of the ``sev`` style property and the theme token painting it.
_SEVERITY_KEYS = {
    Severity.FATAL: "fatal",
    Severity.ERROR: "error",
    Severity.WARNING: "warning",
    Severity.INFO: "info",
    Severity.OK: "ok",
}
_SEVERITY_TOKEN = {
    Severity.FATAL: "danger",
    Severity.ERROR: "danger",
    Severity.WARNING: "warn",
    Severity.INFO: "dim",
    Severity.OK: "accent",
}

#: Fix labels: English identities, shown through tr().
FIX_LABELS = {
    FIX_CONFIRMED: "Confirmed fix",
    FIX_MAYBE: "May not fix it",
    "suggested": "Suggested fix",
}


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def severity_color(severity: Severity) -> QColor:
    return QColor(theme.token(_SEVERITY_TOKEN[severity]))


def _dot_icon(color: QColor) -> QIcon:
    pixmap = QPixmap(10, 10)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(1, 1, 8, 8)
    painter.end()
    icon = QIcon(pixmap)
    icon.addPixmap(pixmap, QIcon.Mode.Selected)  # no selection tint
    return icon


def _display_title(finding: Finding) -> str:
    return finding.title.removesuffix(".")


def _location(finding: Finding) -> str:
    where = finding.where_label or finding.arcname
    if finding.line_no is not None:
        where += ", " + tr("line {number}", number=finding.line_no)
    return where


class StatTile(QFrame):
    """One count on the Overview row (Crashes, Problems to fix, ...)."""

    def __init__(self, caption: str, sev: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("statTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(0)
        self.value = QLabel("0")
        self.value.setObjectName("statValue")
        self.value.setProperty("sev", sev)
        layout.addWidget(self.value)
        self._sev = sev
        self.caption = QLabel(caption)
        self.caption.setObjectName("statCaption")
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setWordWrap(True)  # long translations at large font sizes
        layout.addWidget(self.caption)

    def set_count(self, count: int) -> None:
        """Show *count*; a zero stays grey so only real problems stand out."""
        self.value.setText(str(count))
        self.value.setProperty("sev", self._sev if count else "")
        _repolish(self.value)


class FindingTable(QTableWidget):
    """Every finding as a row: status, what we found, area, where."""

    selected = Signal(object)  # Finding | None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(0, 4, parent)
        self.setObjectName("findingTable")
        self.setHorizontalHeaderLabels(
            [tr("Status"), tr("What we found"), tr("Area"), tr("Where")]
        )
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(3, 240)
        self.verticalHeader().setDefaultSectionSize(34)
        self._findings: list[Finding] = []
        self.currentCellChanged.connect(lambda row, *_: self._emit(row))

    def set_findings(self, findings: list[Finding]) -> None:
        self._findings = findings
        self.blockSignals(True)
        self.setRowCount(len(findings))
        for row, finding in enumerate(findings):
            where = _location(finding)
            if finding.count > 1:
                where += " · " + tr("happened {count} times", count=finding.count)
            texts = (
                severity_label(finding.severity),
                _display_title(finding),
                tr(finding.category),
                where,
            )
            for column, text in enumerate(texts):
                item = QTableWidgetItem(text)
                item.setToolTip(text if column else "")
                self.setItem(row, column, item)
        self.recolor()
        self.blockSignals(False)
        if findings:
            self.selectRow(0)
        self._emit(self.currentRow())

    def recolor(self) -> None:
        """Paint the status column and quiet rows from the active theme."""
        dim = QColor(theme.token("dim"))
        bold = QFont(self.font())
        bold.setBold(True)
        for row, finding in enumerate(self._findings):
            status = self.item(row, 0)
            color = severity_color(finding.severity)
            status.setForeground(color)
            status.setIcon(_dot_icon(color))
            status.setFont(bold)
            quiet = finding.severity < Severity.WARNING
            for column in (1, 2, 3):
                item = self.item(row, column)
                if column > 1 or quiet:
                    item.setForeground(dim)

    def set_filter(self, needle: str) -> None:
        needle = needle.strip().lower()
        first_visible = -1
        for row, finding in enumerate(self._findings):
            haystack = (
                f"{finding.title} {finding.detail} {tr(finding.category)} "
                f"{finding.arcname} {finding.where_label}"
            ).lower()
            hidden = bool(needle) and needle not in haystack
            self.setRowHidden(row, hidden)
            if not hidden and first_visible < 0:
                first_visible = row
        if self.currentRow() < 0 or self.isRowHidden(self.currentRow()):
            if first_visible >= 0:
                self.selectRow(first_visible)
            else:
                self.clearSelection()
                self.selected.emit(None)

    def _emit(self, row: int) -> None:
        if 0 <= row < len(self._findings) and not self.isRowHidden(row):
            self.selected.emit(self._findings[row])
        else:
            self.selected.emit(None)


class MeaningPanel(QFrame):
    """Left panel: the finding in plain language and how to fix it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("panelScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("panelBody")
        scroll.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)
        caption = _caption(tr("What it means"))
        caption.setObjectName("meaningCaption")
        layout.addWidget(caption)
        self.title_label = _wrapped("panelTitle", selectable=True)
        layout.addWidget(self.title_label)
        self.detail_label = _wrapped(selectable=True)
        layout.addWidget(self.detail_label)
        self.fixes = QVBoxLayout()
        self.fixes.setContentsMargins(0, 2, 0, 0)
        self.fixes.setSpacing(8)
        layout.addLayout(self.fixes)
        self.where_label = _wrapped("dim", selectable=True)
        layout.addWidget(self.where_label)
        layout.addStretch(1)
        self.set_finding(None)

    def set_finding(self, finding: Finding | None) -> None:
        while self.fixes.count():
            widget = self.fixes.takeAt(0).widget()
            if widget is not None:
                # Unparent now: deleteLater alone leaves it painted until
                # the event loop runs.
                widget.setParent(None)
                widget.deleteLater()
        if finding is None:
            self.title_label.setText(
                tr("Pick an item in the list to see what it means and how to fix it.")
            )
            self.detail_label.hide()
            self.where_label.hide()
            return
        self.title_label.setText(_display_title(finding))
        self.detail_label.setText(finding.detail or tr("No further explanation available."))
        self.detail_label.show()
        actionable = finding.severity >= Severity.WARNING
        rows = [(fix.confidence, fix.text) for fix in finding.fixes]
        if finding.suggestion:
            rows.append(("suggested" if actionable else "", finding.suggestion))
        for kind, text in rows:
            self.fixes.addWidget(_fix_row(kind, text))
        where = _location(finding)
        if finding.count > 1:
            where += ", " + tr("seen {count} times", count=finding.count)
        self.where_label.setText(
            where + "\n" + tr("File in the dump: {name}", name=finding.arcname)
        )
        self.where_label.show()


def _fix_row(kind: str, text: str) -> QWidget:
    row = QWidget()
    row.setObjectName("fixRow")
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    if kind:
        badge = QLabel(tr(FIX_LABELS[kind]).upper())
        badge.setObjectName("fixBadge")
        badge.setProperty("kind", kind)
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
    layout.addWidget(_wrapped(selectable=True, text=text), 1)
    return row


class ErrorPanel(QFrame):
    """Right panel: the log lines exactly as written, for bug reports."""

    open_in_log = Signal(str, int)  # arcname, line number (0 = top)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self._finding: Finding | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(_caption(tr("Actual error")))
        buttons = QWidget()
        buttons.setObjectName("quickActions")
        button_row = QHBoxLayout(buttons)
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(8)
        button_row.addStretch(1)
        self.tech_toggle = QPushButton(tr("Show technical details"))
        self.tech_toggle.setObjectName("smallButton")
        self.tech_toggle.setCheckable(True)
        self.tech_toggle.toggled.connect(self._show_text)
        button_row.addWidget(self.tech_toggle)
        self.log_button = QPushButton(tr("Open in log file"))
        self.log_button.setObjectName("smallButton")
        self.log_button.clicked.connect(self._open_log)
        button_row.addWidget(self.log_button)
        self.copy_button = QPushButton(tr("Copy for bug report"))
        self.copy_button.setObjectName("smallButton")
        self.copy_button.setToolTip(
            tr(
                "Copy this finding and its log lines to the clipboard "
                "(personal paths and tokens are removed)"
            )
        )
        self.copy_button.clicked.connect(self._copy)
        button_row.addWidget(self.copy_button)
        layout.addLayout(header)
        spill = QHBoxLayout()
        layout.addLayout(spill)
        # Buttons go under the caption when the panel is too narrow for one row.
        self._buttons_wrap = WrapGroup(self, header, spill, buttons)
        self.view = _code_view("errorView")
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        layout.addWidget(self.view, 1)
        self.set_finding(None)

    def set_finding(self, finding: Finding | None) -> None:
        self._finding = finding
        has = finding is not None
        both = has and bool(finding.excerpt) and bool(finding.technical)
        self.tech_toggle.setVisible(both)
        self.tech_toggle.setChecked(False)
        self.log_button.setVisible(has)
        self.copy_button.setVisible(has)
        self._show_text(False)

    def _show_text(self, technical: bool) -> None:
        self.tech_toggle.setText(
            tr("Hide technical details") if technical else tr("Show technical details")
        )
        finding = self._finding
        if finding is None:
            self.view.setPlainText("")
            return
        text = finding.technical if technical else (finding.excerpt or finding.technical)
        self.view.setPlainText(text or tr("No log lines were saved for this item."))

    def _open_log(self) -> None:
        if self._finding is not None:
            self.open_in_log.emit(self._finding.arcname, self._finding.line_no or 0)

    def _copy(self) -> None:
        # Route through the same redaction the export path uses - a
        # one-click "copy this and paste it into a bug report" action must
        # not be the one place secrets slip out unfiltered.
        from PySide6.QtGui import QGuiApplication

        from ..report import _redact

        finding = self._finding
        if finding is None:
            return
        text = "\n".join(
            part
            for part in (
                f"[{severity_label(finding.severity)}] {finding.title}",
                f"{finding.arcname}"
                + (
                    " " + tr("line {number}", number=finding.line_no)
                    if finding.line_no is not None
                    else ""
                ),
                finding.excerpt or finding.technical,
            )
            if part
        )
        QGuiApplication.clipboard().setText(_redact(text))
        self.copy_button.setText(tr("Copied"))
        QTimer.singleShot(1500, lambda: self.copy_button.setText(tr("Copy for bug report")))


class LogFilesPage(QWidget):
    """Every text log in the dump; open one to read it whole."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dump: DumpArchive | None = None
        self._findings: list[Finding] = []
        self._entries: list[DumpFile] = []
        self._skipped = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        self.file_list = QListWidget()
        self.file_list.setObjectName("logList")
        self.file_list.setFixedWidth(320)
        self.file_list.currentRowChanged.connect(self._show_row)
        layout.addWidget(self.file_list)
        right = QFrame()
        right.setObjectName("card")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 10, 14, 14)
        right_layout.setSpacing(8)
        self.header = QLabel()
        self.header.setObjectName("dim")
        self.header.setTextFormat(Qt.TextFormat.PlainText)
        right_layout.addWidget(self.header)
        self.view = _code_view("logView")
        self.view.cursorPositionChanged.connect(self._update_header)
        right_layout.addWidget(self.view, 1)
        layout.addWidget(right, 1)

    def set_dump(self, dump: DumpArchive, findings: list[Finding]) -> None:
        self._dump = dump
        self._findings = findings
        self._entries = [entry for entry in dump.files if entry.is_text]
        counts: dict[str, int] = {}
        for finding in findings:
            if finding.severity >= Severity.WARNING:
                counts[finding.arcname] = counts.get(finding.arcname, 0) + 1
        self.file_list.blockSignals(True)
        self.file_list.clear()
        for entry in self._entries:
            count = counts.get(entry.arcname)
            label = f"{entry.arcname}  ({count})" if count else entry.arcname
            item = QListWidgetItem(label)
            item.setToolTip(f"{entry.arcname} · {human_size(entry.size)}")
            self.file_list.addItem(item)
        self.file_list.blockSignals(False)
        self.view.setPlainText("")
        self.header.setText(tr("Pick a log file to read it."))

    def show_file(self, arcname: str, line_no: int = 0) -> None:
        for row, entry in enumerate(self._entries):
            if entry.arcname == arcname:
                self.file_list.setCurrentRow(row)
                self._goto_line(line_no)
                return

    def _show_row(self, row: int) -> None:
        if self._dump is None or not 0 <= row < len(self._entries):
            return
        entry = self._entries[row]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            text, self._skipped = self._dump.read_text(entry)
        except DumpError as exc:
            text, self._skipped = str(exc), 0
        finally:
            QApplication.restoreOverrideCursor()
        self.view.setPlainText(text)
        self._highlight(entry.arcname)
        self._goto_line(0)

    def _highlight(self, arcname: str) -> None:
        selections = []
        for finding in self._findings:
            if finding.arcname != arcname or finding.line_no is None:
                continue
            block = self.view.document().findBlockByNumber(finding.line_no - 1 - self._skipped)
            if not block.isValid():
                continue
            selection = QTextEdit.ExtraSelection()
            color = severity_color(finding.severity)
            color.setAlpha(60)
            selection.format.setBackground(color)
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selection.cursor = QTextCursor(block)
            selections.append(selection)
        self.view.setExtraSelections(selections)

    def _goto_line(self, line_no: int) -> None:
        block = self.view.document().findBlockByNumber(max(0, line_no - 1 - self._skipped))
        cursor = QTextCursor(block)
        self.view.setTextCursor(cursor)
        self.view.centerCursor()
        self._update_header()

    def _update_header(self) -> None:
        row = self.file_list.currentRow()
        if not 0 <= row < len(self._entries):
            return
        line = self.view.textCursor().blockNumber() + 1 + self._skipped
        text = f"{self._entries[row].arcname}  ·  " + tr("line {number}", number=line)
        if self._skipped:
            text += "  ·  " + tr("Big file: only its last part is shown.")
        self.header.setText(text)


def _wrapped(name: str = "", selectable: bool = False, text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if name:
        label.setObjectName(name)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _caption(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("caption")
    return label


def _code_view(name: str) -> QPlainTextEdit:
    view = QPlainTextEdit()
    view.setObjectName(name)
    view.setReadOnly(True)
    view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    return view


def fill_recent_list(widget, dumps: Iterable[Path]) -> None:
    """Populate a QListWidget with human-friendly recent dump entries."""
    from datetime import datetime

    widget.clear()
    for path in dumps:
        try:
            stamp = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
            when = stamp.strftime("%Y-%m-%d %H:%M")
        except OSError:
            when = tr("unknown date")
        item_text = f"{path.name}   ({when})"
        widget.addItem(item_text)
        item = widget.item(widget.count() - 1)
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        item.setToolTip(str(path))

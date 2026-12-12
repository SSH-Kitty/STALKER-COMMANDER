"""Desktop-environment helpers shared by the Assistant UI."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QSizePolicy, QWidget

#: File managers tried (in order) before falling back to xdg-open.
_OPENERS = ("nautilus", "nemo", "thunar", "pcmanfm")


def open_in_file_manager(path: str | Path) -> bool:
    """Open *path* in the user's file manager.

    Tries the KDE/Plasma default (dolphin), then common GTK managers,
    ``xdg-open``, and finally Windows Explorer for WSL setups. Returns
    True when something was launched successfully.
    """
    target = str(Path(path))
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    commands: list[list[str]] = []

    dolphin = shutil.which("dolphin")
    if dolphin and ("kde" in desktop or "plasma" in desktop):
        commands.append([dolphin, "--new-window", target])
    for opener in _OPENERS:
        exe = shutil.which(opener)
        if exe:
            commands.append([exe, target])
    xdg_open = shutil.which("xdg-open")
    if xdg_open:
        commands.append([xdg_open, target])

    explorer = shutil.which("explorer.exe")
    if explorer:
        converted = target.replace("/", "\\")
        wslpath = shutil.which("wslpath")
        if wslpath:
            try:
                result = subprocess.run(
                    [wslpath, "-w", target],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                converted = (
                    result.stdout.strip() if result.returncode == 0 else ""
                )
            except (OSError, subprocess.TimeoutExpired):
                converted = ""
        if converted:
            commands.append([explorer, converted])

    for command in commands:
        try:
            subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            continue
    return False


class WrapGroup(QObject):
    """Keeps *group* at the end of *row* while it fits; when the host gets too
    narrow it moves to its own row below (*spill*), and back once there is room.

    In *row* the group doesn't count toward the host's minimum width (Ignored
    size policy), so large font sizes or long translations can't push the
    window wider than the screen. Its layout should start with a stretch so
    free space goes left of the buttons.
    """

    def __init__(
        self, host: QWidget, row: QBoxLayout, spill: QHBoxLayout, group: QWidget, gap: int = 0
    ) -> None:
        super().__init__(host)
        self._host, self._row, self._spill, self._group, self._gap = host, row, spill, group, gap
        self._filler = None  # stretch that keeps the row's other items packed left while spilled
        self._place(in_row=True)
        host.installEventFilter(self)
        group.installEventFilter(self)  # squeezed by its row neighbours (tabs shown) without a host resize

    def _place(self, in_row: bool) -> None:
        """Ignored width in the row; real width (and the gap above) on its own row.
        The gap is only set while spilled: an empty row with a margin still adds height."""
        (self._spill if in_row else self._row).removeWidget(self._group)
        if in_row:
            if self._filler is not None:
                self._row.removeItem(self._filler)
                self._filler = None
            self._row.addWidget(self._group, 1)
        else:
            self._spill.addWidget(self._group)
            self._row.addStretch(1)
            self._filler = self._row.itemAt(self._row.count() - 1)
        self._spill.setContentsMargins(0, 0 if in_row else self._gap, 0, 0)
        horizontal = QSizePolicy.Policy.Ignored if in_row else QSizePolicy.Policy.Preferred
        self._group.setSizePolicy(horizontal, QSizePolicy.Policy.Preferred)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize and watched in (self._host, self._group):
            # The group's new width is only known once the layouts have run,
            # which happens after a host resize: measuring now reads the old one.
            QTimer.singleShot(0, self, self.fit)
        return False

    def fit(self) -> None:
        wanted = self._group.minimumSizeHint().width()
        if self._row.indexOf(self._group) >= 0:
            if self._group.width() < wanted:
                self._place(in_row=False)
            return
        room = self._spill.contentsRect().width() or self._host.width()
        # sizeHint, not minimumSize: the row's neighbours take their preferred
        # width first, so the group must fit next to that or it would bounce back.
        if self._row.sizeHint().width() + self._row.spacing() + wanted <= room:
            self._place(in_row=True)

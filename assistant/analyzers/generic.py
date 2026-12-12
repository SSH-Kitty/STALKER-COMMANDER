"""Generic scanners applied to every text file (tracebacks, segfaults)."""

from __future__ import annotations

import re

from commander_gui.i18n import tr

from ..findings import (
    CATEGORY_COMMANDER,
    CATEGORY_LAUNCHER,
    CATEGORY_SYSTEM,
    Finding,
    Severity,
)
from .common import FindingFactory, excerpt

_TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):")
_LAST_ERROR_RE = re.compile(r"^([\w.]+(?:Error|Exception|Interrupt)):?\s*(.*)$")
_SEGFAULT_RE = re.compile(
    r"\bsegmentation fault\b|\b(?:aborted|bus error|illegal instruction|"
    r"floating point exception)\s*\(\s*core dumped\s*\)",
    re.IGNORECASE,
)
_INDENTED_RE = re.compile(r"^\s+")
#: A frame in COMMANDER's own code: source checkout, AppImage, Windows build.
COMMANDER_FRAME_RE = re.compile(
    r'File "(?:[^"]*[/\\])?((?:commander_gui|Steamdeck|assistant)[/\\][^"]+)", line (\d+)'
)
_MISSING_MODULE_RE = re.compile(r"^ModuleNotFoundError: No module named '([\w.]+)'")


def scan_generic(arcname: str, where: str, lines: list[str]) -> list[Finding]:
    """Detect Python tracebacks and segmentation faults in any file."""
    factory = FindingFactory(arcname, where)
    findings: list[Finding] = []
    for index, line in enumerate(lines):
        if _TRACEBACK_RE.search(line):
            findings.append(_traceback_finding(factory, lines, index))
        # crash.log's "Fatal Python error: Segmentation fault" is COMMANDER
        # itself; commander_log.analyze_crash_log reports it.
        elif _SEGFAULT_RE.search(line) and not line.startswith("Fatal Python error"):
            findings.append(
                factory.make(
                    Severity.FATAL,
                    CATEGORY_LAUNCHER,
                    tr("A process encountered a segmentation fault and stopped."),
                    index + 1,
                    detail=line.strip()[:180],
                    suggestion=tr(
                        "Segmentation faults often come from the game or a Wine "
                        "component. Check surrounding lines for the failing "
                        "module, and try Verify Integrity plus a Proton-GE "
                        "runner."
                    ),
                    excerpt_text=excerpt(lines, index),
                )
            )
    return findings


def _traceback_finding(
    factory: FindingFactory,
    lines: list[str],
    start: int,
) -> Finding:
    collected = [lines[start]]
    last_error_line = ""
    for offset in range(start + 1, min(start + 60, len(lines))):
        raw = lines[offset]
        error_match = _LAST_ERROR_RE.match(raw.strip())
        if error_match:
            last_error_line = raw.strip()
            collected.append(raw.rstrip())
            continue
        if _INDENTED_RE.match(raw) or not raw.strip():
            if raw.strip() or (collected and _INDENTED_RE.match(collected[-1])):
                collected.append(raw.rstrip())
                continue
            break
        break
    summary = (
        f"{last_error_line[:150]}"
        if last_error_line
        else tr("An unhandled Python error occurred.")
    )
    technical = "\n".join(f"[line {start + i + 1}] {text}" for i, text in enumerate(collected))
    excerpt_text = excerpt(lines, start, before=0, after=min(len(collected), 12))
    frames = [m for text in collected if (m := COMMANDER_FRAME_RE.search(text))]
    if frames:
        return _commander_traceback(
            factory, start, last_error_line, summary, frames[-1], excerpt_text, technical
        )
    return factory.make(
        Severity.ERROR,
        CATEGORY_SYSTEM,
        tr("A tool crashed with a Python error: {summary}", summary=summary),
        start + 1,
        detail=tr(
            "A component written in Python raised an unhandled exception. "
            "The last line identifies the reported problem; the frames above show how it "
            "was reached."
        ),
        suggestion=tr(
            "Include this traceback if you report the issue. Restarting the "
            "tool often clears one-off failures."
        ),
        excerpt_text=excerpt_text,
        dedup_key=last_error_line or None,
        technical=technical,
    )


def _commander_traceback(
    factory: FindingFactory,
    start: int,
    last_error_line: str,
    summary: str,
    frame: re.Match[str],
    excerpt_text: str,
    technical: str,
) -> Finding:
    """A traceback through COMMANDER's own code: a COMMANDER bug, not GAMMA's."""
    place = f"{frame[1].replace(chr(92), '/')}, line {frame[2]}"
    if last_error_line.startswith("KeyboardInterrupt"):
        severity, title = Severity.INFO, tr("COMMANDER was stopped with Ctrl+C in a terminal.")
        detail = tr("Someone pressed Ctrl+C in the terminal COMMANDER ran from. This is not a bug.")
        suggestion = tr("Nothing to fix.")
    elif missing := _MISSING_MODULE_RE.match(last_error_line):
        severity = Severity.ERROR
        title = tr("COMMANDER is missing a Python part: {module}", module=missing[1])
        detail = tr(
            "COMMANDER could not load a Python module it needs. This happens when "
            "COMMANDER runs from source with an incomplete Python setup."
        )
        suggestion = tr(
            "Use the COMMANDER release download (AppImage or Windows build). When "
            "running from source, reinstall the requirements inside its .venv."
        )
    else:
        severity = Severity.ERROR
        title = tr("COMMANDER hit a bug in its own code: {summary}", summary=summary)
        detail = tr(
            "This error happened inside COMMANDER, not in GAMMA, the game or Wine. "
            "It happened in {place}.",
            place=place,
        )
        suggestion = tr(
            "Update COMMANDER to the newest version, as this bug may already be fixed. "
            "If it keeps happening, report it on COMMANDER's GitHub page with this log dump."
        )
    return factory.make(
        severity,
        CATEGORY_COMMANDER,
        title,
        start + 1,
        detail=detail,
        suggestion=suggestion,
        excerpt_text=excerpt_text,
        dedup_key=last_error_line or None,
        technical=technical,
    )

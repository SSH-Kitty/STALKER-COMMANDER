"""Analyzer registry: routes archive entries to the right rule engine."""

from __future__ import annotations

import re
from collections.abc import Callable

from commander_gui.i18n import tr

from .. import known_errors
from ..dump import SOURCE_LABELS, DumpArchive, DumpFile
from ..findings import Finding, collapse_findings, sort_findings
from . import (
    cli_log,
    commander_log,
    generic,
    launcher_log,
    mo2,
    windows_crashes,
    winetricks_vcredist,
    xray,
)

Analyzer = Callable[[str, str, list[str]], list[Finding]]

_ROUTES: list[tuple[re.Pattern[str], Analyzer]] = [
    (re.compile(r"xray[^/]*\.log$", re.IGNORECASE), xray.analyze_xray),
    (re.compile(r"stalker-gamma-cli\d*\.log$", re.IGNORECASE), cli_log.analyze_cli),
    (re.compile(r"(^|/)launcher\.log$", re.IGNORECASE), launcher_log.analyze_launcher),
    (re.compile(r"(^|/)commander\.log(\.\d+)?$", re.IGNORECASE), commander_log.analyze_commander_log),
    (re.compile(r"(^|/)crash\.log$", re.IGNORECASE), commander_log.analyze_crash_log),
    (re.compile(r"mo_interface\.log$", re.IGNORECASE), mo2.analyze_mo2_interface),
    (re.compile(r"usvfs[^/]*\.log$", re.IGNORECASE), mo2.analyze_usvfs),
    (re.compile(r"winetricks\.log$", re.IGNORECASE), winetricks_vcredist.analyze_winetricks),
    (re.compile(r"^windows/crash-reports\.txt$", re.IGNORECASE), windows_crashes.analyze_windows_crashes),
    (
        re.compile(r"(dd_)?vcre?dist.*\.log$", re.IGNORECASE),
        winetricks_vcredist.analyze_vcredist,
    ),
]


def run_analysis(dump: DumpArchive, partial: bool = False) -> list[Finding]:
    """Analyze every text entry in *dump* and return sorted, merged findings.

    In ``partial`` mode (archives that do not look like a COMMANDER dump)
    only the generic scanners run.
    """
    findings: list[Finding] = []
    names = {entry.arcname for entry in dump.files}
    for entry in dump.files:
        if not entry.is_text:
            continue
        # diagnostics.txt ends with copies of launcher.log and commander.log:
        # scanned again, every traceback in them was listed twice.
        if entry.arcname == "report/diagnostics.txt" and "commander/commander.log" in names:
            continue
        where_label = _where_label(entry)
        # Split once per file and shared by both scans; released when the
        # loop moves on (DumpFile keeps only the text).
        lines = entry.lines
        if not partial:
            for pattern, analyzer in _ROUTES:
                if pattern.search(entry.arcname):
                    findings.extend(analyzer(entry.arcname, where_label, lines))
                    break
        findings.extend(generic.scan_generic(entry.arcname, where_label, lines))
    merged = collapse_findings(findings)
    known_errors.attach_fixes(merged, dump_platform(dump))
    return sort_findings(merged)


def dump_platform(dump: DumpArchive) -> str:
    """``linux`` for a dump with a Wine prefix, ``windows`` for Windows crash
    reports, empty when the dump doesn't say."""
    sources = {entry.source for entry in dump.files}
    if "wine-prefix" in sources:
        return "linux"
    if "windows" in sources:
        return "windows"
    return ""


def scanned_files(dump: DumpArchive) -> tuple[list[str], list[str]]:
    """(text files analyzed, binary files skipped) for display and export."""
    text = [f.arcname for f in dump.files if f.is_text]
    binary = [f.arcname for f in dump.files if not f.is_text]
    return text, binary


_CLI_DATE_RE = re.compile(r"cli(\d{4})(\d{2})(\d{2})\.log$")
_USVFS_DATE_RE = re.compile(r"^usvfs-(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})")


def _where_label(entry: DumpFile) -> str:
    """Plain-language name for a log file; the raw path stays in ``arcname``."""
    name = entry.arcname.rsplit("/", 1)[-1].lower()
    if match := _CLI_DATE_RE.search(name):
        return tr("Installer log ({date})", date=f"{match[1]}-{match[2]}-{match[3]}")
    if match := _USVFS_DATE_RE.match(name):
        return tr(
            "MO2 virtual file system log ({date})", date=f"{match[1]} {match[2]}:{match[3]}"
        )
    if name == "launcher.log":
        return tr("Game launcher log")
    if name.startswith("xray") and name.endswith(".log"):
        return tr("Game engine log")
    if name == "mo_interface.log":
        return tr("Mod Organizer log")
    if entry.arcname.lower() == "windows/crash-reports.txt":
        return tr("Windows crash list")
    if name == "winetricks.log":
        return tr("Wine prefix runtime list")
    if "vcredist" in name or "vcdist" in name:
        return tr("Visual C++ installer log")
    group = tr(SOURCE_LABELS.get(entry.source, entry.source))
    return f"{group} · {entry.short_name}"

"""Analyzers for COMMANDER's own logs: commander.log and crash.log.

Python tracebacks in either are reported by ``generic.scan_generic``.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from commander_gui.applog import CRASH_RUN_MARK
from commander_gui.i18n import tr

from ..findings import CATEGORY_COMMANDER, Finding, FindingCollector, Severity
from .common import FindingFactory, excerpt, finish_collected
from .generic import COMMANDER_FRAME_RE

_UNCLEAN_RE = re.compile(r"\bprevious run ended without a clean shutdown\b")
#: commander_gui.network: "network: <host><path> failed: <reason>".
_NETWORK_RE = re.compile(r"\bnetwork: ([^/\s]+)(\S*) failed: (.+)$")
_FATAL_RE = re.compile(r"^Fatal Python error: (.+)$")
_RUN_RE = re.compile(re.escape(CRASH_RUN_MARK) + r"(\d{4}-\d\d-\d\d \d\d:\d\d)")
#: A crash this close to COMMANDER's last start still counts as a crash.
_RECENT = timedelta(days=7)


def analyze_commander_log(arcname: str, where: str, lines: list[str]) -> list[Finding]:
    """Unclean shutdowns and failed internet requests in commander.log."""
    factory = FindingFactory(arcname, where)
    findings = FindingCollector()
    for index, line in enumerate(lines):
        if _UNCLEAN_RE.search(line):
            findings.append(
                factory.make(
                    Severity.INFO,
                    CATEGORY_COMMANDER,
                    tr("COMMANDER did not close normally the time before."),
                    index + 1,
                    detail=tr(
                        "COMMANDER was closed by the system, killed or crashed "
                        "instead of being closed from its window."
                    ),
                    suggestion=tr(
                        "Nothing to fix when you closed it yourself. If COMMANDER "
                        "crashed, the crash is listed separately."
                    ),
                    excerpt_text=excerpt(lines, index),
                )
            )
        elif (match := _NETWORK_RE.search(line)) and match[3].startswith("HTTP 404"):
            # The site answered: the file isn't there (e.g. not uploaded with
            # a release), so the player's connection is fine.
            host, path, reason = match.groups()
            findings.append(
                factory.make(
                    Severity.WARNING,
                    CATEGORY_COMMANDER,
                    tr(
                        "COMMANDER could not find {file} on {host}.",
                        file=path.rsplit("/", 1)[-1] or path,
                        host=host,
                    ),
                    index + 1,
                    detail=tr(
                        "The site answered, so the internet connection works, but this "
                        "file is not there. Most often a file is missing from a "
                        "COMMANDER release."
                    ),
                    suggestion=tr(
                        "Nothing to fix on this computer. Update COMMANDER, and if it "
                        "keeps happening, report it on COMMANDER's GitHub page."
                    ),
                    excerpt_text=excerpt(lines, index),
                    technical=f"{host}{path}: {reason.strip()}"[:300],
                )
            )
        elif match := _NETWORK_RE.search(line):
            host, path, reason = match.groups()
            findings.append(
                factory.make(
                    Severity.WARNING,
                    CATEGORY_COMMANDER,
                    tr("COMMANDER could not reach {host}.", host=host),
                    index + 1,
                    detail=tr(
                        "Update checks, news or downloads from this site failed. "
                        "Reason: {reason}",
                        reason=reason.strip()[:160],
                    ),
                    suggestion=tr(
                        "Check the internet connection, VPN and firewall. When it "
                        "only happened once, the site was probably busy for a moment."
                    ),
                    excerpt_text=excerpt(lines, index),
                    technical=f"{host}{path}: {reason.strip()}"[:300],
                )
            )
    return finish_collected(factory, findings)


def analyze_crash_log(arcname: str, where: str, lines: list[str]) -> list[Finding]:
    """Hard crashes of COMMANDER itself (Python faulthandler output).

    crash.log is appended to across runs. Since COMMANDER dates every run in
    it, only a crash within a week of the last start counts as a crash; an
    older or undated one (written before the dates) is a note, or it would
    show as a fresh crash in every dump after it.
    """
    factory = FindingFactory(arcname, where)
    findings: list[Finding] = []
    runs = [(i, m[1]) for i, line in enumerate(lines) if (m := _RUN_RE.match(line))]
    newest = _when(runs[-1][1]) if runs else None
    for index, line in enumerate(lines):
        fatal = _FATAL_RE.match(line.strip())
        if not fatal:
            continue
        reason = fatal[1].strip()[:80]
        started = next((date for i, date in reversed(runs) if i < index), None)
        when = _when(started) if started else None
        if newest is not None and (when is None or newest - when > _RECENT):
            findings.append(
                factory.make(
                    Severity.INFO,
                    CATEGORY_COMMANDER,
                    tr("An older COMMANDER crash from {date} is still in crash.log.", date=started)
                    if started
                    else tr("An older COMMANDER crash with no date is still in crash.log."),
                    index + 1,
                    detail=tr(
                        "crash.log keeps crashes from earlier runs. This one is from more "
                        "than a week before COMMANDER was last started, or from a version "
                        "that did not date its crashes."
                    ),
                    suggestion=tr("Nothing to fix unless COMMANDER crashes again."),
                    excerpt_text=excerpt(lines, index, before=0, after=12),
                )
            )
            continue
        place = _crashing_place(lines, index)
        if started:
            title = tr("COMMANDER itself crashed ({reason}) on {date}.", reason=reason, date=started)
            detail = tr(
                "COMMANDER closed suddenly because of an error below Python, in Qt or "
                "a system library."
            )
        else:  # a dump from a COMMANDER that did not date its runs yet
            title = tr("COMMANDER itself crashed ({reason}).", reason=reason)
            detail = tr(
                "COMMANDER closed suddenly because of an error below Python, in Qt or "
                "a system library. crash.log keeps older crashes too, so this may "
                "not be the latest run."
            )
        if place:
            detail += "\n\n" + tr("COMMANDER was running {place}.", place=place)
        findings.append(
            factory.make(
                Severity.FATAL,
                CATEGORY_COMMANDER,
                title,
                index + 1,
                detail=detail,
                suggestion=tr(
                    "Update COMMANDER to the newest version. If it keeps crashing, "
                    "report it on COMMANDER's GitHub page with this log dump."
                ),
                excerpt_text=excerpt(lines, index, before=0, after=12),
            )
        )
    return findings


def _when(date: str) -> datetime | None:
    try:
        return datetime.strptime(date, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def _crashing_place(lines: list[str], fatal_index: int) -> str:
    """Innermost COMMANDER frame of the crashing thread, ``file, line N``."""
    in_current = False
    for line in lines[fatal_index + 1 : fatal_index + 400]:
        if _FATAL_RE.match(line.strip()):
            break
        if line.startswith("Current thread"):
            in_current = True
        # faulthandler lists the newest frame first.
        elif in_current and (frame := COMMANDER_FRAME_RE.search(line)):
            return f"{frame[1].replace(chr(92), '/')}, line {frame[2]}"
    return ""

"""Knowledge base of plain-language explanations and suggested fixes.

The wording is aligned with GAMMA COMMANDER's own troubleshooting guidance
(About page and Play-page diagnostics) so the Assistant gives the same
advice the main app would.
Module-level constants stay plain English (they are evaluated at import,
before the language is known); callers pass them through ``tr()``.
"""

import re

from commander_gui.i18n import tr

# --- Launcher and Wine -------------------------------------------------------

CONCRT140 = (
    "MO2 needs the Microsoft C++ runtime (concrt140.dll), which some Wine/Proton "
    "builds do not provide. In COMMANDER, go to Install → Install Dependencies and "
    "run it against your active prefix, or switch to Proton-GE on COMMANDER's Play page."
)

PREFIX_MISMATCH = (
    "This Wine prefix was created by a different runner. Close MO2 and the game, "
    "then either select the original runner again on COMMANDER's Play page or configure a "
    "separate prefix for the new runner. Do not switch runners while a prefix is "
    "in use."
)

PROTON_TOO_OLD = (
    "Wine stopped because part of it called a function the rest of it does not "
    "have. This usually means the Proton build is older than the files in the "
    "prefix, for example after another tool ran the prefix with a newer Proton. "
    "Install the latest Proton-GE with Manage Proton-GE on COMMANDER's Play page, "
    "select it there, and launch again."
)

GRAPHICS_DXVK = (
    "The renderer fell back to WineD3D (slower than DXVK/Vulkan). Install the "
    "Vulkan driver for your GPU (e.g. mesa-vulkan-drivers or the NVIDIA driver), "
    "then remove PROTON_USE_WINED3D=1 from Custom Launch Options if present."
)

LAUNCH_EXITED = (
    "Check the selected target, runner, and prefix on COMMANDER's Play page. The "
    "Play page shows the exit code and recent launcher output; System Check verifies tools."
)

GAMEMODE_OPTIONAL = (
    "GameMode is an optional performance booster. Install your distro's gamemode "
    "package to silence this, or simply ignore it; it does not affect the game."
)

GAMEMODE_TITLE = "GameMode is not installed (optional, safe to ignore)."

PRESSURE_VESSEL = (
    "The Steam Linux Runtime container prints these loader warnings on many "
    "systems. They are cosmetic and do not affect the game; no action is required."
)

PRESSURE_VESSEL_TITLE = (
    "Steam Linux Runtime printed harmless loader warnings."
)

PROTONFIXES_SUMMARY = (
    "ProtonFixes prepares the Proton environment before each "
    "launch. Its routine messages were collapsed here; only actionable problems "
    "are shown separately."
)

TOOLMANIFEST_MISSING = (
    "If the game starts normally you can ignore this. If it does not, reinstall "
    "umu-run from COMMANDER's Install → Install Dependencies, or let Steam "
    "recreate its compatibility data."
)

QTPDF_HARMLESS = (
    "This is a cosmetic warning from Mod Organizer's image plugins. It is not "
    "the cause of any crash; no action is required for this warning."
)



#: Windows ran out of memory to give the game: almost always a page file that
#: is turned off or capped small (commander_gui/winpagefile.py).
_OUT_OF_MEMORY = (
    "Windows ran out of memory for the game. Most often the page file is turned off or too small. "
    "Open Settings > System > About > Advanced system settings, click Settings under Performance, "
    "then Advanced > Change under Virtual memory, tick \"Automatically manage paging file size for "
    "all drives\" and restart the PC."
)

#: Windows exit codes (NTSTATUS) with a known cause and fix.
_WINDOWS_EXIT_CODES = {
    0xC0000135: (  # STATUS_DLL_NOT_FOUND
        "Windows couldn't find a file (DLL) the program needs, most often the Visual C++ or "
        "DirectX runtime. Install them on COMMANDER's Install page (Install Dependencies), "
        "then launch again."
    ),
    0xC0000142: (  # STATUS_DLL_INIT_FAILED
        "A file (DLL) the program needs failed to start. Install the Visual C++ and DirectX "
        "runtimes again on COMMANDER's Install page; if that doesn't help, check whether your "
        "antivirus is blocking the game."
    ),
    0xC0000017: _OUT_OF_MEMORY,  # STATUS_NO_MEMORY
    0xC000012D: _OUT_OF_MEMORY,  # STATUS_COMMITMENT_LIMIT
    0xC000001D: (  # STATUS_ILLEGAL_INSTRUCTION
        "The program used a processor instruction this CPU doesn't have. Pick the version of "
        "the game without AVX, Anomaly (DX11), on COMMANDER's Play page."
    ),
}


#: Exception codes in Windows' own crash reports, beyond the exit codes above.
_WINDOWS_CRASH_CODES = {
    0xC0000005: "The program read or wrote memory it doesn't own.",  # access violation
    0xC0000409: "The program stopped itself after a serious internal error.",  # stack buffer overrun / fail fast
    0xC0000374: "The program's memory got corrupted.",  # heap corruption
    0x80000003: "The engine stopped on an error it couldn't handle.",  # breakpoint: X-Ray's fatal error
    0xE06D7363: "The engine stopped on an error it couldn't handle.",  # unhandled C++ exception
}


def _report_code(code: str) -> int | None:
    """A crash report's exception code (``c0000005``, hex without 0x) as a
    number; None for a .NET exception name or an empty one."""
    code = (code or "").strip()
    if not code:
        return None
    return _ntstatus(code if code.lower().startswith("0x") else "0x" + code)


def windows_crash_code(code: str) -> str:
    """Plain meaning of an exception code from a Windows crash report, or
    empty when it isn't known."""
    value = _report_code(code)
    known = _WINDOWS_CRASH_CODES.get(value) or _WINDOWS_EXIT_CODES.get(value) if value is not None else None
    return tr(known) if known else ""


def is_out_of_memory(code: str) -> bool:
    return _report_code(code) in (0xC0000017, 0xC000012D)


def out_of_memory_fix() -> str:
    return tr(_OUT_OF_MEMORY)


def _ntstatus(code: str) -> int | None:
    """``code`` as an unsigned 32-bit NTSTATUS: logs write it signed
    (-1073741515), unsigned (3221225781) or in hex (0xC0000135)."""
    try:
        value = int(code.strip(), 0)
    except ValueError:
        return None
    return value & 0xFFFFFFFF


def launch_exit_code(code: str) -> tuple[str, str]:
    """Title/detail pair for a non-zero exit code line."""
    known = _WINDOWS_EXIT_CODES.get(_ntstatus(code) or 0)
    return (
        tr("The game or Mod Organizer closed with an error (exit code {code}).", code=code),
        tr(known)
        if known
        else tr(
            "A non-zero exit code means the program closed abnormally. The lines "
            "around this entry in launcher.log may show the underlying cause."
        ),
    )


# --- XRay engine -------------------------------------------------------------

XRAY_FATAL_GENERIC = (
    "Game crash: the engine hit an error it could not recover from.",
    (
        "XRay can stop when something in the game data prevents startup or play. The "
        "[error] block names the subsystem that failed."
    ),
)


def xray_out_of_memory() -> tuple[str, str, str]:
    """(title, detail, suggestion) for the engine's "Out of memory" crash."""
    return (
        tr("Game crash: the game ran out of memory."),
        tr(
            "GAMMA needs more memory than many PCs have as RAM, and Windows makes up "
            "the rest with the page file. When the page file is turned off or capped "
            "small, the game crashes once RAM is full."
        ),
        tr(_OUT_OF_MEMORY),
    )


def xray_missing_section(section: str) -> tuple[str, str, str]:
    """(title, detail, suggestion) for a missing config section crash."""
    return (
        tr("Game crash: a mod setting is missing ('{section}').", section=section),
        tr(
            "This is a common symptom of a mod conflict: two mods edit the same "
            "settings file and one removed or renamed a section another mod expects."
        ),
        tr(
            "Recently added or updated mods are a common cause. Disable suspect "
            "mods in COMMANDER's Mod Manager (or MO2), then run Verify Integrity on "
            "COMMANDER's Install page; it can repair broken modpack files."
        ),
    )


# --- CLI installer -----------------------------------------------------------


_SUBJECT_RE = re.compile(
    r"^error (?:downloading|expanding files|extracting|cloning|fetching updates)"
    r" (?:from|for) (.+?)\.?$",
    re.IGNORECASE,
)


def _subject(reason: str) -> str:
    """'Error downloading from Stalker Gamma Repo' -> 'Stalker Gamma Repo'."""
    match = _SUBJECT_RE.match(reason.strip())
    return match.group(1) if match else ""


def cli_failed(reason_kind: str, reason: str) -> tuple[str, str, str]:
    """(title, detail, suggestion) per failure kind."""
    subject = _subject(reason)
    if reason_kind == "canceled":
        return (
            tr("An install was stopped before it finished."),
            tr(
                "The operation received a cancel request (or lost its connection) "
                "and stopped cleanly."
            ),
            tr(
                "This does not indicate a problem. Run the install again when ready; "
                "already downloaded mods are kept and reused."
            ),
        )
    if reason_kind == "cloudflare":
        return (
            tr("moddb blocked a download with a Cloudflare challenge."),
            tr(
                "moddb answered with a Cloudflare \"Just a moment...\" page instead of "
                "the file, so the installer stopped the remaining downloads."
            ),
            tr(
                "Switch to a VPN in another country or wait a while, then run the "
                "install again; completed downloads are kept."
            ),
        )
    if reason_kind == "download":
        return (
            tr("Download failed: {subject}", subject=subject)
            if subject
            else tr("A download failed: {reason}", reason=reason),
            tr(
                "The installer could not download a file from ModDB or GitHub. This "
                "is usually a temporary network problem or a busy server, not a "
                "problem with your PC."
            ),
            tr(
                "Run the install again — completed downloads are cached and reused. "
                "If it keeps failing, try later or check your connection/VPN."
            ),
        )
    if reason_kind == "integrity":
        return (
            tr("A file failed its integrity check: {reason}", reason=reason),
            tr(
                "The MD5 check found a mod archive or installed file that does not "
                "match the official checksums."
            ),
            tr(
                "Use Verify Integrity on COMMANDER's Install page. It can repair "
                "corrupted or missing files by re-downloading them."
            ),
        )
    if reason_kind == "storage":
        return (
            tr("Couldn't write files to disk: {reason}", reason=subject or reason),
            tr(
                "Extraction or file operations failed, often due to low disk space "
                "or permission problems."
            ),
            tr(
                "Free up space on the install drive (GAMMA needs ~150 GB) and make "
                "sure the folders are writable, then run the install again."
            ),
        )
    return (
        tr("The installation failed: {reason}", reason=reason),
        tr("The stalker-gamma CLI reported a failure while installing."),
        tr(
            "Read the technical details below for the root cause, then retry the "
            "install. Verify Integrity can repair partial installs."
        ),
    )


DEPENDENCY_MISSING = (
    "Install the missing tool with your package manager. COMMANDER's System "
    "Check page shows the exact command for your distribution; then continue "
    "the installation."
)

NO_ACTIVE_PROFILE = (
    "Create and activate a profile on COMMANDER's Profiles page before "
    "installing or updating."
)


# --- MO2 ---------------------------------------------------------------------

USVFS_OK = (
    "Mod Organizer's virtual file system started normally. Mods are being "
    "presented to the game without touching the real folders."
)

BENIGN_MO2_WARNINGS = {
    "not saving lists during directory update",
}


# --- Winetricks / runtimes ---------------------------------------------------

WINETRICKS_MISSING = (
    "Some expected runtimes are not recorded as installed in this prefix. "
    "In COMMANDER, use Install → Install Dependencies to install them into "
    "the active Wine/Proton prefix."
)

WINETRICKS_ALL_GOOD = (
    "All runtimes COMMANDER installs were recorded in winetricks history for "
    "this prefix. No action is required here."
)

VCREDIST_REBOOT = (
    "The Visual C++ installer finished successfully but asks for a Windows "
    "reboot inside the prefix. Closing and relaunching the game (or restarting "
    "the prefix session) satisfies this; no action is required."
)

VCREDIST_DUPLICATE = (
    "A different version of this runtime is already installed in the prefix. "
    "This is expected when runtimes were installed previously; no action is required."
)

VCREDIST_FAILED = (
    "Re-run COMMANDER's Install Dependencies step with MO2 and the game "
    "closed. If it keeps failing, the technical details below show which "
    "component refused to install."
)

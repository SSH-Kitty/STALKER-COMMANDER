"""ModDB's Cloudflare check, passed with the player's own browser (CLI 1.48+).

When ModDB answers with "Just a moment...", the CLI stops with "Cloudflare
challenge detected when retrieving: <url>". The player opens that url in
Chrome, Firefox or Safari, passes the check, and gives COMMANDER the
browser's ``cf_clearance`` cookie and User-Agent. The CLI then sends its
ModDB requests as that browser.

The pair is kept in memory only, for this run of COMMANDER: never in
settings or logs. It reaches the CLI as environment variables, which keeps
the cookie out of the command line other programs can read.
"""

from __future__ import annotations

import re

WIKI_URL = "https://github.com/FaithBeam/stalker-gamma-cli/wiki/Cloudflare-Turnstile"
_MARKER = "cloudflare challenge detected"
_URL_RE = re.compile(r"Cloudflare challenge detected when retrieving: (\S+)", re.IGNORECASE)

_clearance: dict[str, str] = {}


def is_challenge(output: str) -> bool:
    """The CLI stopped at ModDB's Cloudflare check."""
    return _MARKER in (output or "").lower()


def blocked_url(output: str) -> str:
    """The ModDB page the CLI was refused, to open in a browser."""
    match = _URL_RE.search(output or "")
    return match.group(1) if match else "https://www.moddb.com"


def rejection_notes(output: str) -> list[str]:
    """Why ModDB refused the browser's clearance, for the player. Empty
    when the CLI never sent one. The CLI's own warnings name a browser it
    can't imitate exactly (BrowserSession.cs); Brave can't be told apart
    from Chrome, so only the first note covers it."""
    from .i18n import tr

    text = (output or "").lower()
    if "rejected the clearance" not in text:
        return []
    notes = [tr("The last cookie was rejected or has expired. Pass the check again in Chrome or Firefox with any VPN turned off, then copy both values from that same browser.")]
    if "isn't google chrome" in text:
        notes.append(tr("Your browser looks like Chrome but isn't. Pass the check in Google Chrome or Firefox instead."))
    if "nearest browser that can be impersonated" in text:
        notes.append(tr("COMMANDER can't copy your browser exactly. If this keeps failing, pass the check in Firefox instead."))
    return notes


def user_agent_ok(user_agent: str) -> bool:
    """A User-Agent the CLI can imitate: Firefox, Chrome (and Chromium
    browsers) or Safari, as LibCurlImpersonate/BrowserSession.cs decides.
    Any other one makes every install stop before it starts."""
    return bool(
        re.search(r"\bFirefox/\d", user_agent)
        or re.search(r"\bChrome/\d", user_agent)
        or ("Safari/" in user_agent and re.search(r"\bVersion/\d", user_agent))
    )


def _one_line(value: str) -> str:
    # The CLI sends each as a header line and refuses line breaks.
    return " ".join(value.split())


def set_clearance(cookie: str, user_agent: str) -> None:
    """Use this browser clearance for every CLI run from now on. Ignored
    (and any earlier one dropped) when either is missing or the User-Agent
    can't be imitated."""
    cookie, user_agent = _one_line(cookie), _one_line(user_agent)
    _clearance.clear()
    if cookie and user_agent_ok(user_agent):
        _clearance.update(cookie=cookie, user_agent=user_agent)


def has_clearance() -> bool:
    return bool(_clearance)


def env() -> dict[str, str]:
    """Environment for a CLI run: the clearance, when one was given."""
    if not _clearance:
        return {}
    return {
        "STALKER_GAMMA_CF_COOKIE": _clearance["cookie"],
        "STALKER_GAMMA_USER_AGENT": _clearance["user_agent"],
    }


if __name__ == "__main__":
    out = "Install failed! Cloudflare challenge detected when retrieving: https://www.moddb.com/addons/start/1/all\n"
    assert is_challenge(out) and blocked_url(out) == "https://www.moddb.com/addons/start/1/all"
    assert not is_challenge("Install failed! timed out") and env() == {}
    ua = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36"
    set_clearance(" cf_clearance=abc\n", ua + "\n")
    assert env() == {"STALKER_GAMMA_CF_COOKIE": "cf_clearance=abc", "STALKER_GAMMA_USER_AGENT": ua}
    assert user_agent_ok("Mozilla/5.0 (X11; Linux x86_64; rv:155.0) Gecko/20100101 Firefox/155.0")
    assert user_agent_ok("Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.0 Safari/605.1.15")
    assert not user_agent_ok("Mozilla/5.0") and not user_agent_ok("curl/8.0")
    set_clearance("abc", "Mozilla/5.0")
    assert env() == {}
    assert rejection_notes(out) == []
    rejected = "[WRN] Your browser isn't Google Chrome, so it's impersonated\nCloudflare rejected the clearance from your browser"
    assert len(rejection_notes(rejected)) == 2 and len(rejection_notes(rejected.split("\n")[1])) == 1
    print("ok")

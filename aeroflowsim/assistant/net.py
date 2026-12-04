# AeroFlowSim - open-source CFD for nozzle aerodynamics and propulsion
# Copyright (C) 2026 Dhanwin Mehta
# SPDX-License-Identifier: GPL-3.0-or-later

"""The ONLY place in AeroFlowSim with network code (tests/test_assistant.py checks that).

Imported by local.py, online.py and local_setup.py, i.e. only after the user chose a local or an online provider
and pressed Propose / sent a chat message, or clicked a button of Tools > Set up local AI. Functions:
* post_json / get_json: one JSON request and its JSON answer. No redirects are followed (a server cannot send the
  request somewhere else), the answer size is limited.
* post_lines: a JSON request whose answer is a stream of JSON lines (the local server's model download progress).
* download: one file over HTTPS (the local AI server's official installer, after the user's click), with progress
  and Cancel; redirects only to other HTTPS addresses.
Errors become AssistantError messages the user can read.
"""

import json

from aeroflowsim.assistant.proposal import AssistantError

MAX_ANSWER_BYTES = 2_000_000
TIMEOUT_S = 120


def post_json(url: str, payload: dict, headers: dict | None = None, *, use_proxy: bool = True) -> dict:
    """POST `payload` as JSON to `url`; returns the decoded JSON answer. Raises AssistantError."""
    import urllib.error
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    handlers = [NoRedirect()] + ([] if use_proxy else [urllib.request.ProxyHandler({})])
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with opener.open(request, timeout=TIMEOUT_S) as answer:
            body = answer.read(MAX_ANSWER_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise AssistantError(f"The server answered with an error (HTTP {error.code}).") from None
    except (urllib.error.URLError, OSError, ValueError) as error:
        reason = getattr(error, "reason", error)
        raise AssistantError(f"Could not reach the server ({reason}).") from None
    if len(body) > MAX_ANSWER_BYTES:
        raise AssistantError("The server's answer was far too long; it was discarded.")
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        raise AssistantError("The server's answer was not JSON; it was discarded.") from None


def _opener(use_proxy=True, redirects=False):
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    class HttpsOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not str(newurl).lower().startswith("https:"):
                return None                          # a download may move to another HTTPS address only
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    handlers = [HttpsOnly() if redirects else NoRedirect()] + ([] if use_proxy else [urllib.request.ProxyHandler({})])
    return urllib.request.build_opener(*handlers)


def _failed(error) -> AssistantError:
    import urllib.error
    if isinstance(error, urllib.error.HTTPError):
        return AssistantError(f"The server answered with an error (HTTP {error.code}).")
    return AssistantError(f"Could not reach the server ({getattr(error, 'reason', error)}).")


def get_json(url: str, *, use_proxy: bool = True, timeout: float = 5.0) -> dict:
    """GET `url`; returns the decoded JSON answer. Raises AssistantError."""
    import urllib.error
    import urllib.request
    try:
        with _opener(use_proxy).open(urllib.request.Request(url, method="GET"), timeout=timeout) as answer:
            body = answer.read(MAX_ANSWER_BYTES + 1)
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise _failed(error) from None
    if len(body) > MAX_ANSWER_BYTES:
        raise AssistantError("The server's answer was far too long; it was discarded.")
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        raise AssistantError("The server's answer was not JSON; it was discarded.") from None


def post_lines(url: str, payload: dict, on_line, cancelled=lambda: False, *, use_proxy: bool = True,
               timeout: float = 60.0):
    """POST `payload`; call on_line(dict) for every JSON line of the streamed answer. cancelled() -> True stops it
    (returns False). Returns True when the stream ended by itself. Raises AssistantError."""
    import urllib.error
    import urllib.request
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with _opener(use_proxy).open(request, timeout=timeout) as answer:
            for raw in answer:
                if cancelled():
                    return False
                if len(raw) > MAX_ANSWER_BYTES:
                    raise AssistantError("A line of the server's answer was far too long.")
                try:
                    item = json.loads(raw.decode("utf-8"))
                except ValueError:
                    continue
                if isinstance(item, dict):
                    if item.get("error"):
                        raise AssistantError(f"The server reported: {str(item['error'])[:300]}")
                    on_line(item)
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise _failed(error) from None
    return True


MAX_DOWNLOAD_BYTES = 4 * 1024 ** 3           # an installer is far smaller; anything larger is refused


def download(url: str, path, on_progress=lambda done, total: None, cancelled=lambda: False) -> bool:
    """Download `url` (HTTPS only) to `path` (written as path + ".part", renamed when complete). Returns False when
    cancelled (the partial file is deleted). Raises AssistantError."""
    import urllib.error
    import urllib.request
    from pathlib import Path
    if not str(url).lower().startswith("https:"):
        raise AssistantError("Only HTTPS downloads are allowed.")
    path = Path(path)
    part = path.with_name(path.name + ".part")
    try:
        with _opener(True, redirects=True).open(urllib.request.Request(url, method="GET"), timeout=60) as answer:
            total = int(answer.headers.get("Content-Length") or 0)
            if total > MAX_DOWNLOAD_BYTES:
                raise AssistantError("The file is far larger than expected; the download was refused.")
            done = 0
            with open(part, "wb") as f:
                while True:
                    if cancelled():
                        f.close()
                        part.unlink(missing_ok=True)
                        return False
                    block = answer.read(1 << 20)
                    if not block:
                        break
                    done += len(block)
                    if done > MAX_DOWNLOAD_BYTES:
                        raise AssistantError("The file is far larger than expected; the download was stopped.")
                    f.write(block)
                    on_progress(done, total)
    except (urllib.error.URLError, OSError, ValueError) as error:
        part.unlink(missing_ok=True)
        raise _failed(error) from None
    except AssistantError:
        part.unlink(missing_ok=True)
        raise
    part.replace(path)
    return True

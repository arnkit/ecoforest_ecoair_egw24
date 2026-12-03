"""Gateway address handling (no Home Assistant dependency, testable)."""

from __future__ import annotations

import re

_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


def valid_host(host: str) -> bool:
    """IPv4 address or host name, without scheme, port or path."""
    return bool(_HOST.match(host.strip()))


def gateway_url(data: dict) -> str:
    """Base URL from protocol, host and port.

    Entries created before 0.3.1 stored the full URL in "host"; those still work.
    """
    host = str(data["host"]).strip()
    if "protocol" not in data and "://" in host:
        return host.rstrip("/")
    return f"{data['protocol']}://{host}:{int(data['port'])}"

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass

from app.core.config import Settings

_HOSTNAME_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class DestinationNotAllowedError(ValueError):
    """Raised when a destination is not permitted by the outbound connection policy."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        if "/" in value:
            return ipaddress.ip_network(value, strict=False)
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def normalize_host(value: str) -> str:
    """Validate and normalize a hostname or IP literal. Raises ValueError when malformed."""

    host = value.strip().lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not host:
        raise ValueError("Hostname or IP address is required.")
    if len(host) > 253:
        raise ValueError("Hostname must be at most 253 characters.")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in host):
        raise ValueError("Hostname must not contain whitespace or control characters.")
    if "://" in host or any(ch in host for ch in "/\\?#@[]"):
        raise ValueError("Enter only a hostname or IP address, without scheme, path, or credentials.")

    ip = _parse_ip(host)
    if ip is not None:
        return str(ip)

    hostname = host.rstrip(".")
    if not hostname:
        raise ValueError("Hostname or IP address is required.")
    labels = hostname.split(".")
    if any(not _HOSTNAME_LABEL.fullmatch(label) for label in labels):
        raise ValueError("Hostname contains invalid characters or labels.")
    return hostname


@dataclass(frozen=True)
class ConnectionPolicy:
    """Allowlist of destinations that DB Sentinel may connect to during Test Connection."""

    host_entries: tuple[str, ...]
    port_entries: tuple[str, ...]

    @classmethod
    def from_settings(cls, settings: Settings) -> "ConnectionPolicy":
        hosts = tuple(entry.strip().lower() for entry in settings.allowed_database_hosts.split(",") if entry.strip())
        ports = tuple(entry.strip() for entry in settings.allowed_database_ports.split(",") if entry.strip())
        return cls(host_entries=hosts, port_entries=ports)

    def _host_allowed(self, host: str) -> bool:
        ip = _parse_ip(host)
        for entry in self.host_entries:
            parsed_entry = _parse_ip(entry)
            if ip is not None and parsed_entry is not None:
                if isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)) and (
                    isinstance(parsed_entry, (ipaddress.IPv4Address, ipaddress.IPv6Address))
                ):
                    if ip == parsed_entry:
                        return True
                elif isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)) and isinstance(
                    parsed_entry, (ipaddress.IPv4Network, ipaddress.IPv6Network)
                ):
                    if ip.version == parsed_entry.version and ip in parsed_entry:
                        return True
                continue
            if ip is not None:
                continue
            if entry.startswith("*."):
                suffix = entry[1:]
                if len(suffix) > 2 and host.endswith(suffix) and host != suffix[1:]:
                    return True
            elif host == entry.rstrip("."):
                return True
        return False

    def _port_allowed(self, port: int) -> bool:
        for entry in self.port_entries:
            if "-" in entry:
                low_text, _, high_text = entry.partition("-")
                if low_text.isdigit() and high_text.isdigit() and int(low_text) <= port <= int(high_text):
                    return True
            elif entry.isdigit() and int(entry) == port:
                return True
        return False

    def validate_destination(self, host: str, port: int) -> None:
        if not self._host_allowed(host):
            raise DestinationNotAllowedError(
                "host",
                f"Host '{host}' is not permitted by the outbound connection policy. "
                "Add it to ALLOWED_DATABASE_HOSTS on the backend if this destination is approved.",
            )
        if not self._port_allowed(port):
            raise DestinationNotAllowedError(
                "port",
                f"Port {port} is not permitted by the outbound connection policy. "
                "Add it to ALLOWED_DATABASE_PORTS on the backend if this port is approved.",
            )

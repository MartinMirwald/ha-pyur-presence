"""Decode the PŸUR router's read-only diagnostics endpoints."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import math
import re

from .api import normalize_mac, optional_text

type Value = str | int | float | datetime | None

COUNTERS = {
    "unerrored_codewords": "UnerroredCodewords",
    "correctable_codewords": "CorrectableCodewords",
    "uncorrectable_codewords": "UncorrectableCodewords",
}


@dataclass(frozen=True)
class Channel:
    """DOCSIS readings for a channel identified by direction and channel ID."""

    values: dict[str, Value]


def _object(payload: object) -> dict:
    if isinstance(payload, list) and len(payload) == 1 and isinstance(payload[0], dict):
        return payload[0]
    return {}


def _rows(value: object) -> list[dict] | None:
    if not isinstance(value, list) or len(value) > 256:
        return None
    if not all(isinstance(row, dict) for row in value):
        return None
    return value


def _integer(value: object) -> int | None:
    if type(value) is int and 0 <= value < 2**64:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,20}", value.strip()):
        number = int(value)
        return number if number < 2**64 else None
    return None


def _measurement(value: object, units: dict[str, float]) -> float | None:
    if not isinstance(value, str) or len(value) > 48:
        return None
    match = re.fullmatch(r"\s*([+-]?[0-9]+(?:[.,][0-9]+)?)\s*([A-Za-z]+)\s*", value)
    if not match or (factor := units.get(match[2].lower())) is None:
        return None
    number = float(match[1].replace(",", ".")) * factor
    return number if math.isfinite(number) else None


def parse_device(payload: object) -> dict[str, Value]:
    """Keep useful diagnostics without subscriber identifiers."""
    data = _object(payload).get("device")
    if not isinstance(data, dict):
        return {}
    version = None
    for key in ("running", "main"):
        section = data.get(key)
        if isinstance(section, dict) and (version := optional_text(section.get("version"))):
            break
    return {
        "uptime": _integer(data.get("uptime")),
        "boot_count": _integer(data.get("numberofboots")),
        "firmware": version,
        "hardware_version": optional_text(data.get("hardware_version")),
        "model": optional_text(data.get("modelname")),
    }


def parse_stations(payload: object) -> dict[str, str | None] | None:
    """Return currently associated stations and their reported rates."""
    data = _object(payload).get("hosts")
    rows = _rows(data.get("stations")) if isinstance(data, dict) else None
    if rows is None:
        return None
    stations = {}
    for row in rows:
        if mac := normalize_mac(row.get("macaddress")):
            stations[mac] = optional_text(row.get("rate"))
    return stations if stations or not rows else None


def parse_docsis(payload: object) -> dict[tuple[str, int], Channel] | None:
    """Join downstream counters by row ID and keep units explicit."""
    data = _object(payload)
    downstream, upstream = (_rows(data.get(key)) for key in ("Downstreams", "Upstreams"))
    if downstream is None or upstream is None:
        return None

    error_rows = _rows(data.get("CMErrorCodewords")) or []
    error_ids = Counter(_integer(row.get("id")) for row in error_rows)
    errors = {
        row_id: row
        for row in error_rows
        if (row_id := _integer(row.get("id"))) is not None and error_ids[row_id] == 1
    }
    downstream_ids = Counter(_integer(row.get("id")) for row in downstream)
    channels = {}
    for direction, rows in (("downstream", downstream), ("upstream", upstream)):
        channel_ids = Counter(_integer(row.get("ChannelID")) for row in rows)
        for row in rows:
            channel_id = _integer(row.get("ChannelID"))
            if channel_id is None or channel_ids[channel_id] != 1:
                continue
            values: dict[str, Value] = {
                "frequency": _measurement(row.get("Frequency"), {"hz": 1e-6, "khz": 1e-3, "mhz": 1}),
                "power": _measurement(row.get("PowerLevel"), {"dbmv": 1}),
                "modulation": optional_text(row.get("Modulation")),
            }
            if direction == "downstream":
                row_id = _integer(row.get("id"))
                codewords = errors.get(row_id, {}) if downstream_ids[row_id] == 1 else {}
                values["snr"] = _measurement(row.get("SNR"), {"db": 1})
                values.update({key: _integer(codewords.get(field)) for key, field in COUNTERS.items()})
            else:
                values["symbol_rate"] = _integer(row.get("SymbolRate"))
            channels[direction, channel_id] = Channel(values)
    return channels if channels or not (downstream or upstream) else None


def interval_errors(
    previous: dict[tuple[str, int], Channel] | None,
    current: dict[tuple[str, int], Channel] | None,
) -> int | None:
    """Compare complete samples covering the same downstream channels."""
    if previous is None or current is None:
        return None
    earlier = {key: channel.values for key, channel in previous.items() if key[0] == "downstream"}
    later = {key: channel.values for key, channel in current.items() if key[0] == "downstream"}
    if not earlier or earlier.keys() != later.keys():
        return None
    delta = 0
    for key, now in later.items():
        before = earlier[key]
        old_count = before["uncorrectable_codewords"]
        new_count = now["uncorrectable_codewords"]
        if (
            now["frequency"] is None
            or before["frequency"] != now["frequency"]
            or before["modulation"] != now["modulation"]
        ):
            return None
        if not isinstance(old_count, int) or not isinstance(new_count, int) or new_count < old_count:
            return None
        delta += new_count - old_count
    return delta

"""Watch newly created Matrix scan headers and export their settled sweeps as NXxps."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import struct
import tempfile
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BufferedReader
from pathlib import Path
from zoneinfo import ZoneInfo

import nexusformat.nexus as nx
import numpy as np

from .. import __version__
from ..raw_mtrx_parser import SCAN_HEADER_SUFFIX, RawScanHeader, RawSweep
from .spectrum import reconstruct

LOG = logging.getLogger(__name__)
NEXUS_RELEASE = "v2026.01"


def _signature(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


class ScanHeader(RawScanHeader):
    """Keep the original KRAM/FERB event order and do not eagerly read sweeps."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.domp = []
        self.FERB = []
        self.SPXE = {}
        self.APEE = {}
        self.KRAM = {}
        self.CORP = []
        self.sweep_settings: list[tuple[dict, dict] | None] = []
        self._energy: tuple[str, dict] | None = None
        self._channels: tuple[str, dict] | None = None
        with path.open("rb") as reader:
            if reader.read(8) != b"ONTMATRX":
                raise ValueError(f"Invalid Matrix header: {path}")
            self._parse_file(reader)

    def _read_kram(self, reader: BufferedReader) -> None:
        old_sizes = {key: len(entries) for key, entries in self.KRAM.items()}
        super()._read_kram(reader)
        for key, entries in self.KRAM.items():
            if len(entries) == old_sizes.get(key, 0):
                continue
            group = key.rsplit(".", 1)[-1]
            if "Spectroscopy::Kinetic Energy." in key:
                self._energy = (group, entries[-1])
                self._channels = None
            elif "Spectroscopy::Channel number." in key:
                self._channels = (group, entries[-1])

    def _read_ferb(self, reader: BufferedReader) -> None:
        super()._read_ferb(reader)
        if self._energy and self._channels and self._energy[0] == self._channels[0]:
            self.sweep_settings.append((self._energy[1], self._channels[1]))
        else:
            self.sweep_settings.append(None)
        self._energy = self._channels = None


def _read_header(path: Path) -> ScanHeader:
    return ScanHeader(path)


@dataclass
class Acquisition:
    name: str
    record: dict
    channels: dict
    numbers: list[int] = field(default_factory=list)
    sweeps: list[RawSweep] = field(default_factory=list)


def _acquisitions(scan: ScanHeader, sweeps: list[tuple[int, RawSweep]]) -> list[Acquisition]:
    """Group consecutive MATRIX repeats, never combining different acquisition settings."""
    groups: list[Acquisition] = []
    for index, sweep in sweeps:
        matched = scan.sweep_settings[index]
        if matched is None:
            raise ValueError(f"No unambiguous settings for sweep {sweep.path.name}")
        record, channels = matched
        match = re.fullmatch(r"(.+--[0-9]+)_([0-9]+)\.Detector_Region_mtrx", sweep.path.name)
        name, number = (match[1], int(match[2])) if match else (sweep.path.name, 1)
        if (
            not match
            or not groups
            or groups[-1].name != name
            or groups[-1].numbers[-1] >= number
            or groups[-1].record != record
            or groups[-1].channels != channels
            or groups[-1].sweeps[0].POINTS_PLANNED != sweep.POINTS_PLANNED
        ):
            groups.append(Acquisition(name, record, channels))
        groups[-1].numbers.append(number)
        groups[-1].sweeps.append(sweep)
    return groups


def _write_spectra(entry: nx.NXentry, group: Acquisition) -> None:
    # Matching settings and planned point counts give all repeats the same energy grid.
    spectra = []
    for sweep in group.sweeps:
        energy, intensity = reconstruct(sweep, group.record, group.channels)
        spectra.append(intensity)
    stack = np.stack(spectra)
    valid = np.isfinite(stack)
    counts = valid.sum(axis=0)
    mean = np.full(stack.shape[1], np.nan)
    np.divide(stack.sum(axis=0, where=valid), counts, out=mean, where=counts > 0)

    signal = nx.NXfield(
        mean,
        name="data",
        units="counts",
        long_name="Mean sweep intensity (counts)",
        compression="gzip",
    )
    axis = nx.NXfield(
        energy, name="energy", units="eV", long_name="kinetic energy", type="kinetic"
    )
    entry["data"] = nx.NXdata(signal, [axis], attrs={"energy_indices": 0})
    entry["sweeps"] = nx.NXdata(
        nx.NXfield(stack, name="data", units="counts", compression="gzip"),
        [nx.NXfield(group.numbers, name="sweep_index"), nx.NXlink(entry["data/energy"])],
        attrs={"sweep_index_indices": 0, "energy_indices": 1},
    )
    # Keep both signal names for existing readers without duplicating the data.
    for name in ("data", "sweeps"):
        entry[name].makelink(entry[name]["data"], "intensity")


def _write_raw(detector: nx.NXelectron_detector, group: Acquisition) -> None:
    # Partial sweeps may have different lengths. Write directly into the file-backed field.
    offsets = np.cumsum([0] + [len(s.SCAN_DATA) for s in group.sweeps])
    detector["raw_data"] = nx.NXdata(
        nx.NXfield(
            name="raw",
            shape=(offsets[-1],),
            dtype=group.sweeps[0].SCAN_DATA.dtype,
            compression="gzip",
            units="counts",
        ),
        sweep_offsets=offsets,
    )
    points = detector["raw_data/raw"]
    for i, sweep in enumerate(group.sweeps):
        points[offsets[i] : offsets[i + 1]] = sweep.SCAN_DATA


def _instrument(header: Path, group: Acquisition, collection_scheme: str) -> nx.NXinstrument:
    record = group.record
    return nx.NXinstrument(
        beam_probe=nx.NXbeam(
            incident_energy=nx.NXfield(float(record["Excitation_Energy"]["value"]), units="eV")
        ),
        electronanalyzer=nx.NXelectronanalyzer(
            work_function=nx.NXfield(float(record["Work_Function"]["value"]), units="eV"),
            collectioncolumn=nx.NXcollectioncolumn(scheme=collection_scheme),
            energydispersion=nx.NXenergydispersion(
                scheme="hemispherical",
                energy_scan_mode="fixed_analyzer_transmission",
                pass_energy=nx.NXfield(float(record["Transmission_Value"]["value"]), units="eV"),
            ),
            detector=nx.NXelectron_detector(),
        ),
        matrix_metadata=nx.NXcollection(
            source_header=header.name,
            source_sweep=[s.path.name for s in group.sweeps],
            points_planned=group.sweeps[0].POINTS_PLANNED,
        ),
    )


def _write_scan(
    destination: Path,
    header: Path,
    scan: ScanHeader,
    sweeps: list[tuple[int, RawSweep]],
    collection_scheme: str,
    timezone: ZoneInfo,
) -> None:
    """Write one NXentry per acquisition, preserving the original detector points."""
    match = re.match(r"^(\d{8}-\d{6})_", header.name)
    if not match:
        raise ValueError(f"Cannot determine scan start time from {header.name}")
    local_time = datetime.strptime(match.group(1), "%Y%m%d-%H%M%S")
    start = local_time.replace(tzinfo=timezone, fold=0)
    if start.utcoffset() != local_time.replace(tzinfo=timezone, fold=1).utcoffset():
        raise ValueError(f"Ambiguous or nonexistent local scan time: {local_time} in {timezone}")
    start_time = start.isoformat()
    with tempfile.TemporaryDirectory(prefix=".scan-", dir=destination.parent) as temp_dir:
        temp_name = Path(temp_dir) / "scan.tmp"
        nexus = nx.NXroot().save(temp_name)
        with nexus.nxfile:
            nexus.attrs["NX_class"] = "NXroot"
            nexus.attrs["file_name"] = destination.name
            nexus.attrs["file_time"] = datetime.now(UTC).isoformat()
            nexus.attrs["creator"] = "scienta-mtrx-to-nexus"
            nexus.attrs["creator_version"] = __version__
            nexus.attrs["NeXus_release"] = NEXUS_RELEASE
            nexus.attrs["default"] = "entry_1"
            for index, group in enumerate(_acquisitions(scan, sweeps), 1):
                record = group.record
                if record["Transmission_Mode"]["value"] != 0:
                    raise ValueError(
                        f"Unsupported transmission mode for {group.name}; "
                        "only mode 0 (CAE) is supported"
                    )
                source = str(record["Excitation_Source_Label"]["value"])
                if source.lower().startswith("he"):
                    method = "ultraviolet photoelectron spectroscopy"
                elif source.lower().startswith(("al", "mg")):
                    method = "X-ray photoelectron spectroscopy"
                else:
                    raise ValueError(f"Unknown excitation source {source!r}")
                entry = nx.NXentry(
                    attrs={"default": "data"},
                    definition=nx.NXfield("NXxps", version=NEXUS_RELEASE),
                    title=f"{header.name}: {group.name}",
                    start_time=start_time,
                    method=method,
                    instrument=_instrument(header, group, collection_scheme),
                )
                nexus[f"entry_{index}"] = entry
                _write_raw(entry["instrument/electronanalyzer/detector"], group)
                metadata = entry["instrument/matrix_metadata"]
                for key in ("APEE", "KRAM"):
                    if index == 1:
                        metadata[key] = json.dumps(getattr(scan, key), ensure_ascii=False)
                    else:
                        metadata.makelink(nexus[f"entry_1/instrument/matrix_metadata/{key}"])
                _write_spectra(entry, group)
        os.replace(temp_name, destination)


class Converter:
    """Poll headers first seen after startup; never modify the instrument files."""

    def __init__(
        self,
        source: Path,
        output: Path,
        settle_seconds: float,
        collection_scheme: str,
        timezone: ZoneInfo,
        *,
        ignore_existing: bool = True,
    ) -> None:
        self.source = source.resolve(strict=True)
        self.output = output.resolve()
        if not self.source.is_dir() or settle_seconds < 0:
            raise ValueError("Source must be a directory and settle seconds must be non-negative")
        if self.output == self.source or self.source in self.output.parents:
            raise ValueError("Output must be outside the instrument directory")
        self.output.mkdir(parents=True, exist_ok=True)
        self.settle_seconds = settle_seconds
        self.collection_scheme = collection_scheme
        self.timezone = timezone
        self.ignored = (
            set(self.source.rglob(f"*{SCAN_HEADER_SUFFIX}")) if ignore_existing else set()
        )
        self.tracked: dict[Path, tuple | None] = {}
        self.exported: dict[Path, set[Path]] = {}
        if ignore_existing:
            LOG.info("Ignoring %d scan headers already present at startup", len(self.ignored))

    def _settled(self, path: Path) -> bool:
        return time.time_ns() - path.stat().st_mtime_ns >= self.settle_seconds * 1e9

    def poll(self) -> None:
        for header in sorted(self.source.rglob(f"*{SCAN_HEADER_SUFFIX}")):
            if header in self.ignored:
                continue
            self.tracked.setdefault(header, None)
            try:
                self._process(header)
            except (
                nx.NeXusError,
                OSError,
                ValueError,
                RuntimeError,
                EOFError,
                UnicodeError,
                IndexError,
                KeyError,
                struct.error,
            ) as exc:
                LOG.warning("Cannot process %s yet: %s", header, exc)

    def convert_existing(self) -> bool:
        """Convert all existing headers once, reporting any incomplete or failed scan."""
        success = True
        headers = sorted(self.source.rglob(f"*{SCAN_HEADER_SUFFIX}"))
        LOG.info("Converting %d existing scan headers", len(headers))
        for header in headers:
            self.tracked.setdefault(header, None)
            try:
                self._process(header, require_all=True)
            except (
                nx.NeXusError,
                OSError,
                ValueError,
                RuntimeError,
                EOFError,
                UnicodeError,
                IndexError,
                KeyError,
                struct.error,
            ) as exc:
                LOG.error("Cannot convert %s: %s", header, exc)
                success = False
        return success

    def _process(self, header: Path, *, require_all: bool = False) -> None:
        if not self._settled(header):
            if require_all:
                raise ValueError("Header has not settled")
            return
        before = _signature(header)
        scan = _read_header(header)
        if _signature(header) != before:
            if require_all:
                raise ValueError("Header changed during reading")
            return
        settled: list[tuple[int, Path, tuple[int, int]]] = []
        for index, path in enumerate(scan.FERB):
            path = path.resolve()
            if path.parent != header.resolve().parent:
                raise ValueError(f"Sweep is outside the header directory: {path}")
            if not path.is_file() or not self._settled(path):
                if require_all:
                    raise ValueError(f"Sweep is missing or has not settled: {path}")
                continue
            settled.append((index, path, _signature(path)))
        if not settled:
            if require_all:
                raise ValueError("Header has no sweeps")
            return
        if self.tracked[header] == (before, tuple(settled)):
            return
        readable = []
        sweeps = []
        for index, path, sig in settled:
            try:
                sweeps.append((index, RawSweep(path)))
                readable.append((index, path, sig))
            except (OSError, ValueError, RuntimeError, EOFError, struct.error) as exc:
                if require_all:
                    raise ValueError(f"Cannot read sweep {path}: {exc}") from exc
                LOG.warning("Cannot read sweep %s yet: %s", path, exc)
        paths = {path for _, path, _ in readable}
        if not self.exported.get(header, set()).issubset(paths):
            LOG.warning("Previously exported sweeps are currently unavailable for %s", header)
            return
        if not readable:
            return
        signature = (before, tuple(readable))
        if self.tracked[header] == signature:
            return
        if _signature(header) != before or any(
            _signature(path) != sig for _, path, sig in readable
        ):
            if require_all:
                raise ValueError("Scan changed during reading")
            LOG.info("Scan changed during reading; retrying %s", header)
            return
        relative = header.relative_to(self.source).as_posix()
        digest = hashlib.sha256(relative.encode()).hexdigest()[:16]
        destination = self.output / f"scan-{digest}.nxs"
        _write_scan(destination, header, scan, sweeps, self.collection_scheme, self.timezone)
        self.tracked[header] = signature
        self.exported[header] = paths
        LOG.info("Exported %d sweeps from %s to %s", len(sweeps), header, destination)

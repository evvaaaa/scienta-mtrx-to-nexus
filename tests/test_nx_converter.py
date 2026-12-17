import subprocess
import sys
from io import BufferedReader
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import h5py
import nexusformat.nexus as nx
import numpy as np
import pytest
from pynxtools.dataconverter.validation import validate_hdf_group_against

from scienta_mtrx_to_nexus.nx_converter import converter
from scienta_mtrx_to_nexus.nx_converter.__main__ import main


def fake_scan(header, sweep_paths):
    settings = {
        key: {"value": value}
        for key, value in {
            "Start_Energy": 0.0,
            "End_Energy": 1.0,
            "Step_Energy": 1.0,
            "Transmission_Value": 20.0,
            "Transmission_Mode": 0,
            "Excitation_Energy": 1486.7,
            "Excitation_Source_Label": "Al",
            "Work_Function": 4.5,
        }.items()
    }
    settings.update({f"Enable_Channel.{i}": {"value": True} for i in range(128)})
    channels = {
        **{f"Dispersion_Factor.{i}": {"value": 0.0} for i in range(128)},
        **{f"Normalisation_Factor.{i}": {"value": 1.0} for i in range(128)},
    }
    return SimpleNamespace(
        FERB=sweep_paths,
        APEE={},
        sweep_settings=[(settings, channels)] * len(sweep_paths),
        KRAM={
            "Spectroscopy::Kinetic Energy.1": [settings] * len(sweep_paths),
            "Spectroscopy::Channel number.1": [channels] * len(sweep_paths),
        },
    )


def fake_sweep(path):
    return SimpleNamespace(path=path, POINTS_PLANNED=256, SCAN_DATA=np.ones(256, dtype=np.int64))


def test_reused_settings_groups_follow_header_event_order(monkeypatch):
    header = converter.ScanHeader.__new__(converter.ScanHeader)
    header.KRAM = {}
    header.FERB = []
    header.sweep_settings = []
    header._energy = header._channels = None

    def read_kram(self, reader):
        key, value = reader.read()
        self.KRAM.setdefault(key, []).append(value)

    def read_ferb(self, reader):
        self.FERB.append(Path(reader.read()))

    monkeypatch.setattr(converter.RawScanHeader, "_read_kram", read_kram)
    monkeypatch.setattr(converter.RawScanHeader, "_read_ferb", read_ferb)
    for group, value in [("94", "first"), ("102", "middle"), ("94", "last")]:
        reader = Mock(spec=BufferedReader)
        reader.read.side_effect = [
            (f"Spectroscopy::Kinetic Energy.{group}", {"label": value}),
            (f"Spectroscopy::Channel number.{group}", {"calibration": value}),
            value,
        ]
        header._read_kram(reader)
        header._read_kram(reader)
        header._read_ferb(reader)
    assert [record and record[0]["label"] for record in header.sweep_settings] == [
        "first",
        "middle",
        "last",
    ]


def test_incremental_export_and_ignore_existing(tmp_path, monkeypatch):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    old = raw / "20260101-000000_old_0001.mtrx"
    old.write_bytes(b"old")
    watcher = converter.Converter(raw, out, 0, "non-dispersive", ZoneInfo("UTC"))
    header = raw / "20260101-000001_new_0001.mtrx"
    header.write_bytes(b"header")
    one, two = (raw / f"new--1_{i}.Detector_Region_mtrx" for i in (1, 2))
    one.write_bytes(b"one")
    scan = fake_scan(header, [one, two])
    monkeypatch.setattr(converter, "_read_header", lambda _: scan)
    monkeypatch.setattr(converter, "RawSweep", fake_sweep)
    watcher.poll()
    files = list(out.glob("*.nxs"))
    assert len(files) == 1
    with h5py.File(files[0]) as f:
        assert len(f) == 1
        np.testing.assert_array_equal(f["entry_1/data/energy"][:], [0, 1])
        np.testing.assert_array_equal(f["entry_1/data/data"][:], [128, 128])
    two.write_bytes(b"two")
    watcher.poll()
    with h5py.File(files[0]) as f:
        assert len(f) == 1
        assert f["entry_1/sweeps/data"].shape == (2, 2)
        assert len(f["entry_1/instrument/electronanalyzer/detector/raw_data/raw"]) == 512
    one.unlink()
    watcher.poll()
    with h5py.File(files[0]) as f:
        assert f["entry_1/sweeps/data"].shape == (2, 2)


def test_grouped_mean_and_original_sweeps(tmp_path):
    header = tmp_path / "20260101-000001_example_0001.mtrx"
    paths = [tmp_path / f"example--{key}.Detector_Region_mtrx" for key in ("1_1", "1_3", "2_1")]
    scan = fake_scan(header, paths)
    sweeps = [fake_sweep(path) for path in paths]
    # The second available repeat is incomplete and only contributes to the first bin.
    sweeps[1].SCAN_DATA = np.full(128, 3)
    output = tmp_path / "scan.nxs"
    converter._write_scan(
        output, header, scan, list(enumerate(sweeps)), "non-dispersive", ZoneInfo("UTC")
    )
    with h5py.File(output) as f:
        assert f["/"].attrs["NX_class"] == "NXroot"
        assert f.attrs["file_name"] == output.name
        assert f.attrs["default"] == "entry_1"
        assert f.attrs["NeXus_release"] == f["entry_1/definition"].attrs["version"]
        assert list(f) == ["entry_1", "entry_2"]
        entry = f["entry_1"]
        assert entry.attrs["default"] == "data"
        np.testing.assert_array_equal(entry["data/intensity"][:], [256, 128])
        np.testing.assert_array_equal(entry["sweeps/data"][:], [[128, 128], [384, np.nan]])
        np.testing.assert_array_equal(entry["sweeps/sweep_index"][:], [1, 3])
        assert entry["sweeps/energy"] == entry["data/energy"]
        assert list(entry["sweeps"].attrs["axes"]) == ["sweep_index", "energy"]
        raw = entry["instrument/electronanalyzer/detector/raw_data"]
        np.testing.assert_array_equal(raw["sweep_offsets"][:], [0, 256, 384])
        np.testing.assert_array_equal(
            raw["raw"][:], np.concatenate([s.SCAN_DATA for s in sweeps[:2]])
        )
        meta = entry["instrument/matrix_metadata"]
        assert list(meta["source_sweep"].asstr()[:]) == [p.name for p in paths[:2]]
        assert meta["KRAM"] == f["entry_2/instrument/matrix_metadata/KRAM"]
        assert f["entry_2/sweeps/data"].shape == (1, 2)


@pytest.mark.parametrize("change", ["pass_energy", "gain", "planned"])
def test_incompatible_repeats_are_not_averaged(tmp_path, change):
    header = tmp_path / "20260101-000001_example_0001.mtrx"
    paths = [tmp_path / f"example--1_{i}.Detector_Region_mtrx" for i in (1, 2)]
    scan = fake_scan(header, paths)
    settings, channels = fake_scan(header, paths).sweep_settings[1]
    scan.sweep_settings[1] = (settings, channels)
    sweeps = [fake_sweep(path) for path in paths]
    if change == "pass_energy":
        settings["Transmission_Value"]["value"] = 100
    elif change == "gain":
        channels["Normalisation_Factor.0"]["value"] = 2
    else:
        sweeps[1].POINTS_PLANNED += 128
    assert len(converter._acquisitions(scan, list(enumerate(sweeps)))) == 2


def test_mismatched_metadata_is_not_exported(tmp_path, monkeypatch, caplog):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    watcher = converter.Converter(raw, out, 0, "non-dispersive", ZoneInfo("UTC"))
    header = raw / "20260101-000001_new_0001.mtrx"
    header.write_bytes(b"header")
    sweep = raw / "sweep"
    sweep.write_bytes(b"data")
    scan = fake_scan(header, [sweep])
    scan.sweep_settings[0] = None
    monkeypatch.setattr(converter, "_read_header", lambda _: scan)
    monkeypatch.setattr(converter, "RawSweep", fake_sweep)
    watcher.poll()
    assert not list(out.glob("*.nxs"))
    assert "Cannot process" in caplog.text


def test_unreadable_sweep_does_not_block_completed_sweeps(tmp_path, monkeypatch):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    watcher = converter.Converter(raw, out, 0, "non-dispersive", ZoneInfo("UTC"))
    header = raw / "20260101-000001_new_0001.mtrx"
    header.write_bytes(b"header")
    one, two = raw / "one", raw / "two"
    one.write_bytes(b"one")
    two.write_bytes(b"incomplete")
    scan = fake_scan(header, [one, two])
    monkeypatch.setattr(converter, "_read_header", lambda _: scan)

    def read_sweep(path):
        if path == two:
            raise ValueError("not finished")
        return fake_sweep(path)

    monkeypatch.setattr(converter, "RawSweep", read_sweep)
    watcher.poll()
    with h5py.File(next(out.glob("*.nxs"))) as f:
        assert len(f) == 1


@pytest.mark.parametrize("failure", ["missing", "unreadable"])
def test_convert_existing_exports_complete_scans_and_reports_failures(
    tmp_path, monkeypatch, caplog, failure
):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    good = raw / "20260101-000001_good_0001.mtrx"
    bad = raw / "20260101-000002_bad_0001.mtrx"
    good.write_bytes(b"header")
    bad.write_bytes(b"header")
    good_sweep, bad_sweep = raw / "good-sweep", raw / "bad-sweep"
    good_sweep.write_bytes(b"data")
    if failure == "unreadable":
        bad_sweep.write_bytes(b"data")
    scans = {good: fake_scan(good, [good_sweep]), bad: fake_scan(bad, [bad_sweep])}
    monkeypatch.setattr(converter, "_read_header", lambda path: scans[path])

    def read_sweep(path):
        if path == bad_sweep:
            raise ValueError("unreadable")
        return fake_sweep(path)

    monkeypatch.setattr(converter, "RawSweep", read_sweep)
    status = main(
        [
            "convert",
            str(raw),
            str(out),
            "--timezone",
            "UTC",
            "--collection-scheme",
            "non-dispersive",
            "--settle-seconds",
            "0",
        ]
    )
    assert status == 1
    files = list(out.glob("*.nxs"))
    assert len(files) == 1
    with h5py.File(files[0]) as f:
        assert good.name in f["entry_1/title"].asstr()[()]
        assert "sample" not in f["entry_1"]
    assert "Cannot convert" in caplog.text


def test_convert_command_succeeds_for_existing_scan(tmp_path, monkeypatch):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    header = raw / "20260101-000001_existing_0001.mtrx"
    sweep = raw / "sweep"
    header.write_bytes(b"header")
    sweep.write_bytes(b"data")
    monkeypatch.setattr(converter, "_read_header", lambda _: fake_scan(header, [sweep]))
    monkeypatch.setattr(converter, "RawSweep", fake_sweep)
    assert (
        main(
            [
                "convert",
                str(raw),
                str(out),
                "--timezone",
                "UTC",
                "--collection-scheme",
                "non-dispersive",
                "--settle-seconds",
                "0",
            ]
        )
        == 0
    )
    assert len(list(out.glob("*.nxs"))) == 1


def test_module_cli_reports_conversion_errors(tmp_path):
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir()
    (raw / "20260101-000001_bad_0001.mtrx").write_bytes(b"invalid")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scienta_mtrx_to_nexus.nx_converter",
            "convert",
            str(raw),
            str(out),
            "--timezone",
            "UTC",
            "--collection-scheme",
            "non-dispersive",
            "--settle-seconds",
            "0",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "Cannot convert" in result.stderr


def measurement(directory: Path) -> Path:
    header = directory / "20260101-000001_example_0001.mtrx"
    sweep_path = directory / "sweep"
    scan = fake_scan(header, [sweep_path])
    result = directory / "scan-test.nxs"
    converter._write_scan(
        result, header, scan, [(0, fake_sweep(sweep_path))], "non-dispersive", ZoneInfo("UTC")
    )
    return result


def test_nexus_reader_resolves_signals_and_axes(tmp_path):
    with nx.nxload(measurement(tmp_path)) as root:
        entry = root["entry_1"]
        assert isinstance(entry, nx.NXentry)
        assert isinstance(entry.instrument.electronanalyzer, nx.NXelectronanalyzer)
        np.testing.assert_array_equal(entry.data.nxsignal.nxdata, [128, 128])
        assert entry.data.nxsignal.units == "counts"
        sweep_index, energy = entry.sweeps.nxaxes
        np.testing.assert_array_equal(sweep_index.nxdata, [1])
        np.testing.assert_array_equal(energy.nxdata, [0, 1])
        assert energy.units == "eV"


def test_associated_file_matches_nxxps_definition(tmp_path):
    scan = measurement(tmp_path)
    with h5py.File(scan, "r+") as xps:
        entry = xps["entry_1"]
        assert "sample" not in entry
        sample = entry.create_group("sample")
        sample.attrs["NX_class"] = "NXsample"
        sample.create_dataset("name", data="Gold")
        sample.create_dataset("chemical_formula", data="Au")
        sample.create_dataset("custom_sample_id", data="sample-123")
        # Allow an undocumented NXsample field only during permissive validation.
        assert validate_hdf_group_against("NXxps", entry, str(scan), True)
        del sample["custom_sample_id"]
        assert validate_hdf_group_against("NXxps", entry, str(scan), False)


def test_unsupported_transmission_mode_rejected(tmp_path):
    header = tmp_path / "20260101-000001_example_0001.mtrx"
    sweep_path = tmp_path / "sweep"
    scan = fake_scan(header, [sweep_path])
    scan.sweep_settings[0][0]["Transmission_Mode"]["value"] = 1
    result = tmp_path / "scan.nxs"
    with pytest.raises(ValueError, match="Unsupported transmission mode"):
        converter._write_scan(
            result,
            header,
            scan,
            [(0, fake_sweep(sweep_path))],
            "non-dispersive",
            ZoneInfo("UTC"),
        )
    assert not result.exists()

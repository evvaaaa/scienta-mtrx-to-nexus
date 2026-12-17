"""Reconstruct a kinetic-energy spectrum from the Matrix detector channels."""

import numpy as np

from ..raw_mtrx_parser import RawSweep, ScanParameter


def reconstruct(
    sweep: RawSweep, settings: dict[str, ScanParameter], channels: dict[str, ScanParameter]
) -> tuple[np.ndarray, np.ndarray]:
    """Apply channel dispersion and gain and bin onto the nominal kinetic-energy grid."""

    def value(record: dict[str, ScanParameter], key: str) -> object:
        return record[key]["value"]

    def number(record: dict[str, ScanParameter], key: str) -> float:
        raw = value(record, key)
        if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
            raise ValueError(f"{key} must be a number")
        result = float(raw)
        if not np.isfinite(result):
            raise ValueError(f"{key} must be finite")
        return result

    start = number(settings, "Start_Energy")
    end = number(settings, "End_Energy")
    step = abs(number(settings, "Step_Energy"))
    pass_energy = number(settings, "Transmission_Value")
    if step <= 0 or start == end or pass_energy <= 0 or sweep.POINTS_PLANNED <= 1:
        raise ValueError("Invalid energy grid or planned point count")
    if len(sweep.SCAN_DATA) % 128:
        raise ValueError("Sweep does not contain whole 128-channel detector rows")
    enabled = np.array([bool(value(settings, f"Enable_Channel.{i}")) for i in range(128)])
    dispersion = np.array([number(channels, f"Dispersion_Factor.{i}") for i in range(128)])
    gain = np.array([number(channels, f"Normalisation_Factor.{i}") for i in range(128)])
    if not enabled.any() or not np.isfinite(dispersion).all() or not np.isfinite(gain).all():
        raise ValueError("Invalid channel calibration")
    if np.any(gain[enabled] <= 0):
        raise ValueError("Invalid enabled-channel normalisation")

    lo, hi = sorted((start, end))
    count = int(round((hi - lo) / step)) + 1
    if count < 2 or count > 20000:
        raise ValueError(f"Unsupported energy grid with {count} bins")
    direction = 1 if end > start else -1
    planned_rows = max(round((sweep.POINTS_PLANNED - 1) / 128), count)
    first = start - direction * (planned_rows - count) / 2 * step
    matrix = sweep.SCAN_DATA.reshape(-1, 128)
    row_energy = first + direction * np.arange(len(matrix)) * step
    energy = row_energy[:, None] + dispersion[enabled][None, :] * pass_energy
    corrected = matrix[:, enabled] / gain[enabled][None, :]
    bins = np.floor((energy - lo) / step + 0.5).astype(np.int64)
    valid = (bins >= 0) & (bins < count)
    total = np.bincount(bins[valid], weights=corrected[valid], minlength=count)
    contributions = np.bincount(bins[valid], minlength=count)
    with np.errstate(divide="ignore", invalid="ignore"):
        intensity = total / contributions * int(enabled.sum())
    intensity[contributions < max(1, int(enabled.sum()) // 4)] = np.nan
    return lo + np.arange(count) * step, intensity

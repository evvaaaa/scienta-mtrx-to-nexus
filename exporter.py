import json
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

from scienta_mtrx_unlock.raw_mtrx_parser import RawScanHeader

IN = Path("/home/a5497/Documents/matrix_conversion/in")
OUT = Path("/home/a5497/Documents/matrix_conversion/out_more_compressed")

for directory in IN, OUT:
    if not directory.exists():
        raise ValueError(f"{directory} does not exist.")
    if not directory.is_dir():
        raise ValueError(f"{directory} is not a directory.")


def parse_matrix_file(path: Path, experiment_index: int, scan_index: int):
    timestamp = header_path.stem.split("_")[0]
    out_file_name = f"{timestamp}-sample_{experiment_index}-scan_{scan_index}"

    scan = RawScanHeader(path)

    start_energies = []
    end_energies = []

    for _, l1 in scan.KRAM.items():
        for d1 in l1:
            if "Start_Energy" in d1:
                start_energies.append(d1["Start_Energy"]["value"])
                end_energies.append(d1["End_Energy"]["value"])

    dataframes = []
    for total_sweep_number, sweep in enumerate(scan.sweeps):
        maybe_region_description = sweep.path.stem.split("--")
        if len(maybe_region_description) != 2:
            raise ValueError(
                f"{sweep.path} does not describe it's sweep and region numbers in the file name."
            )
        maybe_scan_and_sweep = maybe_region_description[-1].split("_")
        if len(maybe_scan_and_sweep) != 2:
            raise ValueError(
                f"{sweep.path} does not describe it's sweep and region numbers in the file name."
            )
        region_number, sweep_number = int(maybe_scan_and_sweep[0]), int(maybe_scan_and_sweep[1])

        start_energy, end_energy = (
            start_energies[total_sweep_number],
            end_energies[total_sweep_number],
        )
        counts = sweep.SCAN_DATA
        energies = np.linspace(start_energy, end_energy, num=sweep.POINTS_PLANNED)[
            0 : len(counts)
        ].copy()

        dataframes.append(
            (region_number, sweep_number, pd.DataFrame({"energy": energies, "counts": counts}))
        )

    out_header = {
        "APEE": scan.APEE,
        # "CORP": scan.CORP,
        "KRAM": scan.KRAM,
        # "SPXE": scan.SPXE,
    }
    with (OUT / f"{out_file_name}.json").open("w+") as new_file:
        json.dump(out_header, new_file, indent=4)

    for region_number, sweep_number, dataframe in dataframes:
        out_path = OUT / f"{out_file_name}-region_{region_number}-sweep_{sweep_number}.h5"
        with h5py.File(str(out_path), "w") as h5f:
            grp = h5f.create_group("data")
            grp.create_dataset(
                "energy",
                data=dataframe["energy"].to_numpy(),
                compression="gzip",
                compression_opts=9,
                shuffle=True,
            )

            grp.create_dataset(
                "counts",
                data=dataframe["counts"].to_numpy(),
                compression="gzip",
                compression_opts=9,
                shuffle=True,
            )


# Sort lexographic, this should pick up on the date in the name of the file
# and give us it in time order.
print("Fetching all matrix files... ", end="")
ALL_MTRX_FILES = sorted(IN.rglob("*.mtrx"))
print(f"found {len(ALL_MTRX_FILES)} .mtrx header files.")
previous_sample_name = None
current_sample_index = 0
current_scan_index = 0

for i, header_path in enumerate(ALL_MTRX_FILES):
    print(f"Scan {i}/{len(ALL_MTRX_FILES)}:", header_path)
    maybe_first_split = header_path.stem.split("_", maxsplit=1)
    if len(maybe_first_split) != 2:
        print(f"{header_path} does not have the date prefix... skipping it.")
    date_prefix, name_without_date_prefix = maybe_first_split

    maybe_date_and_time = date_prefix.split("-")
    if len(maybe_date_and_time) != 2 or not all(x.isnumeric() for x in maybe_date_and_time):
        print(f"{header_path} does not have the date prefix... skipping it.")
        continue
    if name_without_date_prefix != previous_sample_name:
        current_sample_index += 1
        previous_sample_name = name_without_date_prefix
        current_scan_index = 0
    current_scan_index += 1
    try:
        parse_matrix_file(header_path, current_sample_index, current_scan_index)
    except Exception as exception:
        print(f"Could not parse scan {header_path}, raised {str(exception)}... skipping it")

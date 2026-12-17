# scienta-mtrx-unlock

A utility/library for parsing scienta omicron .mtrx files

## NXxps conversion service

Install this package with Python 3.12 or newer:

```sh
pip install .
mkdir -p /path/to/nexus-output
```

Watch for new scans. The collection-scheme is required because it's not provided through mtrx files.

```sh
python -m scienta_mtrx_unlock.nx_converter service /path/to/matrix /path/to/nexus-output \
  --collection-scheme non-dispersive --timezone Europe/Berlin --settle-seconds 5
```

Convert existing scans once:

```sh
python -m scienta_mtrx_unlock.nx_converter convert /path/to/matrix /path/to/nexus-output \
  --collection-scheme non-dispersive --timezone Europe/Berlin --settle-seconds 5
```

The installed `argus-converter` command accepts the same arguments. Both modes require the
actual analyser collection scheme (`non-dispersive`, `angular dispersive`, `spatial
dispersive`, or `momentum dispersive`) and the instrument's IANA timezone. Ambiguous or
nonexistent local times are rejected. `--settle-seconds` is configurable in both modes;
`--poll-seconds` is configurable in service mode.

The service uses [nexusformat](https://pypi.org/project/nexusformat/) to write one
`.nxs` file per Matrix header and one NXentry per acquisition group.
Consecutive files named `<prefix>--<group>_<repeat>.Detector_Region_mtrx` are grouped
when the prefix and group match, repeat numbers increase, and the acquisition settings,
channel calibration and planned point count agree. Unrecognized names stay separate.

The files are incomplete NXxps records until an NXsample is supplied.

Run the converter tests with `pip install '.[test]'` and `pytest tests/test_nx_converter.py`.

[![Python Version](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Linting: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)<!-- Project badges hosted on codebase.helmholtz.cloud -->
[![Latest Release](https://codebase.helmholtz.cloud/eva.lott/scienta-mtrx-unlock/-/badges/release.svg)](https://codebase.helmholtz.cloud/eva.lott/scienta-mtrx-unlock/-/releases)
[![coverage report](https://codebase.helmholtz.cloud/eva.lott/scienta-mtrx-unlock/badges/main/coverage.svg)](https://codebase.helmholtz.cloud/eva.lott/scienta-mtrx-unlock/-/commits/main)
[![pipeline status](https://codebase.helmholtz.cloud/eva.lott/scienta-mtrx-unlock/badges/main/pipeline.svg)](https://codebase.helmholtz.cloud/eva.lott/scienta-mtrx-unlock/-/commits/main)

## Contributing

Please see the [CONTRIBUTING.md](CONTRIBUTING.md) file for contribution guidelines.

<!-- Developer documentation placeholder
Place developer documentation in the `docs/` directory when using Sphinx,
or in this file for smaller projects, and follow the steps in the Documentation page. 
See CONTRIBUTING.md for more details.
-->

## 📄 License

This project is licensed under the MIT License.

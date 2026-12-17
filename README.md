[![CI](https://github.com/evvaaaa/scienta-mtrx-to-nexus/actions/workflows/ci.yml/badge.svg)](https://github.com/evvaaaa/scienta-mtrx-to-nexus/actions/workflows/ci.yml)
[![Python Version](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Linting: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

# scienta-mtrx-to-nexus

Parse Scienta Omicron MATRIX files and convert spectroscopy scans to NeXus NXxps files.

[Source](https://github.com/evvaaaa/scienta-mtrx-to-nexus) · [Releases](https://github.com/evvaaaa/scienta-mtrx-to-nexus/releases) · [Issues](https://github.com/evvaaaa/scienta-mtrx-to-nexus/issues)

## NXxps conversion service

Install this package with Python 3.12 or newer:

```sh
pip install .
mkdir -p /path/to/nexus-output
```

Watch for new scans. The collection-scheme is required because it's not provided through mtrx files.

```sh
python -m scienta_mtrx_to_nexus.nx_converter service /path/to/matrix /path/to/nexus-output \
  --collection-scheme non-dispersive --timezone Europe/Berlin --settle-seconds 5
```

Convert existing scans once:

```sh
python -m scienta_mtrx_to_nexus.nx_converter convert /path/to/matrix /path/to/nexus-output \
  --collection-scheme non-dispersive --timezone Europe/Berlin --settle-seconds 5
```

The installed `argus-converter` and `scienta-mtrx-to-nexus` commands accept the same
arguments. Run `python -m scienta_mtrx_to_nexus --version` to check the installed version.
Both modes require the actual analyser collection scheme
(`non-dispersive`, `angular dispersive`, `spatial
dispersive`, or `momentum dispersive`) and the instrument's IANA timezone. Ambiguous or
nonexistent local times are rejected. `--settle-seconds` is configurable in both modes;
`--poll-seconds` is configurable in service mode.

The service uses [nexusformat](https://pypi.org/project/nexusformat/) to write one
`.nxs` file per Matrix header and one NXentry per acquisition group.
Consecutive files named `<prefix>--<group>_<repeat>.Detector_Region_mtrx` are grouped
when the prefix and group match, repeat numbers increase, and the acquisition settings,
channel calibration and planned point count agree. Unrecognized names stay separate.

The files are incomplete NXxps records until an NXsample is supplied.

## Running with Docker

Build from the repository root. Mount the instrument directory read-only and a
separate writable directory for the NeXus files. Replace the paths, collection
scheme, and timezone with your instrument's settings.

```sh
docker build -t scienta-mtrx-to-nexus:local .
mkdir -p /path/to/nexus-output
docker run --init --rm --name scienta-mtrx-to-nexus \
  --user "$(id -u):$(id -g)" \
  --mount type=bind,src=/path/to/matrix,dst=/input,readonly \
  --mount type=bind,src=/path/to/nexus-output,dst=/output \
  scienta-mtrx-to-nexus:local \
  --collection-scheme non-dispersive --timezone Europe/Berlin
```

The image starts the watcher directly. Add `--include-existing` to process scans
already present at startup. Stop it with `docker stop scienta-mtrx-to-nexus`.
The image defaults to UID/GID 10001:10001; the example uses your host IDs so the
service can write to your output directory.

For versioned builds, pass `--build-arg VERSION=1.2.3` with the actual package
version. Without it, the NeXus creator version is `0+unknown`.

## Development

See the [contributing guide](.github/CONTRIBUTING.md) for setup, tests, and releases.

## License

This project is licensed under the [MIT License](LICENSE).

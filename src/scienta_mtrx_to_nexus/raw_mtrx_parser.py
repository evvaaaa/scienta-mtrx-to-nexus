from __future__ import annotations

import struct
from io import SEEK_END, BufferedReader
from pathlib import Path
from typing import Any, TypedDict

import numpy as np

SCAN_HEADER_SUFFIX = "_0001.mtrx"
"""For some reason this was chosen as the file suffix to indicate a scan header."""

SCAN_HEADER_EMPTY_BYTES = 12
"""There are 12 empty bytes after a block specifier."""


def _read_string(reader: BufferedReader) -> str:
    # Strings are stored in a struct specifying length.
    length = struct.unpack("<L", reader.read(4))[0]
    if length == 0:
        return ""
    s = reader.read(length * 2).decode("utf-16")
    return s


def _read_value(reader: BufferedReader) -> Any:
    datatype = reader.read(4)
    if datatype == b"BUOD":
        return struct.unpack("<d", reader.read(8))[0]
    elif datatype == b"GNOL":
        return struct.unpack("<L", reader.read(4))[0]
    elif datatype == b"LOOB":
        return bool(struct.unpack("<L", reader.read(4))[0] > 0)
    elif datatype == b"GRTS":
        return _read_string(reader)

    raise ValueError(f"Unknown datatype {datatype.decode()} specified in file.")


class MatrixParameter(TypedDict):
    object_name: str
    parameter_name: str
    unit: str
    value: Any


class ScanParameter(TypedDict):
    value: Any
    unit: str


def _assert_header(reader: BufferedReader, byte_string: bytes, path: Path) -> None:
    if (read := reader.read(len(byte_string))) != byte_string:
        raise ValueError(
            f"Expected a header of {byte_string.decode()} in {path}, received {read.decode()}"
        )


class RawSweep:
    def __init__(self, path: Path) -> None:
        if not path.exists():
            raise ValueError(f"{path} referenced in a scan header could not be found.")
        self.path = path

        with self.path.open(mode="rb") as reader:
            _assert_header(reader, b"ONTMATRX", self.path)
            self._parse_file(reader)

    def _parse_file(self, reader: BufferedReader) -> None:
        _assert_header(reader, b"0101", self.path)
        _assert_header(reader, b"TLKB", self.path)

        self.TIMESTAMP = reader.read(8)

        _assert_header(reader, b"\x00\x00\x00\x00\x00\x00\x00\x00", self.path)
        _assert_header(reader, b"CSED", self.path)

        scan_info = struct.unpack("<15L", reader.read(60))
        self.POINTS_PLANNED, points_measured = scan_info[6], scan_info[7]

        _assert_header(reader, b"ATAD", self.path)
        reader.read(4)

        self.SCAN_DATA = np.array(
            struct.unpack(f"<{(points_measured)}l", reader.read(points_measured * 4))
        )

        # Check that we're finished.
        position = reader.tell()
        reader.seek(0, SEEK_END)
        if reader.tell() - position != 0:
            raise RuntimeError(
                f"Unknown additional data stored in {self.path}, "
                "this file does not match the expected format."
            )


class RawScanHeader:
    def __init__(self, path: Path) -> None:
        if not path.exists():
            raise ValueError(f"{path} does not exist.")
        self.path = path

        self.domp: list[MatrixParameter] = []
        self.FERB: list[Path] = []
        self.SPXE: dict = {}
        self.APEE: dict = {}
        self.KRAM: dict[str, list[dict[str, ScanParameter]]] = {}
        self.CORP: list[dict[str, str]] = []  # No idea what this is meant to be

        with path.open(mode="rb") as reader:
            _assert_header(reader, b"ONTMATRX", self.path)

            self._parse_file(reader)
        self.sweeps = [RawSweep(scan_path) for scan_path in self.FERB]

    def _parse_file(self, reader: BufferedReader) -> None:
        self.version = str(reader.read(4))
        block_name = str(reader.read(4).decode())
        while len(block_name) >= 4:
            self._read_block(reader, block_name)
            block_name = str(reader.read(4).decode())

    def _read_domp(self, reader: BufferedReader) -> None:
        """A log of a parameter and if it was changed."""
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        object_name = _read_string(reader)
        property_name = _read_string(reader)
        unit = _read_string(reader)
        _assert_header(reader, b"\x00\x00\x00\x00", self.path)
        value = _read_value(reader)
        self.domp.append(
            MatrixParameter(
                object_name=object_name, parameter_name=property_name, unit=unit, value=value
            )
        )

    def _read_corp(self, reader: BufferedReader) -> None:
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        a = _read_string(reader)
        b = _read_string(reader)
        self.CORP.append({"a": a, "b": b})

    def _read_ferb(self, reader: BufferedReader) -> None:
        """A log of a file which was generated."""
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        # The path of the scan is always in the same directory as the header file.
        self.FERB.append(self.path.parent / Path(_read_string(reader)))

    def _read_spxe(self, reader: BufferedReader) -> None:
        """Gices the operations for this scan."""
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        sub_parameters = {}

        _assert_header(reader, b"LNEG", self.path)

        struct.unpack("<L", reader.read(4))[0]  # We don't care about size here.
        a = _read_string(reader)
        b = _read_string(reader)
        c = _read_string(reader)
        sub_parameters["LNEG"] = {"a": a, "b": b, "c": c}

        _assert_header(reader, b"TSNI", self.path)

        struct.unpack("<L", reader.read(4))[0]  # We don't care about size here.
        number = struct.unpack("<L", reader.read(4))[0]
        tsni = []
        for _ in range(number):
            a = _read_string(reader)
            b = _read_string(reader)
            c = _read_string(reader)
            count = struct.unpack("<L", reader.read(4))[0]

            pa = []
            for _ in range(count):
                x = _read_string(reader)
                y = _read_string(reader)
                pa.append({"a": x, "b": y})
            tsni.append({"a": a, "b": b, "c": c, "content": pa})

        sub_parameters["TSNI"] = tsni  # type: ignore

        _assert_header(reader, b"SXNC", self.path)

        struct.unpack("<L", reader.read(4))[0]  # We don't care about size here.
        count = struct.unpack("<L", reader.read(4))[0]
        sxnc = []
        for _ in range(count):
            a = _read_string(reader)
            b = _read_string(reader)
            k = struct.unpack("<L", reader.read(4))[0]
            kk = []
            for _ in range(k):
                x = _read_string(reader)
                y = _read_string(reader)
                kk.append((x, y))
            sxnc.append((a, b, kk))
        sub_parameters["sxnc"] = sxnc  # type: ignore
        if self.SPXE:
            raise ValueError("Received two `SPXE` listings... this should be impossible.")
        self.SPXE = sub_parameters

    def _read_apee(self, reader: BufferedReader) -> None:
        """Log of paramter configuration at the start of the scan."""
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        count = struct.unpack("<L", reader.read(4))[0]
        sub_parameters = {"count": count}
        for _ in range(count):
            object_name = _read_string(reader)
            number_of_paramters = struct.unpack("<L", reader.read(4))[0]
            object_parameters = {}
            for _ in range(number_of_paramters):
                parameter_name = _read_string(reader)
                unit = _read_string(reader)
                reader.read(4)  # Random 4 byte break. God I hate matrix.
                value = _read_value(reader)  # parameter value
                object_parameters[parameter_name] = {"unit": unit, "value": value}
            sub_parameters[object_name] = object_parameters
        if self.APEE:
            raise ValueError(
                "Received two `APEE` initial configurations... this should be impossible."
            )
        self.APEE = sub_parameters

    def _read_kram(self, reader: BufferedReader) -> None:
        _ = struct.unpack("<L", reader.read(4))[
            0
        ]  # A unix timestamp, I think this isn't needed, basically.
        reader.read(4)

        parameters = {}

        kram_name, *kram_parameters = _read_string(reader).split(";")
        if not kram_parameters:
            return
        for raw_parameter in kram_parameters:
            split_parameters = raw_parameter.split(",")
            if len(split_parameters) != 4:
                continue
            name, raw_value, unit, raw_type = split_parameters
            value: Any
            match raw_type:
                case "Double":
                    value = float(raw_value)
                case "Boolean":
                    value = True if raw_value == "true" else False
                case "String":
                    value = raw_value
                case "Enumeration":
                    value = int(raw_value)
                case _:
                    raise ValueError(f"Unknown type '{raw_type}' in kram in {self.path}")
            if name in parameters:
                raise ValueError(
                    f"Received two {name} in the same cram {kram_name} in {self.path}."
                )
            parameters[name] = ScanParameter(value=value, unit=unit)
        all_parameters = self.KRAM.get(kram_name, [])
        all_parameters.append(parameters)
        self.KRAM[kram_name] = all_parameters

    def _read_block(self, reader: BufferedReader, block_name: str) -> None:
        block_size = struct.unpack("<L", reader.read(4))[0] + 8
        block_position = reader.tell()  # store the file position of the block
        match block_name:
            case "DOMP":
                self._read_domp(reader)
            # case "CORP":
            #     self._read_corp(reader)
            case "FERB":
                self._read_ferb(reader)
            case "SPXE":
                self._read_spxe(reader)
            case "APEE":
                self._read_apee(reader)
            case "CORP":
                self._read_corp(reader)
            case "ATEM":
                ...
            case "DPXE":
                ...
            case "QESF":
                ...
            case "ICNI":
                ...
            case "KRAM":
                self._read_kram(reader)
            case "WEIV":
                ...
            case "YSCC":
                ...
            case "DEOE":
                ...
            # There are a bunch here I won't bother trying to decypher.
            case _:
                raise ValueError(f"Unknown block name '{block_name}' found in '{self.path}'.")
        reader.seek(block_position)
        reader.read(block_size)

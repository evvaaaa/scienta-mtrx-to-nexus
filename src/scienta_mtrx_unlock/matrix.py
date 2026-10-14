from __future__ import annotations
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path
from typing import Any
import numpy as np
from .logger import LOGGER
import struct
import os, sys
import re
import copy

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


def _read_value(reader) -> Any:
    datatype = reader.read(4)
    if datatype == b"BUOD":
        return struct.unpack("<d", reader.read(8))[0]
    elif datatype == b"GNOL":
        return struct.unpack("<L", reader.read(4))[0]
    elif datatype == b"LOOB":
        return bool(struct.unpack("<L", reader.read(4))[0] > 0)
    elif datatype == b"GRTS":
        return _read_string(reader)

    raise ValueError(f"Unknown datatype {datatype} specified in file.")


@dataclass
class ParameterChanged:
    object_name: str
    parameter_name: str
    unit: str
    value: Any


class _RawScanHeader:
    def __init__(self, path: Path) -> None:
        if not path.exists():
            raise ValueError(f"{path} does not exist.")
        self.path = path

        self.parameters_changed: list[ParameterChanged] = []
        self.data_files: list[Path] = []
        self.parameter_listing: dict | None = None
        self.parameter_configuration: dict | None = None

        with path.open(mode="rb") as reader:
            if reader.read(8) != b"ONTMATRX":
                raise ValueError(f"{path} exists but it has an unknown header.")

            return self._parse_file(reader)

    def _parse_file(self, reader: BufferedReader) -> None:
        self.version = str(reader.read(4))
        LOGGER.info(self.version)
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
        reader.read(4)
        value = _read_value(reader)
        self.parameters_changed.append(ParameterChanged(object_name, property_name, unit, value))

    # def _read_corp(self, reader: BufferedReader):
    #     reader.read(SCAN_HEADER_EMPTY_BYTES)
    #     a = _read_string(reader)
    #     b = _read_string(reader)
    #     return {"a": a, "b": b}

    def _read_ferb(self, reader: BufferedReader):
        """A log of a file which was generated."""
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        self.data_files.append(Path(_read_string(reader)))

    def _read_spxe(self, reader: BufferedReader) -> None:
        """Gices the operations for this scan."""
        reader.read(SCAN_HEADER_EMPTY_BYTES)
        sub_parameters = {}

        if reader.read(4) != b"LNEG":
            raise ValueError(
                "Incorrectly specified `SPXE`. There should be a `LNEG` sub block here."
            )

        struct.unpack("<L", reader.read(4))[0]  # We don't care about size here.
        a = _read_string(reader)
        b = _read_string(reader)
        c = _read_string(reader)
        sub_parameters["LNEG"] = {"a": a, "b": b, "c": c}

        if reader.read(4) != b"TSNI":
            raise ValueError(
                "Incorrectly specified `SPXE`. There should be a `TNSI` sub block here."
            )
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

        sub_parameters["TSNI"] = tsni

        if reader.read(4) != b"SXNC":
            raise ValueError(
                "Incorrectly specified `SPXE`. There should be a `SXNC` sub block here."
            )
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
        sub_parameters["sxnc"] = sxnc
        if self.parameter_listing:
            raise ValueError("Received two `SPXE` listings... this should be impossible.")
        self.parameter_listing = sub_parameters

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
        if self.parameter_configuration:
            raise ValueError(
                "Received two `APEE` initial configurations... this should be impossible."
            )
        self.parameter_configuration = sub_parameters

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
            # There are a bunch here I won't bother trying to decypher.
            # case _:
            #     raise ValueError(f"Unknown block name '{block_name}' found in '{self.path}'.")
        reader.seek(block_position)
        reader.read(block_size)

    def getSTSparams(self, ID, num=1, ext="I"):
        if not ID in self.IDs:
            return None, None
        I = "%s--%i_%i.%s(V)_mtrx" % (self.IDs[ID]["root"], ID, num, ext)
        if not I in self.images:
            return None
        return self.images[I]

    def getSTS(self, ID, num=1, ext="I", params=False):
        """
        Get a spectroscopy file xxxx-ID_num.I(V)_mtrx
        """
        IM = self.getSTSparams(ID, num, ext)
        if IM == None:
            return None
        v1 = IM["Spectroscopy"]["Device_1_Start"][
            "value"
        ]  # Get the start voltage used for the scan
        v2 = IM["Spectroscopy"]["Device_1_End"]["value"]  # Get the end voltage for the scan
        I = "%s--%i_%i.%s(V)_mtrx" % (self.IDs[ID]["root"], ID, num, ext)
        ImagePath = self.Path + "/" + I
        if not os.path.exists(ImagePath):
            return None
        ff = open(ImagePath, "rb")  # read the STS file
        if ff.read(8) != b"ONTMATRX":
            print("ERROR: Invalid STS format")
            sys.exit(1)
        if ff.read(4) != b"0101":
            print("ERROR: Invalid STS version")
            sys.exit(2)
        t = ff.read(4)  # TLKB header
        ff.read(8)  # timestamp
        ff.read(8)  # Skip 8bytes (??? unknown data. Usualy it's = 00 00 00 00 00 00 00 00)
        t = ff.read(4)  # CSED header
        ss = struct.unpack(
            "<15L", ff.read(60)
        )  # 15 uint32. ss[6] and ss[7] store the size of the points. ([6] is what was planned and [7] what was actually recorded)
        # ss[6] should be used to reconstruct the X-axis and ss[7] to read the binary data
        if ff.read(4) != b"ATAD":
            print("ERROR: Data should be here, but aren't. Please debug script")
            sys.exit(3)
        ff.read(4)
        data = np.array(
            struct.unpack("<%il" % (ss[7]), ff.read(ss[7] * 4))
        )  # The data are stored as unsigned LONG

        # Reconstruct the x-axis. Take the start and end volatege (v1,v2) with the correct number of points and pad it to the data length. Padding is in 'reflect' mode in the case of Forward/backward scans.
        X = np.linspace(v1, v2, int(IM["Spectroscopy"]["Device_1_Points"]["value"]))
        if len(X) < ss[6]:
            X = np.concatenate((X, X[::-1]))

        if len(data) < len(X):
            data = np.concatenate((data, [np.nan] * (len(X) - len(data))))
        if params:
            return X, data, IM
        return X, data


class Matrix:
    """
    Class to read and convert mtrx files.
    """

    def __init__(
        self, data_directory: Path
    ):  # Give the Path of the folder containing all the mtrx files
        # Read PATH and open file
        if not data_directory.exists():
            raise ValueError(f"{data_directory} does not exist.")
        if not data_directory.is_dir():
            raise ValueError(f"{data_directory} is not a directory.")

        self.fp = None  # file variable
        scan_header_files = [
            p for p in data_directory.iterdir() if p.name.endswith(SCAN_HEADER_SUFFIX)
        ]
        scan_files = [_RawScanHeader(p) for p in scan_header_files]
        from pprint import pprint

        print("======")
        pprint(scan_files[0].parameters_changed)
        print("======")
        pprint(scan_files[0].parameter_configuration)

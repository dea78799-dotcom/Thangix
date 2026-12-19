"""Bounded, dependency-free path and CSV helpers for Thangix."""
import csv as csv_module
import io
import posixpath

from .stdlib import (
    MAX_COLLECTION_ITEMS,
    MAX_STRING_LENGTH,
    StandardLibraryError,
    _arity,
    _array,
    _string,
)


MAX_PATH_LENGTH = 4096
MAX_CSV_CELLS = MAX_COLLECTION_ITEMS


def _path_value(name, value):
    _string(name, value)
    if len(value) > MAX_PATH_LENGTH or "\\x00" in value:
        raise StandardLibraryError(
            f"{name}() path exceeds the supported limit or contains a null byte",
            code="E3009" if len(value) > MAX_PATH_LENGTH else "E3004",
            hint=f"Pass a path with at most {MAX_PATH_LENGTH} characters and no null bytes.",
        )


def _path(name, args):
    if name == "join":
        _arity("path.join", args, 1, 16)
        for value in args:
            _path_value("path.join", value)
        result = posixpath.normpath(posixpath.join(*args))
    elif name in ("basename", "dirname", "extname", "normalize", "is_absolute"):
        _arity(f"path.{name}", args, 1)
        value = args[0]
        _path_value(f"path.{name}", value)
        if name == "basename":
            result = posixpath.basename(value.rstrip("/"))
        elif name == "dirname":
            result = posixpath.dirname(value.rstrip("/")) or ("/" if value.startswith("/") else ".")
        elif name == "extname":
            base = posixpath.basename(value.rstrip("/"))
            dot = base.rfind(".")
            result = base[dot:] if dot > 0 else ""
        elif name == "normalize":
            result = posixpath.normpath(value)
        else:
            return value.startswith("/")
    else:
        raise StandardLibraryError(
            f"Unknown path function '{name}'",
            code="E3001",
            hint="Use path.join(), basename(), dirname(), extname(), normalize(), or is_absolute().",
        )
    if len(result) > MAX_PATH_LENGTH:
        raise StandardLibraryError(
            "path result exceeds 4096 character limit",
            code="E3009",
            hint="Keep the normalized path at or below 4096 characters.",
        )
    return result


def _csv(name, args):
    if name == "parse":
        _arity("csv.parse", args, 1, 2)
        _string("csv.parse", args[0])
        delimiter = args[1] if len(args) == 2 else ","
        if len(args) == 2:
            _string("csv.parse", delimiter)
        if len(delimiter) != 1 or delimiter in "\r\n\x00":
            raise StandardLibraryError(
                "csv.parse() delimiter must be one non-newline character",
                code="E3004" if type(delimiter) is str else "E3003",
                hint="Pass a delimiter containing exactly one non-newline character.",
            )
        if len(args[0]) > MAX_STRING_LENGTH:
            raise StandardLibraryError(
                "csv.parse() input exceeds 1000000 character limit",
                code="E3009",
                hint="Parse CSV text no larger than 1000000 characters.",
            )
        try:
            reader = csv_module.reader(io.StringIO(args[0], newline=""), delimiter=delimiter, strict=True)
            rows = []
            cells = 0
            for row in reader:
                cells += len(row)
                if len(rows) >= MAX_COLLECTION_ITEMS or cells > MAX_CSV_CELLS:
                    raise StandardLibraryError(
                        "csv.parse() result exceeds 100000 item limit",
                        code="E3009",
                        hint="Keep CSV output at or below 100000 total cells.",
                    )
                rows.append(row)
            return rows
        except csv_module.Error as error:
            raise StandardLibraryError(
                f"csv.parse(): invalid CSV ({error})",
                code="E3006",
                hint="Check quoting, escaping, and delimiter consistency.",
            ) from None

    if name == "stringify":
        _arity("csv.stringify", args, 1, 2)
        rows = args[0]
        _array("csv.stringify", rows)
        delimiter = args[1] if len(args) == 2 else ","
        if len(args) == 2:
            _string("csv.stringify", delimiter)
        if len(delimiter) != 1 or delimiter in "\r\n\x00":
            raise StandardLibraryError(
                "csv.stringify() delimiter must be one non-newline character",
                code="E3004" if type(delimiter) is str else "E3003",
                hint="Pass a delimiter containing exactly one non-newline character.",
            )
        if len(rows) > MAX_COLLECTION_ITEMS:
            raise StandardLibraryError(
                "csv.stringify() exceeds 100000 row limit",
                code="E3009",
                hint="Pass no more than 100000 CSV rows.",
            )
        cells = 0
        for row in rows:
            _array("csv.stringify row", row)
            cells += len(row)
            if any(type(cell) is not str for cell in row):
                raise StandardLibraryError(
                    "csv.stringify() cells must be strings",
                    code="E3003",
                    hint="Convert every CSV cell to a string before serialization.",
                )
            if cells > MAX_CSV_CELLS:
                raise StandardLibraryError(
                    "csv.stringify() exceeds 100000 total cell limit",
                    code="E3009",
                    hint="Keep CSV output at or below 100000 total cells.",
                )
        stream = io.StringIO(newline="")
        writer = csv_module.writer(stream, delimiter=delimiter, lineterminator="\n")
        writer.writerows(rows)
        result = stream.getvalue()
        if len(result) > MAX_STRING_LENGTH:
            raise StandardLibraryError(
                "csv.stringify() result exceeds 1000000 character limit",
                code="E3009",
                hint="Keep serialized CSV at or below 1000000 characters.",
            )
        return result

    raise StandardLibraryError(
        f"Unknown csv function '{name}'",
        code="E3001",
        hint="Use csv.parse() or csv.stringify().",
    )

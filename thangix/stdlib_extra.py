"""Bounded, dependency-free path and CSV helpers for Thangix."""
import csv as csv_module
import io
import posixpath
import re

MAX_COLLECTION_ITEMS = 100_000
MAX_STRING_LENGTH = 1_000_000
MAX_PATH_LENGTH = 4096
MAX_CSV_CELLS = MAX_COLLECTION_ITEMS


def _error(message, code, hint):
    from .stdlib import StandardLibraryError
    return StandardLibraryError(message, code=code, hint=hint)


def _arity(name, args, minimum, maximum=None):
    maximum = minimum if maximum is None else maximum
    if not minimum <= len(args) <= maximum:
        expected = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
        raise _error(
            f"{name}() expects {expected} argument(s), got {len(args)}",
            "E3002",
            f"Pass {expected} argument(s) to {name}().",
        )


def _string(name, value):
    if type(value) is not str:
        raise _error(f"{name}() requires a string", "E3003", "Pass a string value.")


def _array(name, value):
    if type(value) is not list:
        raise _error(f"{name}() requires an array", "E3003", "Pass an array value.")


def _path_value(name, value):
    _string(name, value)
    if len(value) > MAX_PATH_LENGTH or "\x00" in value:
        raise _error(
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
        raise _error(
            f"Unknown path function '{name}'",
            code="E3001",
            hint="Use path.join(), basename(), dirname(), extname(), normalize(), or is_absolute().",
        )
    if len(result) > MAX_PATH_LENGTH:
        raise _error(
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
            raise _error(
                "csv.parse() delimiter must be one non-newline character",
                code="E3004" if type(delimiter) is str else "E3003",
                hint="Pass a delimiter containing exactly one non-newline character.",
            )
        if len(args[0]) > MAX_STRING_LENGTH:
            raise _error(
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
                    raise _error(
                        "csv.parse() result exceeds 100000 item limit",
                        code="E3009",
                        hint="Keep CSV output at or below 100000 total cells.",
                    )
                rows.append(row)
            return rows
        except csv_module.Error as error:
            raise _error(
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
            raise _error(
                "csv.stringify() delimiter must be one non-newline character",
                code="E3004" if type(delimiter) is str else "E3003",
                hint="Pass a delimiter containing exactly one non-newline character.",
            )
        if len(rows) > MAX_COLLECTION_ITEMS:
            raise _error(
                "csv.stringify() exceeds 100000 row limit",
                code="E3009",
                hint="Pass no more than 100000 CSV rows.",
            )
        cells = 0
        for row in rows:
            _array("csv.stringify row", row)
            cells += len(row)
            if any(type(cell) is not str for cell in row):
                raise _error(
                    "csv.stringify() cells must be strings",
                    code="E3003",
                    hint="Convert every CSV cell to a string before serialization.",
                )
            if cells > MAX_CSV_CELLS:
                raise _error(
                    "csv.stringify() exceeds 100000 total cell limit",
                    code="E3009",
                    hint="Keep CSV output at or below 100000 total cells.",
                )
        estimated_size = sum(
            len(cell) + 2 * cell.count('"') + 2
            for row in rows for cell in row
        ) + len(rows) + sum(
            max(0, len(row) - 1) for row in rows
        ) * len(delimiter)
        if estimated_size > MAX_STRING_LENGTH:
            raise _error(
                "csv.stringify() result exceeds 1000000 character limit",
                code="E3009",
                hint="Keep serialized CSV at or below 1000000 characters.",
            )
        stream = io.StringIO(newline="")
        writer = csv_module.writer(stream, delimiter=delimiter, lineterminator="\n")
        writer.writerows(rows)
        result = stream.getvalue()
        if len(result) > MAX_STRING_LENGTH:
            raise _error(
                "csv.stringify() result exceeds 1000000 character limit",
                code="E3009",
                hint="Keep serialized CSV at or below 1000000 characters.",
            )
        return result

    raise _error(
        f"Unknown csv function '{name}'",
        code="E3001",
        hint="Use csv.parse() or csv.stringify().",
    )



MAX_REGEX_PATTERN_LENGTH = 256
MAX_REGEX_TEXT_LENGTH = 2048


def _compile_regex(pattern):
    _string("regex pattern", pattern)
    if len(pattern) > MAX_REGEX_PATTERN_LENGTH:
        raise _error(
            "regex pattern exceeds 256 character limit",
            code="E3009",
            hint="Keep regular-expression patterns at or below 256 characters.",
        )

    in_class = False
    escaped = False
    quantifiers = 0
    previous_group_close = False
    for index, char in enumerate(pattern):
        if escaped:
            if char.isdigit() or char in ("g", "k"):
                raise _error(
                    "regex backreferences are not supported",
                    code="E3004",
                    hint="Use explicit matching groups without backreferences.",
                )
            escaped = False
            previous_group_close = False
            continue
        if char == "\\\\":
            escaped = True
            previous_group_close = False
            continue
        if in_class:
            if char == "]":
                in_class = False
            previous_group_close = False
            continue
        if char == "[":
            in_class = True
            previous_group_close = False
            continue
        if char == "(" and index + 1 < len(pattern) and pattern[index + 1] == "?":
            raise _error(
                "regex lookarounds and special groups are not supported",
                code="E3004",
                hint="Use ordinary capturing groups and supported regular-expression operators.",
            )
        if char in "*+?{":
            quantifiers += 1
            if quantifiers > 1 or previous_group_close:
                raise _error(
                    "regex pattern exceeds the safe quantifier subset",
                    code="E3004",
                    hint="Use at most one quantifier, applied to a literal, escape, dot, or character class.",
                )
        previous_group_close = char == ")"
    if escaped or in_class:
        # Let the compiler provide the final syntax diagnostic for incomplete escapes/classes.
        pass
    try:
        return re.compile(pattern)
    except re.error as error:
        raise _error(
            f"invalid regular expression ({error})",
            code="E3004",
            hint="Check the regular-expression syntax and character classes.",
        ) from None


def _regex(name, args):
    arities = {
        "is_match": 2,
        "search": 2,
        "find_all": 2,
        "replace": (3, 4),
    }
    if name not in arities:
        raise _error(
            f"Unknown regex function '{name}'",
            code="E3001",
            hint="Use regex.is_match(), search(), find_all(), or replace().",
        )
    expected = arities[name]
    _arity(f"regex.{name}", args, *expected) if isinstance(expected, tuple) else _arity(f"regex.{name}", args, expected)
    pattern, text = args[0], args[1]
    _string(f"regex.{name} pattern", pattern)
    _string(f"regex.{name} text", text)
    if len(text) > MAX_REGEX_TEXT_LENGTH:
        raise _error(
            "regex input exceeds 2048 character limit",
            code="E3009",
            hint="Process text in chunks of at most 2048 characters.",
        )
    compiled = _compile_regex(pattern)
    if name == "is_match":
        return compiled.search(text) is not None
    if name == "search":
        match = compiled.search(text)
        if match is None:
            return None
        return {
            "match": match.group(0),
            "start": match.start(),
            "end": match.end(),
            "groups": list(match.groups()),
        }
    if name == "find_all":
        matches = [match.group(0) for match in compiled.finditer(text)]
        if len(matches) > MAX_COLLECTION_ITEMS:
            raise _error(
                "regex.find_all() exceeds 100000 match limit",
                code="E3009",
                hint="Use a narrower pattern or shorter input.",
            )
        return matches

    replacement = args[2]
    _string("regex.replace replacement", replacement)
    count = args[3] if len(args) == 4 else 0
    if type(count) is not int:
        raise _error("regex.replace count must be an integer", "E3003", "Pass a non-negative integer replacement count.")
    if count < 0:
        raise _error("regex.replace count cannot be negative", "E3004", "Pass zero for unlimited replacements or a positive count.")
    if count > MAX_COLLECTION_ITEMS:
        raise _error("regex.replace count exceeds 100000 limit", "E3009", "Use a replacement count no greater than 100000.")

    chunks = []
    cursor = 0
    output_length = 0
    replacements = 0
    try:
        for match in compiled.finditer(text):
            if count and replacements >= count:
                break
            expanded = match.expand(replacement)
            prefix = text[cursor:match.start()]
            output_length += len(prefix) + len(expanded)
            if output_length > MAX_STRING_LENGTH:
                raise _error(
                    "regex.replace() result exceeds 1000000 character limit",
                    code="E3009",
                    hint="Keep the replacement result at or below 1000000 characters.",
                )
            chunks.extend((prefix, expanded))
            cursor = match.end()
            replacements += 1
    except re.error as error:
        raise _error(
            f"regex.replace(): invalid replacement ({error})",
            code="E3004",
            hint="Check replacement backreferences and escape sequences.",
        ) from None
    suffix = text[cursor:]
    output_length += len(suffix)
    if output_length > MAX_STRING_LENGTH:
        raise _error(
            "regex.replace() result exceeds 1000000 character limit",
            code="E3009",
            hint="Keep the replacement result at or below 1000000 characters.",
        )
    chunks.append(suffix)
    return "".join(chunks)

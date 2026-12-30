import datetime
import hashlib
import hmac
import ipaddress
import json
import locale
import math
import os
import secrets
import shutil
import socket
import platform
import re
from pathlib import Path, PureWindowsPath
import random
import time
import unicodedata
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


MAX_COLLECTION_ITEMS = 100_000
MAX_STRING_LENGTH = 1_000_000


class StandardLibraryError(Exception):
    def __init__(self, message, *, code="E3099", hint="Review the standard-library operation and its arguments."):
        super().__init__(str(message))
        self.code = code
        self.hint = hint




def _arity(name, args, minimum, maximum=None):
    maximum = minimum if maximum is None else maximum
    if not minimum <= len(args) <= maximum:
        expected = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
        raise StandardLibraryError(
            f"{name}() expects {expected} argument(s), got {len(args)}",
            code="E3002",
            hint=f"Pass {expected} argument(s) to {name}().",
        )


def _number(name, value):
    if type(value) not in (int, float):
        raise StandardLibraryError(f"{name}() requires a number", code="E3003", hint="Pass an integer or floating-point number.")


def _string(name, value):
    if type(value) is not str:
        raise StandardLibraryError(f"{name}() requires a string", code="E3003", hint="Pass a string value.")


def _array(name, value):
    if type(value) is not list:
        raise StandardLibraryError(f"{name}() requires an array", code="E3003", hint="Pass an array value.")


def _math(name, args):
    if name in ("pi", "e"):
        if args:
            raise StandardLibraryError(f"math.{name} is a constant", code="E3001", hint="Read this constant without calling it.")
        return getattr(math, name)
    arities = {
        "sqrt": 1, "floor": 1, "ceil": 1, "abs": 1,
        "round": (1, 2), "min": (1, 10000), "max": (1, 10000),
        "pow": 2,
    }
    if name not in arities:
        raise StandardLibraryError(f"Unknown math function '{name}'", code="E3001", hint="Check the math module API for supported functions.")
    expected = arities[name]
    if isinstance(expected, tuple):
        _arity(f"math.{name}", args, *expected)
    else:
        _arity(f"math.{name}", args, expected)
    for value in args:
        _number(f"math.{name}", value)
    if name == "round" and len(args) == 2 and type(args[1]) is not int:
        raise StandardLibraryError("math.round() digits must be an integer", code="E3003", hint="Pass an integer as the optional digits argument.")
    try:
        return getattr(math, name)(*args) if name in ("sqrt", "floor", "ceil") else {
            "abs": abs, "round": round, "min": min, "max": max, "pow": pow
        }[name](*args)
    except (ValueError, OverflowError, ZeroDivisionError, TypeError):
        raise StandardLibraryError(
            f"math.{name}(): invalid operation for the supplied arguments",
            code="E3004",
            hint="Check the mathematical domain and the values supplied.",
        ) from None


def _string_module(name, args):
    arities = {
        "upper": 1, "lower": 1, "trim": 1, "split": (1, 2),
        "contains": 2, "starts_with": 2, "ends_with": 2,
        "replace": 3, "join": 2,
    }
    if name not in arities:
        raise StandardLibraryError(f"Unknown string function '{name}'", code="E3001", hint="Check the string module API for supported functions.")
    expected = arities[name]
    _arity(f"string.{name}", args, *expected) if isinstance(expected, tuple) else _arity(f"string.{name}", args, expected)
    if name == "join":
        separator, values = args
        _string("string.join", separator)
        _array("string.join", values)
        if any(type(item) is not str for item in values):
            raise StandardLibraryError("string.join() array items must be strings", code="E3003", hint="Provide an array containing only strings.")
        if len(values) > MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("string.join() array exceeds 100000 item limit", code="E3009", hint="Pass no more than 100000 strings to string.join().")
        result_length = max(0, len(values) - 1) * len(separator) + sum(map(len, values))
        if result_length > MAX_STRING_LENGTH:
            raise StandardLibraryError("string.join() result exceeds 1000000 character limit", code="E3009", hint="Keep the joined string at or below 1000000 characters.")
        return separator.join(values)
    _string(f"string.{name}", args[0])
    value = args[0]
    if name == "upper": return value.upper()
    if name == "lower": return value.lower()
    if name == "trim": return value.strip()
    if name == "split":
        if len(args) == 1:
            result = value.split()
        else:
            _string("string.split", args[1])
            if not args[1]:
                raise StandardLibraryError("string.split() separator cannot be empty", code="E3004", hint="Provide a non-empty separator or omit it.")
            if value.count(args[1]) >= MAX_COLLECTION_ITEMS:
                raise StandardLibraryError("string.split() result exceeds 100000 item limit", code="E3009", hint="Split the text into no more than 100000 items.")
            result = value.split(args[1])
        if len(result) > MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("string.split() result exceeds 100000 item limit", code="E3009", hint="Split the text into no more than 100000 items.")
        return result
    if name in ("contains", "starts_with", "ends_with"):
        _string(f"string.{name}", args[1])
        part = args[1]
        if name == "contains": return part in value
        if name == "starts_with": return value.startswith(part)
        return value.endswith(part)
    old, new = args[1:]
    _string("string.replace", old)
    _string("string.replace", new)
    if not old:
        raise StandardLibraryError("string.replace() search string cannot be empty", code="E3004", hint="Provide a non-empty search string.")
    result_length = len(value) + max(0, value.count(old)) * (len(new) - len(old))
    if result_length > MAX_STRING_LENGTH:
        raise StandardLibraryError("string.replace() result exceeds 1000000 character limit", code="E3009", hint="Keep the replacement result at or below 1000000 characters.")
    return value.replace(old, new)


def _list(name, args):
    arities = {"len": 1, "push": 2, "pop": 1, "sort": 1, "reverse": 1,
               "contains": 2, "index_of": 2, "copy": 1}
    if name not in arities:
        raise StandardLibraryError(f"Unknown list function '{name}'", code="E3001", hint="Check the list module API for supported functions.")
    _arity(f"list.{name}", args, arities[name])
    values = args[0]
    _array(f"list.{name}", values)
    if name == "len": return len(values)
    if name == "push":
        if len(values) >= MAX_COLLECTION_ITEMS:
            raise StandardLibraryError("list.push() array exceeds 100000 item limit", code="E3009", hint="Keep arrays at or below 100000 items.")
        values.append(args[1])
        return len(values)
    if name == "pop":
        if not values: raise StandardLibraryError("list.pop() cannot pop an empty array", code="E3004", hint="Check that the array contains at least one item before calling pop().")
        return values.pop()
    if name == "sort":
        try: values.sort()
        except TypeError: raise StandardLibraryError("list.sort() requires comparable items", code="E3004", hint="Use an array whose items can be compared with each other.") from None
        return values
    if name == "reverse":
        values.reverse()
        return values
    if name == "contains": return args[1] in values
    if name == "index_of":
        try: return values.index(args[1])
        except ValueError: return -1
    return values.copy()


def _random(name, args):
    if name == "randint":
        _arity("random.randint", args, 2)
        if any(type(v) is not int for v in args):
            raise StandardLibraryError("random.randint() requires integer bounds", code="E3003", hint="Pass two integer bounds.")
        if args[0] > args[1]:
            raise StandardLibraryError("random.randint() minimum exceeds maximum", code="E3004", hint="Ensure the minimum bound is less than or equal to the maximum.")
        return random.randint(*args)
    if name == "choice":
        _arity("random.choice", args, 1)
        _array("random.choice", args[0])
        if not args[0]: raise StandardLibraryError("random.choice() requires a non-empty array", code="E3004", hint="Pass an array containing at least one item.")
        return random.choice(args[0])
    raise StandardLibraryError(f"Unknown random function '{name}'", code="E3001", hint="Check the random module API for supported functions.")


def _reject_json_constant(value):
    raise ValueError(value)


def _json(name, args):
    if name == "stringify":
        _arity("json.stringify", args, 1)
        try: return json.dumps(args[0], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError, RecursionError): raise StandardLibraryError("json.stringify() received an unsupported value", code="E3006", hint="Serialize only JSON-compatible values and avoid circular references.") from None
    if name == "parse":
        _arity("json.parse", args, 1)
        _string("json.parse", args[0])
        try:
            return json.loads(
                args[0],
                parse_constant=_reject_json_constant,
            )
        except (json.JSONDecodeError, ValueError, RecursionError) as error:
            if isinstance(error, json.JSONDecodeError):
                detail = f"line {error.lineno}, column {error.colno}"
            else:
                detail = f"invalid constant {error}"
            raise StandardLibraryError(f"json.parse(): invalid JSON ({detail})", code="E3006", hint="Check the JSON syntax, quotation marks, commas, and nesting.") from None
    raise StandardLibraryError(f"Unknown json function '{name}'", code="E3001", hint="Use json.parse() or json.stringify().")


def _time(name, args):
    if name == "sleep":
        _arity("time.sleep", args, 1)
        _number("time.sleep", args[0])
        duration = float(args[0])
        if not math.isfinite(duration) or not 0 <= duration <= 60:
            raise StandardLibraryError("time.sleep() duration must be between 0 and 60 seconds", code="E3004", hint="Pass a finite duration from 0 to 60 seconds.")
        time.sleep(duration)
        return None
    _arity(f"time.{name}", args, 0)
    if name == "unix": return int(time.time())
    if name == "unix_ms": return int(time.time() * 1000)
    if name == "iso": return datetime.datetime.now(datetime.timezone.utc).isoformat()
    raise StandardLibraryError(f"Unknown time function '{name}'", code="E3001", hint="Check the time module API for supported functions.")


def _memory_info():
    try:
        if hasattr(os, "sysconf"):
            page_size = os.sysconf("SC_PAGE_SIZE")
            total_pages = os.sysconf("SC_PHYS_PAGES")
            available_pages = os.sysconf("SC_AVPHYS_PAGES")
            if page_size > 0 and total_pages > 0 and available_pages >= 0:
                return total_pages * page_size, available_pages * page_size
    except (OSError, ValueError, KeyError):
        pass
    if platform.system() == "Windows":
        try:
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys), int(status.ullAvailPhys)
        except (AttributeError, OSError, TypeError):
            pass
    return None, None


def _storage(name, args, file_root):
    if name != "info":
        raise StandardLibraryError(f"Unknown storage function '{name}'", code="E3001", hint="Use storage.info() to inspect the project-root volume.")
    _arity("storage.info", args, 0)
    try:
        usage = shutil.disk_usage(file_root)
    except OSError:
        raise StandardLibraryError("storage.info(): volume information is unavailable", code="E3015", hint="Run the program from an accessible project directory.") from None
    return {"total_bytes": usage.total, "used_bytes": usage.used, "free_bytes": usage.free}


def _network(name, args):
    _arity(f"network.{name}", args, 0)
    if name == "hostname":
        try:
            return socket.gethostname()
        except OSError:
            raise StandardLibraryError("network.hostname(): hostname is unavailable", code="E3015", hint="Check the host operating-system configuration.") from None
    if name == "local_addresses":
        try:
            records = socket.getaddrinfo(socket.gethostname(), None, type=socket.SOCK_STREAM)
        except OSError:
            return []
        addresses = set()
        for record in records:
            address = record[4][0].split("%", 1)[0]
            try:
                parsed = ipaddress.ip_address(address)
            except ValueError:
                continue
            if not parsed.is_loopback:
                addresses.add(address)
        return sorted(addresses)
    raise StandardLibraryError(f"Unknown network function '{name}'", code="E3001", hint="Use network.hostname() or network.local_addresses().")


def _crypto(name, args):
    if name == "secure_token":
        _arity("crypto.secure_token", args, 0, 1)
        size = args[0] if args else 32
        if type(size) is not int or not 16 <= size <= 64:
            raise StandardLibraryError("crypto.secure_token() size must be an integer between 16 and 64 bytes", code="E3004", hint="Use a cryptographically secure token size from 16 to 64 bytes.")
        return secrets.token_urlsafe(size)
    if name == "sha256":
        _arity("crypto.sha256", args, 1)
        _string("crypto.sha256", args[0])
        return hashlib.sha256(args[0].encode("utf-8")).hexdigest()
    if name == "hmac_sha256":
        _arity("crypto.hmac_sha256", args, 2)
        _string("crypto.hmac_sha256", args[0])
        _string("crypto.hmac_sha256", args[1])
        return hmac.new(args[0].encode("utf-8"), args[1].encode("utf-8"), hashlib.sha256).hexdigest()
    if name == "constant_time_equal":
        _arity("crypto.constant_time_equal", args, 2)
        if any(type(value) is not str for value in args):
            raise StandardLibraryError("crypto.constant_time_equal() requires two strings", code="E3003", hint="Pass two digest or token strings.")
        return hmac.compare_digest(args[0].encode("utf-8"), args[1].encode("utf-8"))
    raise StandardLibraryError(f"Unknown crypto function '{name}'", code="E3001", hint="Use secure_token(), sha256(), hmac_sha256(), or constant_time_equal().")


def _collections(name, args):
    if name == "unique":
        _arity("collections.unique", args, 1)
        _array("collections.unique", args[0])
        result = []
        seen_hashable = set()
        seen_unhashable = []
        try:
            for item in args[0]:
                try:
                    hash(item)
                except TypeError:
                    if item not in seen_unhashable:
                        seen_unhashable.append(item)
                        result.append(item)
                else:
                    if item not in seen_hashable:
                        seen_hashable.add(item)
                        result.append(item)
        except RecursionError:
            raise StandardLibraryError(
                "collections.unique() could not compare recursively nested values",
                code="E3004",
                hint="Avoid cyclic or excessively nested values when comparing collection items.",
            ) from None
        return result
    if name == "count":
        _arity("collections.count", args, 2)
        _array("collections.count", args[0])
        try:
            return args[0].count(args[1])
        except RecursionError:
            raise StandardLibraryError(
                "collections.count() could not compare recursively nested values",
                code="E3004",
                hint="Avoid cyclic or excessively nested values when comparing collection items.",
            ) from None
    raise StandardLibraryError(f"Unknown collections function '{name}'", code="E3001", hint="Check the collections module API for supported functions.")




_LANGUAGE_CATALOG = [
    {"code": "ar", "name": "Arabic", "native_name": "العربية"},
    {"code": "de", "name": "German", "native_name": "Deutsch"},
    {"code": "en", "name": "English", "native_name": "English"},
    {"code": "es", "name": "Spanish", "native_name": "Español"},
    {"code": "fr", "name": "French", "native_name": "Français"},
    {"code": "el", "name": "Greek", "native_name": "Ελληνικά"},
    {"code": "he", "name": "Hebrew", "native_name": "עברית"},
    {"code": "hi", "name": "Hindi", "native_name": "हिन्दी"},
    {"code": "hy", "name": "Armenian", "native_name": "Հայերեն"},
    {"code": "id", "name": "Indonesian", "native_name": "Bahasa Indonesia"},
    {"code": "it", "name": "Italian", "native_name": "Italiano"},
    {"code": "ka", "name": "Georgian", "native_name": "ქართული"},
    {"code": "ja", "name": "Japanese", "native_name": "日本語"},
    {"code": "ko", "name": "Korean", "native_name": "한국어"},
    {"code": "pt", "name": "Portuguese", "native_name": "Português"},
    {"code": "ru", "name": "Russian", "native_name": "Русский"},
    {"code": "th", "name": "Thai", "native_name": "ไทย"},
    {"code": "tr", "name": "Turkish", "native_name": "Türkçe"},
    {"code": "vi", "name": "Vietnamese", "native_name": "Tiếng Việt"},
    {"code": "zh", "name": "Chinese", "native_name": "中文"},
]
_LANGUAGE_NAMES = {item["code"]: item["name"] for item in _LANGUAGE_CATALOG}
_LANGUAGE_STOPWORDS = {
    "de": {"der", "die", "das", "und", "ist", "nicht", "ein", "eine", "ich", "mit"},
    "en": {"the", "and", "is", "are", "you", "that", "this", "for", "with", "have", "hello", "world"},
    "es": {"el", "la", "los", "las", "y", "es", "una", "que", "por", "hola", "mundo"},
    "fr": {"le", "la", "les", "et", "est", "une", "un", "vous", "pour", "bonjour", "monde"},
    "id": {"dan", "yang", "ini", "itu", "dengan", "untuk", "saya", "adalah", "halo", "dunia"},
    "it": {"il", "lo", "la", "gli", "e", "che", "è", "una", "per", "ciao", "mondo"},
    "pt": {"o", "a", "os", "as", "e", "é", "uma", "que", "para", "olá", "mundo"},
    "ru": {"и", "в", "не", "на", "что", "это", "как", "я", "мы", "привет"},
    "tr": {"ve", "bir", "bu", "için", "ile", "değil", "merhaba", "dünya"},
    "vi": {"và", "là", "của", "có", "cho", "một", "những", "xin", "chào", "thế", "giới", "tôi", "bạn"},
}
_COUNTRY_NAMES = {
    "AU": "Australia", "BR": "Brazil", "CA": "Canada", "CN": "China",
    "DE": "Germany", "ES": "Spain", "FR": "France", "GB": "United Kingdom",
    "ID": "Indonesia", "IN": "India", "IT": "Italy", "JP": "Japan",
    "KR": "South Korea", "MX": "Mexico", "MY": "Malaysia", "NZ": "New Zealand",
    "PH": "Philippines", "PK": "Pakistan", "PT": "Portugal", "RU": "Russia",
    "SG": "Singapore", "TH": "Thailand", "TR": "Türkiye", "TW": "Taiwan",
    "UA": "Ukraine", "US": "United States", "VN": "Vietnam",
}
_LANGUAGE_CODES = set(_LANGUAGE_NAMES)


def _language_error(message, code, hint):
    raise StandardLibraryError(message, code=code, hint=hint)


def _language_tag(value):
    _string("language", value)
    raw = value.strip().replace("_", "-")
    if not raw or len(raw) > 35:
        _language_error("Invalid language tag", "E3014", "Use a valid BCP 47 language tag such as 'en' or 'vi-VN'.")
    parts = raw.split("-")
    if not re.fullmatch(r"[A-Za-z]{2,4}", parts[0]):
        _language_error("Invalid language tag", "E3014", "Use a valid BCP 47 language tag such as 'en' or 'vi-VN'.")
    normalized = [parts[0].lower()]
    for part in parts[1:]:
        if re.fullmatch(r"[A-Za-z]{4}", part):
            normalized.append(part.title())
        elif re.fullmatch(r"[A-Za-z]{2}", part) or re.fullmatch(r"\d{3}", part):
            normalized.append(part.upper())
        elif re.fullmatch(r"[A-Za-z0-9]{4,8}", part):
            normalized.append(part.lower())
        else:
            _language_error("Invalid language tag", "E3014", "Use a valid BCP 47 language tag such as 'en' or 'vi-VN'.")
    return "-".join(normalized)


def _language_locale_value():
    candidate = (
        os.environ.get("LC_ALL")
        or os.environ.get("LC_MESSAGES")
        or os.environ.get("LANG")
    )
    if not candidate:
        try:
            candidate = locale.getlocale()[0]
        except (ValueError, TypeError):
            candidate = None
    if not candidate or candidate in ("C", "POSIX"):
        return None, "unknown"
    candidate = candidate.split(".", 1)[0].split("@", 1)[0]
    try:
        return _language_tag(candidate), "system_locale"
    except StandardLibraryError:
        return None, "unknown"


def _language_locale():
    tag, source = _language_locale_value()
    parts = tag.split("-") if tag else []
    return {
        "tag": tag,
        "language_code": parts[0] if parts else None,
        "region_code": next((part for part in parts[1:] if len(part) == 2 or part.isdigit()), None),
        "source": source,
    }


def _language_timezone():
    configured = os.environ.get("TZ", "").lstrip(":")
    name = None
    if configured and len(configured) <= 100:
        try:
            zone = ZoneInfo(configured)
            now = datetime.datetime.now(zone)
            name = configured
        except (ZoneInfoNotFoundError, ValueError):
            now = datetime.datetime.now().astimezone()
            name = getattr(now.tzinfo, "key", None)
    else:
        now = datetime.datetime.now().astimezone()
        name = getattr(now.tzinfo, "key", None)
    offset = now.utcoffset()
    daylight = now.dst()
    return {
        "name": name,
        "utc_offset_minutes": int(offset.total_seconds() // 60) if offset is not None else None,
        "is_dst": bool(daylight and daylight.total_seconds() != 0) if daylight is not None else None,
        "source": "system" if offset is not None else "unknown",
    }


def _language_country():
    locale_data = _language_locale()
    region = locale_data["region_code"]
    country_name = _COUNTRY_NAMES.get(region) if region else None
    if country_name:
        return {
            "name": country_name,
            "code": region,
            "region": None,
            "source": "locale",
            "confidence": 0.9,
        }
    return {
        "name": None,
        "code": None,
        "region": None,
        "source": "unknown",
        "confidence": 0.0,
    }


def _script_language(text):
    # These scripts are sufficiently distinctive for a useful language guess.
    # Cyrillic, Arabic, Devanagari and Han characters are shared by multiple
    # languages, so script alone must not be treated as a language identity.
    markers = (
        ("HIRAGANA", "ja"), ("KATAKANA", "ja"), ("HANGUL", "ko"),
        ("HEBREW", "he"), ("THAI", "th"), ("GREEK", "el"),
        ("ARMENIAN", "hy"), ("GEORGIAN", "ka"),
    )
    counts = {}
    for char in text:
        if not char.isalpha():
            continue
        name = unicodedata.name(char, "")
        for marker, code in markers:
            if marker in name:
                counts[code] = counts.get(code, 0) + 1
                break
    if not counts:
        return None, 0.0
    code, count = max(counts.items(), key=lambda item: item[1])
    total = sum(counts.values())
    return code, min(0.98, 0.80 + 0.18 * count / max(1, total))


def _detect_language(text):
    _string("language.detect", text)
    if len(text) > MAX_STRING_LENGTH:
        _language_error("language.detect() text exceeds 1000000 character limit", "E3009", "Pass text containing no more than 1000000 characters.")
    letters = [char for char in text if char.isalpha()]
    if len(letters) < 2:
        return {"language": "Unknown", "code": None, "confidence": 0.0, "alternatives": []}

    script_code, script_confidence = _script_language(text)
    if script_code:
        return {
            "language": _LANGUAGE_NAMES[script_code],
            "code": script_code,
            "confidence": round(script_confidence, 3),
            "alternatives": [{"code": script_code, "confidence": round(script_confidence, 3)}],
        }

    lowered = text.lower()
    # Only count characters that are strongly characteristic of Vietnamese.
    # Accents such as é, à, â and ô are common in other languages.
    vietnamese_marks = sum(1 for char in lowered if char in "ăđơư")
    words = re.findall(r"[^\W\d_]+", lowered, flags=re.UNICODE)
    scores = {}
    for code, stopwords in _LANGUAGE_STOPWORDS.items():
        scores[code] = sum(1 for word in words if word in stopwords)
    if vietnamese_marks:
        scores["vi"] = scores.get("vi", 0) + vietnamese_marks * 2
    ranked = sorted(
        ((code, score) for code, score in scores.items() if score),
        key=lambda item: (-item[1], item[0]),
    )
    if not ranked:
        return {"language": "Unknown", "code": None, "confidence": 0.0, "alternatives": []}
    top_code, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0
    confidence = min(0.99, 0.55 + 0.12 * top_score + 0.06 * max(0, top_score - second_score))
    if top_score < 2 or confidence < 0.62:
        return {"language": "Unknown", "code": None, "confidence": round(confidence, 3), "alternatives": []}
    alternatives = [
        {"code": code, "confidence": round(min(0.99, 0.55 + 0.12 * score), 3)}
        for code, score in ranked[:5]
    ]
    return {
        "language": _LANGUAGE_NAMES[top_code],
        "code": top_code,
        "confidence": round(confidence, 3),
        "alternatives": alternatives,
    }


def _language(name, args, provider=None):
    if name == "detect":
        _arity("language.detect", args, 1)
        return _detect_language(args[0])
    if name == "translate":
        _arity("language.translate", args, 2)
        text, target = args
        _string("language.translate", text)
        if len(text) > MAX_STRING_LENGTH:
            _language_error("language.translate() text exceeds 1000000 character limit", "E3009", "Pass text containing no more than 1000000 characters.")
        target_tag = _language_tag(target)
        target_code = target_tag.split("-")[0]
        if target_code not in _LANGUAGE_CODES:
            _language_error(f"Unsupported target language '{target_code}'", "E3013", "Choose a language code listed by language.languages().")
        if provider is None:
            _language_error("No translation provider is configured", "E3010", "Configure a trusted translation provider in the host application before calling language.translate().")
        detection = _detect_language(text)
        source_code = detection["code"]
        try:
            if callable(provider):
                translated = provider(text, source_code, target_code)
                provider_name = getattr(provider, "provider_id", provider.__class__.__name__)
            else:
                translated = provider.translate(text, source_code, target_code)
                provider_name = getattr(provider, "provider_id", provider.__class__.__name__)
        except TimeoutError:
            _language_error("Translation provider timed out", "E3011", "Check the provider connection or increase its configured timeout.")
        except Exception:
            _language_error("Translation provider is unavailable", "E3011", "Check the configured provider and try again later.")
        if type(translated) is not str or len(translated) > MAX_STRING_LENGTH:
            _language_error("Translation provider returned an invalid or oversized response", "E3012", "The provider must return a string no longer than 1000000 characters.")
        return {
            "text": translated,
            "source_code": source_code,
            "target_code": target_code,
            "provider": str(provider_name)[:100],
        }
    if name == "country":
        _arity("language.country", args, 0)
        return _language_country()
    if name == "locale":
        _arity("language.locale", args, 0)
        return _language_locale()
    if name == "timezone":
        _arity("language.timezone", args, 0)
        return _language_timezone()
    if name == "normalize":
        _arity("language.normalize", args, 1, 2)
        _string("language.normalize", args[0])
        if len(args[0]) > MAX_STRING_LENGTH:
            _language_error("language.normalize() text exceeds 1000000 character limit", "E3009", "Pass text containing no more than 1000000 characters.")
        form = args[1] if len(args) == 2 else "NFC"
        if type(form) is not str or form not in ("NFC", "NFD", "NFKC", "NFKD"):
            _language_error("Invalid Unicode normalization form", "E3014", "Choose NFC, NFD, NFKC, or NFKD.")
        return unicodedata.normalize(form, args[0])
    if name == "languages":
        _arity("language.languages", args, 0)
        return [item.copy() for item in _LANGUAGE_CATALOG]
    raise StandardLibraryError(f"Unknown language function '{name}'", code="E3001", hint="Use detect, translate, country, locale, timezone, normalize, or languages.")


_MEMORY_TOTAL_BYTES, _MEMORY_AVAILABLE_BYTES = _memory_info()


MODULES = {
    "math": (_math, {"pi": math.pi, "e": math.e}),
    "string": (_string_module, {}),
    "list": (_list, {}),
    "random": (_random, {}),
    "json": (_json, {}),
    "time": (_time, {}),
    "collections": (_collections, {}),
    "language": (_language, {}),
    "system": (None, {
        "name": platform.system(),
        "version": platform.python_version(),
        "implementation": platform.python_implementation(),
        "os_version": platform.version() or platform.release() or "unknown",
        "machine": platform.machine() or "unknown",
        "processor": platform.processor() or platform.machine() or "unknown",
        "memory_total_bytes": _MEMORY_TOTAL_BYTES,
        "memory_available_bytes": _MEMORY_AVAILABLE_BYTES,
    }),
    "storage": (None, {}),
    "network": (_network, {}),
    "crypto": (_crypto, {}),
    "io": (None, {}),
    "file": (None, {}),
}


class StandardModule:
    def __init__(self, name, input_fn=input, output=print, stringify=str, file_root=None, language_provider=None):
        if name not in MODULES:
            raise StandardLibraryError(f"Unknown standard module '{name}'", code="E3001", hint="Import a module listed in the Thangix standard-library documentation.")
        self.name = name
        self.function, self.constants = MODULES[name]
        self.input_fn = input_fn
        self.output = output
        self.stringify = stringify
        self.file_root = Path(file_root or Path.cwd()).resolve()
        self.language_provider = language_provider

    def get(self, name):
        if name in self.constants:
            return self.constants[name]
        raise StandardLibraryError(f"Module '{self.name}' has no member '{name}'", code="E3001", hint="Check the module name and its documented members.")

    def call(self, name, arguments):
        if self.name == "language":
            return self.function(name, arguments, self.language_provider)
        if self.name == "storage":
            return _storage(name, arguments, self.file_root)
        if self.name == "io":
            return self._call_io(name, arguments)
        if self.name == "file":
            return self._call_file(name, arguments)
        if self.function is None:
            raise StandardLibraryError(f"Module '{self.name}' has no functions", code="E3001", hint="Use one of the documented constants or functions for this module.")
        return self.function(name, arguments)

    def _call_io(self, name, arguments):
        if name == "print":
            try:
                self.output(" ".join(self.stringify(value) for value in arguments))
            except OSError:
                raise StandardLibraryError(
                    "io.print(): output is unavailable",
                    code="E3005",
                    hint="Run the program in an environment that accepts standard output.",
                ) from None
            return None
        if name in ("read_line", "read_number"):
            _arity(f"io.{name}", arguments, 0, 1)
            prompt = arguments[0] if arguments else ""
            _string(f"io.{name}", prompt)
            try:
                value = self.input_fn(prompt)
            except (EOFError, OSError):
                raise StandardLibraryError(f"io.{name}(): input is unavailable", code="E3005", hint="Run the program in an environment that provides standard input.") from None
            _string(f"io.{name} input", value)
            if name == "read_line":
                return value
            try:
                number = int(value) if value.strip().lstrip("+-").isdigit() else float(value)
            except ValueError:
                raise StandardLibraryError("io.read_number(): input is not a valid number", code="E3005", hint="Enter a valid integer or decimal number.") from None
            if type(number) is float and not math.isfinite(number):
                raise StandardLibraryError("io.read_number(): number must be finite", code="E3004", hint="Enter a finite integer or decimal value, not NaN or infinity.")
            return number
        raise StandardLibraryError(f"Unknown io function '{name}'", code="E3001", hint="Use io.print(), io.read_line(), or io.read_number().")

    def _file_path(self, value):
        _string("file path", value)
        relative = Path(value)
        windows_relative = PureWindowsPath(value)
        if (
            relative.is_absolute()
            or windows_relative.is_absolute()
            or bool(windows_relative.drive)
            or ".." in relative.parts
            or ".." in windows_relative.parts
            or "\x00" in value
        ):
            raise StandardLibraryError("file path must stay inside the Thangix data directory", code="E3007", hint="Use a relative file name inside .thangix_data; parent traversal and absolute paths are blocked.")
        root = self.file_root / ".thangix_data"
        if root.is_symlink():
            raise StandardLibraryError("Thangix data directory cannot be a symbolic link", code="E3007", hint="Use a normal .thangix_data directory, not a symbolic link.")
        try:
            root.mkdir(parents=True, exist_ok=True)
            root = root.resolve()
            candidate = root
            for part in relative.parts:
                candidate = candidate / part
                if candidate.is_symlink():
                    raise StandardLibraryError(
                        "symbolic links are not allowed in file paths",
                        code="E3007",
                        hint="Use a regular file path inside .thangix_data without symbolic links.",
                    )
            target = candidate.resolve()
            target.relative_to(root)
        except StandardLibraryError:
            raise
        except (OSError, ValueError):
            raise StandardLibraryError("file path must stay inside the Thangix data directory", code="E3007", hint="Use a relative file name inside .thangix_data; parent traversal and absolute paths are blocked.") from None
        return target

    def _call_file(self, name, arguments):
        if name == "exists":
            _arity("file.exists", arguments, 1)
            return self._file_path(arguments[0]).is_file()
        if name == "read_text":
            _arity("file.read_text", arguments, 1)
            target = self._file_path(arguments[0])
            try:
                if not target.is_file():
                    raise StandardLibraryError("file.read_text(): file does not exist", code="E3008", hint="Create the file with file.write_text() or check its name.")
                with target.open("rb") as stream:
                    content = stream.read(1_000_001)
                if len(content) > 1_000_000:
                    raise StandardLibraryError("file.read_text(): file exceeds 1 MB limit", code="E3009", hint="Use a text file no larger than 1 MB.")
                return content.decode("utf-8")
            except (OSError, UnicodeDecodeError):
                raise StandardLibraryError("file.read_text(): unable to read UTF-8 text file", code="E3008", hint="Check that the file exists, is readable, and contains valid UTF-8 text.") from None
        if name in ("write_text", "append_text"):
            _arity(f"file.{name}", arguments, 2)
            target = self._file_path(arguments[0])
            _string(f"file.{name}", arguments[1])
            encoded_size = len(arguments[1].encode("utf-8"))
            if encoded_size > 1_000_000:
                raise StandardLibraryError(f"file.{name}(): text exceeds 1 MB limit", code="E3009", hint="Write no more than 1 MB of UTF-8 text per file.")
            try:
                if target.exists() and not target.is_file():
                    raise StandardLibraryError(f"file.{name}(): target is not a file", code="E3008", hint="Choose a regular file name inside .thangix_data.")
                if name == "append_text":
                    existing_size = target.stat().st_size if target.exists() else 0
                    if existing_size + encoded_size > 1_000_000:
                        raise StandardLibraryError("file.append_text(): file exceeds 1 MB limit", code="E3009", hint="Keep the resulting file at or below 1 MB.")
                    with target.open("a", encoding="utf-8") as stream:
                        stream.write(arguments[1])
                else:
                    target.write_text(arguments[1], encoding="utf-8")
                return len(arguments[1])
            except OSError:
                raise StandardLibraryError(f"file.{name}(): unable to write file", code="E3008", hint="Check the file path and available write permissions.") from None
        raise StandardLibraryError(f"Unknown file function '{name}'", code="E3001", hint="Use one of the documented file functions.")

import argparse
import sys
from pathlib import Path

from . import __version__
from .diagnostics import DiagnosticError, format_diagnostic
from .lexer import Lexer, MAX_SOURCE_SIZE
from .parser import Parser
from .runtime import Interpreter
from .semantic import analyze
from .type_checker import analyze_types


class CLIDiagnosticError(DiagnosticError):
    default_category = "cli"


def run_source(source, output=print, input_fn=input, file_root=None, language_provider=None):
    tokens = Lexer(source).tokenize()
    program = Parser(tokens).parse()
    Interpreter(output=output, input_fn=input_fn, file_root=file_root, language_provider=language_provider).run(program)


def _report_error(error, source, source_name):
    print(format_diagnostic(error, source, source_name), file=sys.stderr)
    return 1


def _read_source(path):
    try:
        if path.stat().st_size > MAX_SOURCE_SIZE:
            raise CLIDiagnosticError(
                f"Source file exceeds {MAX_SOURCE_SIZE} byte limit.",
                code="E4006",
                hint="Reduce the source file size before running it.",
            )
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CLIDiagnosticError(
            "Source file does not exist.",
            code="E4001",
            hint="Check the path and file name, then try again.",
        ) from None
    except PermissionError:
        raise CLIDiagnosticError(
            "Permission denied while reading the source file.",
            code="E4002",
            hint="Choose a source file you have permission to read.",
        ) from None
    except UnicodeDecodeError:
        raise CLIDiagnosticError(
            "Source file is not valid UTF-8 text.",
            code="E4004",
            hint="Save the .thx source file using UTF-8 encoding.",
        ) from None
    except (OSError, ValueError):
        raise CLIDiagnosticError(
            "Unable to read the source file.",
            code="E4003",
            hint="Check that the path refers to a readable regular file.",
        ) from None


def main(argv=None):
    cli = argparse.ArgumentParser(
        prog="thangix",
        description=f"Thangix programming language v{__version__}",
        allow_abbrev=False,
    )
    cli.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    cli.add_argument("file", help="A .thx source file, or 'check' to run static analysis only")
    cli.add_argument("check_file", nargs="?", help="Source file used with the check command")
    args = cli.parse_args(argv)
    check_only = args.file == "check"
    if check_only and not args.check_file:
        cli.error("the check command requires a .thx source file")
    if not check_only and args.check_file:
        cli.error("unexpected second argument; use: thangix check program.thx")
    path = Path(args.check_file if check_only else args.file)

    if path.suffix != ".thx":
        return _report_error(
            CLIDiagnosticError(
                "Source files must use the .thx extension.",
                code="E4005",
                hint="Rename the source file with a .thx extension.",
            ),
            "",
            str(path),
        )

    try:
        source = _read_source(path)
        resolved_path = path.resolve()
    except CLIDiagnosticError as error:
        return _report_error(error, "", str(path))
    except (OSError, RuntimeError):
        error = CLIDiagnosticError(
            "Unable to resolve the source file path.",
            code="E4003",
            hint="Check the path and ensure it does not contain a symbolic-link loop.",
        )
        return _report_error(error, "", str(path))

    try:
        if check_only:
            program = Parser(Lexer(source).tokenize()).parse()
            analyze(program)
            analyze_types(program)
            print(f"OK: {path}")
        else:
            run_source(source, file_root=resolved_path.parent)
        return 0
    except DiagnosticError as error:
        return _report_error(error, source, str(path))


if __name__ == "__main__":
    raise SystemExit(main())

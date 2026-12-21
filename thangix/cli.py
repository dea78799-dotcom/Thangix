import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import __version__, parser as ast
from .diagnostics import DiagnosticError, format_diagnostic
from .lexer import Lexer, MAX_SOURCE_SIZE
from .parser import Parser
from .runtime import Interpreter
from .native_compiler import CompileError, compile_expression
from .native_bytecode import BytecodeEncodingError, encode_program


class CLIDiagnosticError(DiagnosticError):
    default_category = "cli"


def run_source(source, output=print, input_fn=input, file_root=None):
    tokens = Lexer(source).tokenize()
    program = Parser(tokens).parse()
    Interpreter(output=output, input_fn=input_fn, file_root=file_root).run(program)


def _compile_native_source(source):
    program = Parser(Lexer(source).tokenize()).parse()
    if len(program.statements) != 1:
        raise CompileError("Native v1 currently accepts exactly one expression statement")
    statement = program.statements[0]
    if isinstance(statement, ast.Located):
        statement = statement.statement
    if not isinstance(statement, ast.ExpressionStatement):
        raise CompileError("Native v1 currently accepts exactly one expression statement")
    compiled = compile_expression(statement.expression)
    return encode_program(compiled.instructions)


def _build_native(source, output_path, target, source_name):
    try:
        bytecode = _compile_native_source(source)
    except DiagnosticError as error:
        return _report_error(error, source, source_name)
    except (CompileError, BytecodeEncodingError) as error:
        diagnostic = CLIDiagnosticError(
            str(error),
            code="E4007",
            hint="Use one integer/boolean expression supported by native compiler v1, or run the file with the interpreter.",
        )
        return _report_error(diagnostic, source, source_name)

    compiler = os.environ.get("THANGIX_NATIVE_COMPILER", "thangix-native")
    try:
        result = subprocess.run(
            [compiler, "--output", str(output_path), "--target", target],
            input=bytecode,
            capture_output=True,
            check=False,
            timeout=120,
        )
    except FileNotFoundError:
        return _report_error(
            CLIDiagnosticError(
                f"Native backend executable '{compiler}' was not found.",
                code="E4008",
                hint="Build and install the thangix-native executable, or set THANGIX_NATIVE_COMPILER to its path.",
            ),
            source,
            source_name,
        )
    except subprocess.TimeoutExpired:
        return _report_error(
            CLIDiagnosticError(
                "Native compilation exceeded the 120-second time limit.",
                code="E4009",
                hint="Retry with a smaller expression or inspect the native backend build.",
            ),
            source,
            source_name,
        )
    except OSError as error:
        return _report_error(
            CLIDiagnosticError(
                f"Unable to start the native backend: {error}",
                code="E4010",
                hint="Check that the native backend executable is runnable.",
            ),
            source,
            source_name,
        )

    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        return _report_error(
            CLIDiagnosticError(
                detail or f"Native backend exited with status {result.returncode}.",
                code="E4011",
                hint="Check the target triple and ensure the THXB program is supported by the native backend.",
            ),
            source,
            source_name,
        )

    print(f"Native object written to {output_path}")
    return 0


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
    cli.add_argument("file", help="Path to a .thx source file")
    cli.add_argument("--emit-native", action="store_true", help="Compile one supported integer/boolean expression to a native object")
    cli.add_argument("-o", "--output", help="Native object output path")
    cli.add_argument(
        "--target",
        choices=("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"),
        default="x86_64-unknown-linux-gnu",
        help="Native object target triple",
    )
    args = cli.parse_args(argv)
    path = Path(args.file)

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

    if args.emit_native and not args.output:
        return _report_error(
            CLIDiagnosticError(
                "--emit-native requires --output.",
                code="E4007",
                hint="Pass --output path/to/program.o when requesting native compilation.",
            ),
            "",
            str(path),
        )
    if args.output and not args.emit_native:
        return _report_error(
            CLIDiagnosticError(
                "--output is only valid with --emit-native.",
                code="E4007",
                hint="Add --emit-native or remove --output.",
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

    if args.emit_native:
        return _build_native(source, args.output, args.target, str(path))

    try:
        run_source(source, file_root=resolved_path.parent)
        return 0
    except DiagnosticError as error:
        return _report_error(error, source, str(path))


if __name__ == "__main__":
    raise SystemExit(main())

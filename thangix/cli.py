import argparse
import sys
from pathlib import Path
from . import __version__
from .diagnostics import DiagnosticError, format_diagnostic
from .lexer import Lexer, MAX_SOURCE_LENGTH
from .parser import Parser
from .runtime import Interpreter


def run_source(source, output=print, input_fn=input, file_root=None):
    tokens = Lexer(source).tokenize()
    program = Parser(tokens).parse()
    Interpreter(output=output, input_fn=input_fn, file_root=file_root).run(program)


def main():
    cli = argparse.ArgumentParser(
        prog="thangix",
        description=f"Thangix programming language v{__version__}"
    )
    cli.add_argument("file", help="Path to a .thx source file")
    args = cli.parse_args()
    path = Path(args.file)
    if path.suffix != ".thx":
        print("Error: source files must use the .thx extension.", file=sys.stderr)
        return 2
    try:
        if path.stat().st_size > MAX_SOURCE_LENGTH * 4:
            print("error[E0004]: Source exceeds 1000000 character input limit", file=sys.stderr)
            return 1
        source = path.read_text(encoding="utf-8")
    except OSError as error:
        print(f"error[E0000]: {error}\n --> {path}", file=sys.stderr)
        return 1
    try:
        tokens = Lexer(source).tokenize()
        program = Parser(tokens).parse()
        Interpreter(file_root=path.resolve().parent).run(program)
        return 0
    except DiagnosticError as error:
        print(format_diagnostic(error, source, str(path)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

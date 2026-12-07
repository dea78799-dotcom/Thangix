import argparse
import sys
from pathlib import Path
from . import __version__
from .lexer import Lexer, LexerError
from .parser import Parser, ParseError
from .runtime import Interpreter, RuntimeErrorThangix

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
        run_source(path.read_text(encoding="utf-8"), file_root=path.resolve().parent)
        return 0
    except (OSError, LexerError, ParseError, RuntimeErrorThangix) as error:
        print(f"Thangix error: {error}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

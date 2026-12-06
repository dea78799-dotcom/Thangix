import argparse
import sys
from pathlib import Path
from .module_system import ModuleLoader
from . import __version__
from .lexer import Lexer, LexerError
from .parser import Parser, ParseError
from .runtime import Interpreter, RuntimeErrorThangix

def run_source(source, output=print, source_path=None):
    tokens = Lexer(source).tokenize()
    program = Parser(tokens).parse()
    loader = ModuleLoader(output=output, root_dir=Path(source_path).resolve().parent) if source_path is not None else None
    Interpreter(output=output, module_loader=loader, module_path=Path(source_path).resolve() if source_path else None).run(program)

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
        run_source(path.read_text(encoding="utf-8"), source_path=path)
        return 0
    except (OSError, LexerError, ParseError, RuntimeErrorThangix) as error:
        print(f"Thangix error: {error}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())

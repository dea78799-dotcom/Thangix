import argparse
import sys
from pathlib import Path

from . import __version__
from .lexer import Lexer, LexerError
from .parser import Parser, ParseError
from .runtime import Interpreter, RuntimeErrorThangix


def run_source(source, output=print):
    tokens = Lexer(source).tokenize()
    program = Parser(tokens).parse()
    Interpreter(output=output).run(program)


def run_v08_file(file_path, output=print):
    """Load, type-check, and execute a Thangix v0.8 module graph."""
    from .v08.module_loader import ModuleLoader
    from .v08.module_runtime import ModuleRuntime

    path = Path(file_path).expanduser().resolve()
    graph = ModuleLoader(path.parent).load(path.name)
    return ModuleRuntime(graph, output=output).run()


def main():
    cli = argparse.ArgumentParser(
        prog="thangix",
        description=f"Thangix programming language v{__version__}",
    )
    cli.add_argument(
        "--v08",
        action="store_true",
        help="run a Thangix v0.8 module program (v0.7 remains the default)",
    )
    cli.add_argument("file", nargs="?", help="Path to a .thx source file")
    args = cli.parse_args()

    if not args.file:
        cli.error("a .thx source file is required")

    path = Path(args.file)
    if path.suffix != ".thx":
        print("Error: source files must use the .thx extension.", file=sys.stderr)
        return 2

    try:
        if args.v08:
            run_v08_file(path)
        else:
            run_source(path.read_text(encoding="utf-8"))
        return 0
    except (
        OSError,
        LexerError,
        ParseError,
        RuntimeErrorThangix,
    ) as error:
        print(f"Thangix error: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        from .v08.module_loader import ModuleLoadError
        from .v08.module_runtime import ModuleRuntimeError

        if isinstance(error, (ModuleLoadError, ModuleRuntimeError)):
            print(f"Thangix v0.8 error: {error}", file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    raise SystemExit(main())

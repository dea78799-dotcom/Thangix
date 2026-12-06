from pathlib import Path
from .lexer import Lexer
from .parser import Parser
from .runtime import Interpreter, RuntimeErrorThangix

class ModuleLoader:
    def __init__(self, output=print, max_steps=100000):
        self.output = output
        self.max_steps = max_steps
        self.cache = {}
        self.loading = set()

    def resolve(self, import_path, importer):
        candidate = (Path(importer).parent / import_path).resolve()
        if not candidate.suffix:
            candidate = candidate.with_suffix(".thx")
        if candidate.suffix != ".thx":
            raise RuntimeErrorThangix("Modules must use the .thx extension")
        if not candidate.is_file():
            raise RuntimeErrorThangix(f"Module not found: {import_path}")
        return candidate

    def import_names(self, import_path, names, importer):
        path = self.resolve(import_path, importer)
        key = str(path)
        if key in self.loading:
            raise RuntimeErrorThangix(f"Circular import detected: {path.name}")
        if key not in self.cache:
            self.loading.add(key)
            try:
                program = Parser(Lexer(path.read_text(encoding="utf-8")).tokenize()).parse()
                interpreter = Interpreter(
                    output=self.output,
                    max_steps=self.max_steps,
                    module_loader=self,
                    module_path=path,
                )
                interpreter.run(program)
                self.cache[key] = dict(interpreter.exports)
            finally:
                self.loading.discard(key)
        exports = self.cache[key]
        missing = [name for name in names if name not in exports]
        if missing:
            raise RuntimeErrorThangix(
                f"Module '{path.name}' does not export: {', '.join(missing)}"
            )
        return {name: exports[name] for name in names}

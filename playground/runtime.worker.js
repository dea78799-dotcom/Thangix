const PYODIDE_VERSION = "0.27.7";
const SOURCE_BASE = "https://raw.githubusercontent.com/dea78799-dotcom/Thangix/main/thangix/";
const MODULES = ["__init__.py", "tokens.py", "lexer.py", "parser.py", "runtime.py"];
let pyodide;
self.postMessage({type: "status", message: "Loading WebAssembly runtime…"});
try {
  const url = "https://cdn.jsdelivr.net/pyodide/v" + PYODIDE_VERSION + "/full/pyodide.mjs";
  const {loadPyodide} = await import(url);
  pyodide = await loadPyodide({indexURL: "https://cdn.jsdelivr.net/pyodide/v" + PYODIDE_VERSION + "/full/"});
  self.postMessage({type: "status", message: "Loading Thangix interpreter…"});
  pyodide.FS.mkdirTree("/home/pyodide/thangix");
  for (const moduleName of MODULES) {
    const response = await fetch(SOURCE_BASE + moduleName);
    if (!response.ok) throw new Error("Cannot load interpreter module: " + moduleName);
    pyodide.FS.writeFile("/home/pyodide/thangix/" + moduleName, await response.text());
  }
  pyodide.runPython([
    "import sys",
    'sys.path.insert(0, "/home/pyodide")',
    "def run_thangix(source):",
    "    from thangix.lexer import Lexer",
    "    from thangix.parser import Parser",
    "    from thangix.runtime import Interpreter",
    "    output = []",
    "    try:",
    "        tokens = Lexer(source).tokenize()",
    "        program = Parser(tokens).parse()",
    "        Interpreter(output=output.append, max_steps=50000).run(program)",
    '        return {"output": output, "error": None}',
    "    except Exception as exc:",
    '        return {"output": output, "error": type(exc).__name__ + ": " + str(exc)}'
  ].join("\n"));
  const version = pyodide.runPython("from thangix import __version__; __version__");
  self.postMessage({type: "ready", version});
} catch (error) {
  self.postMessage({type: "fatal", message: error.message || "Unable to initialize the runtime"});
}
self.onmessage = event => {
  if (!pyodide || event.data?.type !== "run") return;
  const started = performance.now();
  try {
    pyodide.globals.set("thangix_source", event.data.source);
    const result = JSON.parse(pyodide.runPython("import json; json.dumps(run_thangix(thangix_source))"));
    self.postMessage({type: "result", output: result.output, error: result.error, durationMs: Math.round(performance.now() - started)});
  } catch (error) {
    self.postMessage({type: "result", output: [], error: error.message || "Unknown runtime error", durationMs: Math.round(performance.now() - started)});
  }
};
const DEFAULT_CODE = "// Welcome to Thangix Playground\nfn factorial(n) {\n    if n <= 1 {\n        return 1\n    }\n    return n * factorial(n - 1)\n}\n\nlet values = [2, 4, 6]\npush(values, 8)\n\nprint(\"Hello, Thangix!\")\nprint(\"Factorial:\", factorial(5))\nprint(\"Array:\", values)\nprint(\"Length:\", len(values))\n";
const EXAMPLES = {
  hello: DEFAULT_CODE,
  functions: "fn greet(name) {\n    return \"Hello, \" + name\n}\n\nfn factorial(n) {\n    if n <= 1 {\n        return 1\n    }\n    return n * factorial(n - 1)\n}\n\nprint(greet(\"Thangix\"))\nprint(\"5! =\", factorial(5))\n",
  arrays: "let numbers = [10, 20, 30]\npush(numbers, 40)\n\nprint(\"Numbers:\", numbers)\nprint(\"Length:\", len(numbers))\nprint(\"Last:\", pop(numbers))\nprint(\"After pop:\", numbers)\n"
};
const editor = document.querySelector("#code-editor");
const runButton = document.querySelector("#run-button");
const output = document.querySelector("#console-output");
const status = document.querySelector("#runtime-status");
const dot = document.querySelector("#status-dot");
const lineNumbers = document.querySelector("#line-numbers");
const cursorPosition = document.querySelector("#cursor-position");
const executionStatus = document.querySelector("#execution-status");
const executionTime = document.querySelector("#execution-time");
const languageVersion = document.querySelector("#language-version");
const fileState = document.querySelector("#file-state");
let worker, ready = false, running = false, runTimer;
function setRuntimeState(label, state) { status.textContent = label; dot.className = "status-dot" + (state ? " " + state : ""); }
function updateLines() {
  const count = editor.value.split("\n").length;
  lineNumbers.textContent = Array.from({length: count}, (_, i) => i + 1).join("\n");
  const lines = editor.value.slice(0, editor.selectionStart).split("\n");
  cursorPosition.textContent = "Ln " + lines.length + ", Col " + (lines[lines.length - 1].length + 1);
}
function setOutput(text, isError = false) {
  output.textContent = text || "";
  output.classList.toggle("console-error", isError);
  if (!text) output.innerHTML = '<span class="console-placeholder">Run your Thangix program to see output here.</span>';
}
function createWorker() {
  worker = new Worker("./runtime.worker.js", {type: "module"});
  worker.onmessage = ({data}) => {
    if (data.type === "status") { setRuntimeState(data.message, ""); return; }
    if (data.type === "ready") {
      ready = true; setRuntimeState("Browser runtime ready", "ready");
      languageVersion.textContent = "LANGUAGE VERSION · " + data.version; runButton.disabled = false; return;
    }
    if (data.type === "result") {
      clearTimeout(runTimer); running = false; runButton.disabled = !ready;
      const lines = data.output || [];
      setOutput(lines.join("\n") + (data.error ? (lines.length ? "\n" : "") + data.error : ""), Boolean(data.error));
      executionStatus.textContent = data.error ? "Execution failed" : "Finished successfully";
      executionTime.textContent = data.durationMs + " ms"; return;
    }
    if (data.type === "fatal") {
      clearTimeout(runTimer); running = false; ready = false; runButton.disabled = true;
      setRuntimeState("Runtime failed to load", "error"); executionStatus.textContent = data.message;
    }
  };
  worker.onerror = (event) => {
    clearTimeout(runTimer); running = false; ready = false; runButton.disabled = true;
    setRuntimeState("Runtime error", "error"); executionStatus.textContent = event.message || "Worker failed";
  };
}
function runCode() {
  if (!ready || running) return;
  running = true; runButton.disabled = true; setOutput("");
  executionStatus.textContent = "Executing…"; executionTime.textContent = "";
  const startedAt = performance.now();
  worker.postMessage({type: "run", source: editor.value});
  runTimer = setTimeout(() => {
    worker.terminate(); ready = false; running = false;
    setOutput("Execution stopped: the time limit was reached.", true);
    executionStatus.textContent = "Execution timed out"; setRuntimeState("Restarting runtime…", "");
    createWorker();
  }, 12000);
  window.setTimeout(() => { if (running) executionTime.textContent = Math.round(performance.now() - startedAt) + " ms · running"; }, 500);
}
editor.addEventListener("input", () => { updateLines(); localStorage.setItem("thangix-playground-draft", editor.value); fileState.textContent = "Draft saved"; });
editor.addEventListener("scroll", () => { lineNumbers.scrollTop = editor.scrollTop; });
["click", "keyup", "select"].forEach(type => editor.addEventListener(type, updateLines));
editor.addEventListener("keydown", event => {
  if (event.key === "Tab") { event.preventDefault(); editor.setRangeText("    ", editor.selectionStart, editor.selectionEnd, "end"); editor.dispatchEvent(new Event("input")); }
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") { event.preventDefault(); runCode(); }
});
runButton.addEventListener("click", runCode);
document.querySelector("#reset-button").addEventListener("click", () => { editor.value = DEFAULT_CODE; editor.dispatchEvent(new Event("input")); setOutput(""); executionStatus.textContent = "Editor reset"; });
document.querySelector("#clear-button").addEventListener("click", () => { setOutput(""); executionStatus.textContent = "Console cleared"; executionTime.textContent = ""; });
document.querySelectorAll("[data-example]").forEach(button => button.addEventListener("click", () => {
  editor.value = EXAMPLES[button.dataset.example]; editor.dispatchEvent(new Event("input"));
  document.querySelectorAll("[data-example]").forEach(item => item.classList.toggle("active", item === button));
  setOutput(""); executionStatus.textContent = "Example loaded";
}));
editor.value = localStorage.getItem("thangix-playground-draft") || DEFAULT_CODE;
updateLines(); createWorker();
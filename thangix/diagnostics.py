import re
import unicodedata


class DiagnosticError(Exception):
    default_category = "runtime"

    def __init__(self, message, line=None, column=None, *, code=None, hint=None):
        super().__init__(str(message))
        self.message = str(message)
        self.line = line
        self.column = column
        self.category = self.default_category

        # Explicit codes take precedence and remain stable when wording changes.
        classified_code, classified_hint = self._classify(self.message, self.category)
        self.code = code or classified_code
        self.hint = hint or classified_hint

        if self.line is None:
            match = re.search(r" at (\d+):(\d+)$", self.message)
            if match:
                self.line, self.column = int(match.group(1)), int(match.group(2))

    @staticmethod
    def _classify(message, category):
        text = message.lower()
        if category == "lexer":
            if "unexpected character" in text:
                return "E0001", "Remove the unsupported character or replace it with a valid Thangix token."
            if "unterminated string" in text:
                return "E0002", "Close the string with a matching double quote."
            if "invalid escape" in text:
                return "E0003", "Use only supported string escape sequences such as newline and tab."
            return "E0099", "Check the source text near the reported position."
        if category == "parser":
            if "trusted standard module" in text or "file paths and external modules" in text:
                return "E0101", "Import a built-in standard module by its bare name, for example: import math."
            if "expected expression" in text:
                return "E0102", "Add a valid value, variable, function call, or parenthesized expression."
            if "expected" in text:
                return "E0103", "Check the required token and the surrounding punctuation."
            return "E0199", "Review the syntax near the reported position."
        if "undefined variable" in text:
            return "E2001", "Declare the variable with let or check its spelling and scope."
        if "division or modulo by zero" in text:
            return "E2003", "Check that the divisor is not zero before this operation."
        if "index out of range" in text or "index cannot be negative" in text:
            return "E2004", "Check the collection length and use a valid non-negative index."
        if "expects" in text and "argument" in text:
            return "E2005", "Pass the number of arguments required by this function or method."
        if "unknown standard module" in text:
            return "E2006", "Import a module listed in the Thangix standard library."
        if "execution step limit" in text or "exceeds execution limit" in text:
            return "E2007", "Reduce repeated work or split the program into smaller operations."
        if "undefined property" in text or "undefined method" in text:
            return "E2008", "Check that the property or method exists on this struct."
        if "can only be used inside a loop" in text or "can only be used inside a function" in text:
            return "E2009", "Move this control-flow statement into the required function or loop."
        if "uncaught throw" in text:
            return "E2010", "Catch the thrown value with a try/catch block or remove the throw."
        if text.startswith("unknown ") or " has no member " in text or " has no functions" in text:
            return "E2011", "Check the standard-library module name and the member or function it provides."
        if any(term in text for term in (
            "requires a number", "requires a string", "requires an array", "requires integer",
            "must be an integer", "must be integers", "must be strings", "cannot compare",
            "cannot be empty", "minimum exceeds maximum", "non-empty array", "invalid json",
            "invalid constant", "comparable items",
        )) or "type" in text:
            return "E2002", "Check the value types and constraints required by this operation."
        if any(text.startswith(prefix) for prefix in (
            "math.", "string.", "list.", "random.", "json.", "time.",
            "collections.", "io.", "file.",
        )):
            return "E2012", "Check the standard-library operation and its input or file-system conditions."
        if "can only be used inside a loop" in text or "can only be used inside a function" in text:
            return "E2009", "Move this control-flow statement into the required function or loop."
        return "E2099", "Review the operation and the values used by this statement."

    def set_location(self, line, column):
        if self.line is None:
            self.line, self.column = line, column


def _display_width(text, tab_size=8):
    width = 0
    for character in text:
        if character == "\t":
            width += tab_size - (width % tab_size)
        elif unicodedata.combining(character):
            continue
        elif unicodedata.east_asian_width(character) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


def format_diagnostic(error, source, source_name="<input>"):
    if not isinstance(error, DiagnosticError):
        error = DiagnosticError(str(error))

    location = f"{source_name}:{error.line}:{error.column}" if error.line is not None else source_name
    lines = source.splitlines()
    output = [f"error[{error.code}]: {error.message}", f" --> {location}"]

    if error.line is not None and 1 <= error.line <= len(lines):
        line_text = lines[error.line - 1]
        width = len(str(error.line))
        column = max(1, error.column or 1)
        prefix = line_text[:column - 1]
        caret_padding = " " * _display_width(prefix)
        output.extend([
            " " * (width + 1) + " |",
            f" {error.line:>{width}} | {line_text.expandtabs(8)}",
            " " * (width + 1) + " | " + caret_padding + "^",
        ])

    output.append(f" hint: {error.hint}")
    return "\n".join(output)

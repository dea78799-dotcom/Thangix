import difflib
import re
import unicodedata


def suggest_name(name, candidates, *, cutoff=0.72):
    """Return one unambiguous, close identifier match or None."""
    if not isinstance(name, str) or not name or len(name) > 128:
        return None

    choices = []
    seen = {name}
    for candidate in candidates:
        if (
            isinstance(candidate, str)
            and candidate not in seen
            and candidate
            and len(candidate) <= 128
            and abs(len(candidate) - len(name)) <= max(2, len(name) // 2)
        ):
            seen.add(candidate)
            choices.append(candidate)
            if len(choices) >= 512:
                break

    matches = difflib.get_close_matches(name, choices, n=2, cutoff=cutoff)
    if not matches:
        return None
    if len(matches) > 1:
        best = difflib.SequenceMatcher(None, name, matches[0]).ratio()
        second = difflib.SequenceMatcher(None, name, matches[1]).ratio()
        if best - second < 0.08:
            return None
    return matches[0]


class DiagnosticError(Exception):
    default_category = "runtime"

    def __init__(self, message, line=None, column=None, *, code=None, hint=None, suggestion=None):
        super().__init__(str(message))
        self.message = str(message)
        self.line = line
        self.column = column
        self.category = self.default_category

        # Explicit codes take precedence and remain stable when wording changes.
        classified_code, classified_hint = self._classify(self.message, self.category)
        self.code = code or classified_code
        self.hint = hint or classified_hint
        self.suggestion = suggestion

        if self.line is None:
            match = re.search(r" at (\d+):(\d+)$", self.message)
            if match:
                self.line, self.column = int(match.group(1)), int(match.group(2))

        self.stack_trace = []

    def add_stack_frame(self, name, location=None):
        line, column = location if location is not None else (None, None)
        self.stack_trace.append((str(name), line, column))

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
        if "index out of range" in text or "index cannot be negative" in text or "dictionary key not found" in text:
            return "E2004", "Check that the collection is not empty and that the requested key or index exists."
        if "expects" in text and "argument" in text:
            return "E2005", "Pass the number of arguments required by this function or method."
        if "undefined property" in text or "undefined method" in text:
            return "E2008", "Check that the property or method exists on this struct."
        if "can only be used inside a loop" in text or "can only be used inside a function" in text:
            return "E2009", "Move this control-flow statement into the required function or loop."
        if "uncaught throw" in text:
            return "E2010", "Catch the thrown value with a try/catch block or remove the throw."
        if "unknown standard module" in text:
            return "E2006", "Use a module included in the Thangix standard library."
        if "execution step limit" in text or "exceeds execution limit" in text:
            return "E2007", "Reduce repeated work or split the program into smaller operations."
        if any(term in text for term in ("requires a number", "requires a string", "type", "cannot compare", "requires an array", "must be an integer")):
            return "E2002", "Check the value types passed to this operation."
        return "E2099", "Review the operation and the values used by this statement."

    def set_location(self, line, column):
        if self.line is None:
            self.line, self.column = line, column


def _display_width(value):
    width = 0
    for character in value:
        if character == "\t":
            width += 4 - (width % 4)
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
        expanded_line = line_text.expandtabs(4)
        column = max(1, error.column or 1)
        prefix = line_text[:min(column - 1, len(line_text))]
        caret_padding = " " * _display_width(prefix.expandtabs(4))
        width = len(str(error.line))
        output.extend([
            " " * (width + 1) + " |",
            f" {error.line:>{width}} | {expanded_line}",
            " " * (width + 1) + " | " + caret_padding + "^",
        ])

    if error.stack_trace:
        output.append(" stack trace:")
        for name, line, column in error.stack_trace:
            frame_location = (
                f"{source_name}:{line}:{column}"
                if line is not None
                else source_name
            )
            output.append(f"  at {name} ({frame_location})")

    output.append(f" hint: {error.hint}")
    if error.suggestion:
        output.append(f" help: Did you mean '{error.suggestion}'?")
    return "\n".join(output)

from .tokens import Token
import math

MAX_NUMBER_DIGITS = 1234
MAX_STRING_LENGTH = 1_000_000
MAX_SOURCE_SIZE = 5_000_000
MAX_TOKENS = 500_000

KEYWORDS = {"let", "print", "if", "else", "while", "for", "in", "break", "continue", "and", "or", "fn", "struct", "return", "import", "try", "catch", "throw", "true", "false", "null"}

from .diagnostics import DiagnosticError

class LexerError(DiagnosticError):
    default_category = "lexer"

class Lexer:
    def __init__(self, source):
        self.source = source
        self.i = 0
        self.line = 1
        self.column = 1

    def is_at_end(self):
        return self.i >= len(self.source)

    def peek(self, offset=0):
        pos = self.i + offset
        return self.source[pos] if pos < len(self.source) else "\0"

    def advance(self):
        if self.is_at_end():
            return "\0"
        ch = self.source[self.i]
        self.i += 1
        if ch == "\r":
            if self.peek() == "\n":
                self.i += 1
            self.line += 1
            self.column = 1
        elif ch == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return ch

    def tokenize(self):
        if len(self.source) > MAX_SOURCE_SIZE:
            raise LexerError(
                f"Source exceeds {MAX_SOURCE_SIZE} character limit",
                1,
                1,
                code="E0006",
            )
        result = []
        while not self.is_at_end():
            ch = self.peek()
            if ch == "\0":
                raise LexerError("Unexpected character '\\0'", self.line, self.column, code="E0001")
            if ch in " \t":
                self.advance()
            elif ch in "\r\n;":
                line, col = self.line, self.column
                self.advance()
                result.append(Token("NEWLINE", ";" if ch == ";" else "\n", line, col))
            elif ch == "/" and self.peek(1) == "/":
                while not self.is_at_end() and self.peek() not in ("\n", "\r"):
                    if self.peek() == "\0":
                        raise LexerError("Unexpected character '\\0'", self.line, self.column, code="E0001")
                    self.advance()
            elif ch in "0123456789":
                result.append(self.number())
            elif ch.isalpha() or ch == "_":
                result.append(self.identifier())
            elif ch == '"':
                result.append(self.string())
            else:
                line, col = self.line, self.column
                pair = ch + self.peek(1)
                if pair in ("==", "!=", "<=", ">="):
                    self.advance()
                    self.advance()
                    result.append(Token(pair, pair, line, col))
                elif ch in "+-*/%(){},[]<>=!.:":
                    self.advance()
                    result.append(Token(ch, ch, line, col))
                else:
                    raise LexerError(f"Unexpected character {ch!r} at {line}:{col}", line, col, code="E0001")
            if len(result) > MAX_TOKENS:
                raise LexerError(
                    f"Token count exceeds {MAX_TOKENS} token limit",
                    self.line,
                    self.column,
                    code="E0007",
                )
        result.append(Token("EOF", None, self.line, self.column))
        return result

    def number(self):
        line, col = self.line, self.column
        chars = []
        digit_count = 0
        while self.peek() in "0123456789":
            if digit_count >= MAX_NUMBER_DIGITS:
                raise LexerError(f"Numeric literal exceeds {MAX_NUMBER_DIGITS} digit limit", line, col, code="E0004")
            chars.append(self.advance())
            digit_count += 1
        if self.peek() == "." and self.peek(1) in "0123456789":
            chars.append(self.advance())
            while self.peek() in "0123456789":
                if digit_count >= MAX_NUMBER_DIGITS:
                    raise LexerError(f"Numeric literal exceeds {MAX_NUMBER_DIGITS} digit limit", line, col, code="E0004")
                chars.append(self.advance())
                digit_count += 1
            value = float("".join(chars))
            if not math.isfinite(value):
                raise LexerError("Numeric literal is outside the supported range", line, col, code="E0004")
            return Token("NUMBER", value, line, col)
        return Token("NUMBER", int("".join(chars)), line, col)

    def identifier(self):
        line, col = self.line, self.column
        chars = []
        while self.peek().isalnum() or self.peek() == "_":
            chars.append(self.advance())
        value = "".join(chars)
        return Token(value if value in KEYWORDS else "IDENT", value, line, col)

    def string(self):
        line, col = self.line, self.column
        self.advance()
        chars = []

        def append_character(value):
            if len(chars) >= MAX_STRING_LENGTH:
                raise LexerError(
                    "String literal exceeds 1000000 character limit",
                    line,
                    col,
                    code="E0005",
                )
            chars.append(value)

        while self.peek() != '"' and not self.is_at_end():
            if self.peek() == "\0":
                raise LexerError("Unexpected character '\\0'", self.line, self.column, code="E0001")
            if self.peek() in ("\n", "\r"):
                raise LexerError(f"Unterminated string at {line}:{col}", line, col, code="E0002")
            if self.peek() == "\\":
                escape_line, escape_column = self.line, self.column
                self.advance()
                escaped_at_eof = self.is_at_end()
                escaped = self.advance()
                if escaped == "\0" and not escaped_at_eof:
                    raise LexerError("Unexpected character '\\0'", self.line, self.column - 1, code="E0001")
                mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
                if escaped not in mapping:
                    raise LexerError(f"Invalid escape sequence at {escape_line}:{escape_column}", escape_line, escape_column, code="E0003")
                append_character(mapping[escaped])
            else:
                append_character(self.advance())
        if self.peek() != '"':
            raise LexerError(f"Unterminated string at {line}:{col}", line, col, code="E0002")
        self.advance()
        return Token("STRING", "".join(chars), line, col)

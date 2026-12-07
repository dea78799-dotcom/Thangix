from dataclasses import dataclass


class LexerError(Exception):
    pass


@dataclass(frozen=True)
class Token:
    kind: str
    value: object
    line: int
    column: int


KEYWORDS = {
    "module", "use", "export", "entry", "fn", "var", "const", "record",
    "if", "else", "while", "for", "in", "return", "break", "continue",
    "true", "false", "and", "or", "not",
    "i32", "i64", "f32", "f64", "bool", "text", "void",
}

MULTI_CHAR = (":=", "->", "::", "==", "!=", "<=", ">=")
SINGLE_CHAR = set("+-*/%(){}[],;:.<>!=")


class Lexer:
    def __init__(self, source):
        self.source = source
        self.index = 0
        self.line = 1
        self.column = 1

    def peek(self, offset=0):
        position = self.index + offset
        return self.source[position] if position < len(self.source) else "\0"

    def advance(self):
        char = self.peek()
        if char != "\0":
            self.index += 1
            if char == "\n":
                self.line += 1
                self.column = 1
            else:
                self.column += 1
        return char

    def tokenize(self):
        tokens = []
        while self.peek() != "\0":
            char = self.peek()
            if char in " \t\r\n":
                self.advance()
                continue
            if char == "/" and self.peek(1) == "/":
                while self.peek() not in ("\n", "\0"):
                    self.advance()
                continue
            if char.isdigit():
                tokens.append(self.number())
                continue
            if char.isalpha() or char == "_":
                tokens.append(self.identifier())
                continue
            if char == '"':
                tokens.append(self.string())
                continue

            line, column = self.line, self.column
            pair = char + self.peek(1)
            if pair in MULTI_CHAR:
                self.advance()
                self.advance()
                tokens.append(Token(pair, pair, line, column))
            elif char in SINGLE_CHAR:
                self.advance()
                tokens.append(Token(char, char, line, column))
            else:
                raise LexerError(f"Unexpected character {char!r} at {line}:{column}")

        tokens.append(Token("EOF", None, self.line, self.column))
        return tokens

    def number(self):
        line, column = self.line, self.column
        digits = []
        while self.peek().isdigit():
            digits.append(self.advance())
        if self.peek() == "." and self.peek(1).isdigit():
            digits.append(self.advance())
            while self.peek().isdigit():
                digits.append(self.advance())
            value = float("".join(digits))
        else:
            value = int("".join(digits))
        return Token("NUMBER", value, line, column)

    def identifier(self):
        line, column = self.line, self.column
        chars = []
        while self.peek().isalnum() or self.peek() == "_":
            chars.append(self.advance())
        value = "".join(chars)
        return Token(value if value in KEYWORDS else "IDENT", value, line, column)

    def string(self):
        line, column = self.line, self.column
        self.advance()
        chars = []
        escapes = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
        while self.peek() not in ('"', "\0"):
            if self.peek() == "\n":
                raise LexerError(f"Unterminated string at {line}:{column}")
            if self.peek() == "\\":
                self.advance()
                escaped = self.advance()
                if escaped not in escapes:
                    raise LexerError(f"Invalid escape sequence at {self.line}:{self.column}")
                chars.append(escapes[escaped])
            else:
                chars.append(self.advance())
        if self.peek() != '"':
            raise LexerError(f"Unterminated string at {line}:{column}")
        self.advance()
        return Token("STRING", "".join(chars), line, column)

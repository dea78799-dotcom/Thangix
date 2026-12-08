from dataclasses import dataclass

from .diagnostics import DiagnosticError

class ParseError(DiagnosticError):
    default_category = "parser"

@dataclass
class Located: statement: object; line: int; column: int

@dataclass
class Import: name: str
@dataclass
class Literal: value: object
@dataclass
class Variable: name: str
@dataclass
class Unary: operator: str; right: object
@dataclass
class Binary: left: object; operator: str; right: object
@dataclass
class Call: name: str; arguments: list
@dataclass
class Struct: name: str; fields: list; methods: list
@dataclass
class Get: object: object; name: str
@dataclass
class Set: object: object; name: str; value: object
@dataclass
class MethodCall: object: object; name: str; arguments: list
@dataclass
class ArrayLiteral: elements: list
@dataclass
class DictionaryLiteral: entries: list
@dataclass
class Index: collection: object; index: object
@dataclass
class IndexAssign: collection: object; index: object; value: object
@dataclass
class Let: name: str; initializer: object
@dataclass
class Assign: name: str; value: object
@dataclass
class ExpressionStatement: expression: object
@dataclass
class Block: statements: list
@dataclass
class If: condition: object; then_branch: Block; else_branch: object
@dataclass
class While: condition: object; body: Block
@dataclass
class DoWhile: condition: object; body: Block
@dataclass
class Switch: value: object; cases: list; default: object
@dataclass
class For: name: str; iterable: object; body: Block
@dataclass
class Break: pass
@dataclass
class Continue: pass
@dataclass
class Function: name: str; parameters: list; body: Block
@dataclass
class Return: value: object
@dataclass
class Throw: value: object
@dataclass
class TryCatch: try_branch: Block; catch_name: str; catch_branch: Block

PRECEDENCE = {"or": 1, "and": 2, "==": 3, "!=": 3, "<": 3, "<=": 3, ">": 3, ">=": 3, "+": 4, "-": 4, "*": 5, "/": 5, "%": 5}
MAX_STATEMENTS = 100_000

class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.current = 0
        self.statement_count = 0

    def peek(self): return self.tokens[self.current]
    def advance(self):
        token = self.peek()
        if token.kind != "EOF": self.current += 1
        return token
    def check(self, kind): return self.peek().kind == kind
    def match(self, *kinds):
        if self.check_any(*kinds):
            self.advance()
            return True
        return False
    def check_any(self, *kinds): return self.peek().kind in kinds
    def consume(self, kind, message, *, code="E0103"):
        if self.check(kind): return self.advance()
        t = self.peek()
        raise ParseError(f"{message} at {t.line}:{t.column}", t.line, t.column, code=code)
    def skip_newlines(self):
        while self.match("NEWLINE"): pass

    def parse(self):
        statements = []
        try:
            self.skip_newlines()
            while not self.check("EOF"):
                statements.append(self.statement())
                self.skip_newlines()
        except RecursionError:
            token = self.peek()
            raise ParseError(
                "Maximum parser nesting depth exceeded",
                token.line,
                token.column,
                code="E0104",
            ) from None
        return Block(statements)

    def statement(self):
        token = self.peek()
        self.statement_count += 1
        if self.statement_count > MAX_STATEMENTS:
            raise ParseError(
                f"Program exceeds {MAX_STATEMENTS} statement limit",
                token.line,
                token.column,
                code="E0105",
            )
        try:
            return Located(self._statement(), token.line, token.column)
        except ParseError as error:
            error.set_location(token.line, token.column)
            raise

    def _statement(self):
        if self.match("import"):
            return Import(self.consume(
                "IDENT",
                "Expected a trusted standard module name after 'import'; file paths and external modules are not allowed",
                code="E0101"
            ).value)
        if self.match("struct"):
            name = self.consume("IDENT", "Expected struct name").value
            self.skip_newlines()
            self.consume("{", "Expected '{' after struct name")
            fields, methods = [], []
            self.skip_newlines()
            while not self.check("}") and not self.check("EOF"):
                if self.match("fn"):
                    method_name = self.consume("IDENT", "Expected method name").value
                    self.consume("(", "Expected '(' after method name")
                    parameters = []
                    if not self.check(")"):
                        parameters.append(self.consume("IDENT", "Expected parameter name").value)
                        while self.match(","):
                            parameters.append(self.consume("IDENT", "Expected parameter name").value)
                    if len(parameters) != len(set(parameters)):
                        raise ParseError("Duplicate method parameter", code="E0110")
                    self.consume(")", "Expected ')' after method parameters")
                    self.skip_newlines()
                    methods.append(Function(method_name, parameters, self.block()))
                else:
                    self.match("let")
                    fields.append(self.consume("IDENT", "Expected field name").value)
                self.skip_newlines()
            self.consume("}", "Expected '}' after struct body")
            if len(fields) != len(set(fields)):
                raise ParseError("Duplicate struct field", code="E0111")
            method_names = [method.name for method in methods]
            if len(method_names) != len(set(method_names)):
                raise ParseError("Duplicate struct method", code="E0112")
            if set(fields) & set(method_names):
                raise ParseError("A struct field and method cannot share a name", code="E0113")
            return Struct(name, fields, methods)
        if self.match("fn"):
            name = self.consume("IDENT", "Expected function name").value
            self.consume("(", "Expected '(' after function name")
            parameters = []
            if not self.check(")"):
                parameters.append(self.consume("IDENT", "Expected parameter name").value)
                while self.match(","):
                    parameters.append(self.consume("IDENT", "Expected parameter name").value)
            if len(parameters) != len(set(parameters)):
                raise ParseError("Duplicate function parameter", code="E0110")
            self.consume(")", "Expected ')' after parameters")
            self.skip_newlines()
            return Function(name, parameters, self.block())
        if self.match("return"):
            value = None
            if not self.check("NEWLINE") and not self.check("}") and not self.check("EOF"):
                value = self.expression()
            return Return(value)
        if self.match("throw"):
            return Throw(self.expression())
        if self.match("try"):
            self.skip_newlines()
            try_branch = self.block()
            self.skip_newlines()
            self.consume("catch", "Expected 'catch' after try block")
            self.consume("(", "Expected '(' after 'catch'")
            catch_name = self.consume("IDENT", "Expected error variable name").value
            self.consume(")", "Expected ')' after catch variable")
            self.skip_newlines()
            return TryCatch(try_branch, catch_name, self.block())
        if self.match("let"):
            name = self.consume("IDENT", "Expected variable name").value
            self.consume("=", "Expected '=' after variable name")
            return Let(name, self.expression())
        if self.match("print"):
            self.consume("(", "Expected '(' after print")
            args = []
            if not self.check(")"):
                args.append(self.expression())
                while self.match(","): args.append(self.expression())
            self.consume(")", "Expected ')' after print arguments")
            return ExpressionStatement(Call("print", args))
        if self.match("if"):
            condition = self.expression()
            self.skip_newlines()
            then_branch = self.block()
            self.skip_newlines()
            else_branch = self.block() if self.match("else") else None
            return If(condition, then_branch, else_branch)
        if self.match("switch"):
            value = self.expression()
            self.skip_newlines()
            self.consume("{", "Expected '{' after switch value")
            cases, default = [], None
            self.skip_newlines()
            while not self.check("}") and not self.check("EOF"):
                if self.match("case"):
                    if default is not None:
                        raise ParseError("A 'case' branch cannot appear after 'default'", code="E0115")
                    case_value = self.expression()
                    self.skip_newlines()
                    cases.append((case_value, self.block()))
                elif self.match("default"):
                    if default is not None:
                        raise ParseError("A switch statement can contain only one 'default' branch", code="E0115")
                    self.skip_newlines()
                    default = self.block()
                else:
                    token = self.peek()
                    raise ParseError(
                        "Expected 'case' or 'default' in switch body",
                        token.line,
                        token.column,
                        code="E0115",
                    )
                self.skip_newlines()
            self.consume("}", "Expected '}' after switch body")
            if not cases and default is None:
                raise ParseError("A switch statement requires at least one 'case' or 'default' branch", code="E0115")
            return Switch(value, cases, default)
        if self.match("do"):
            self.skip_newlines()
            body = self.block()
            self.skip_newlines()
            self.consume("while", "Expected 'while' after do-while body")
            condition = self.expression()
            return DoWhile(condition, body)
        if self.match("while"):
            condition = self.expression()
            self.skip_newlines()
            return While(condition, self.block())
        if self.match("for"):
            name = self.consume("IDENT", "Expected loop variable after 'for'").value
            self.consume("in", "Expected 'in' after loop variable")
            iterable = self.expression()
            self.skip_newlines()
            return For(name, iterable, self.block())
        if self.match("break"):
            return Break()
        if self.match("continue"):
            return Continue()
        if self.check("IDENT") and self.tokens[self.current + 1].kind == "=":
            name = self.advance().value
            self.advance()
            return Assign(name, self.expression())
        if self.check("IDENT") and self.tokens[self.current + 1].kind in ("[", "."):
            start = self.current
            target = self.expression()
            if self.match("="):
                value = self.expression()
                if isinstance(target, Index):
                    return IndexAssign(target.collection, target.index, value)
                if isinstance(target, Get):
                    return Set(target.object, target.name, value)
                raise ParseError("Invalid assignment target", code="E0114")
            self.current = start
        return ExpressionStatement(self.expression())

    def block(self):
        self.consume("{", "Expected '{' to begin block")
        statements = []
        self.skip_newlines()
        while not self.check("}") and not self.check("EOF"):
            statements.append(self.statement())
            self.skip_newlines()
        self.consume("}", "Expected '}' after block")
        return Block(statements)

    def expression(self, min_precedence=0):
        expr = self.unary()
        while self.peek().kind in PRECEDENCE and PRECEDENCE[self.peek().kind] >= min_precedence:
            op = self.advance().kind
            expr = Binary(expr, op, self.expression(PRECEDENCE[op] + 1))
        return expr

    def unary(self):
        if self.match("-", "!"):
            return Unary(self.tokens[self.current - 1].kind, self.unary())
        return self.primary()

    def primary(self):
        if self.match("NUMBER", "STRING"):
            expr = Literal(self.tokens[self.current - 1].value)
        elif self.match("true"):
            expr = Literal(True)
        elif self.match("false"):
            expr = Literal(False)
        elif self.match("null"):
            expr = Literal(None)
        elif self.match("["):
            elements = []
            if not self.check("]"):
                elements.append(self.expression())
                while self.match(","):
                    if self.check("]"):
                        break
                    elements.append(self.expression())
            self.consume("]", "Expected ']' after array elements")
            expr = ArrayLiteral(elements)
        elif self.match("{"):
            entries = []
            self.skip_newlines()
            if not self.check("}"):
                while True:
                    key = self.consume("STRING", "Dictionary keys must be strings").value
                    self.skip_newlines()
                    self.consume(":", "Expected ':' after dictionary key")
                    self.skip_newlines()
                    entries.append((key, self.expression()))
                    self.skip_newlines()
                    if not self.match(","):
                        break
                    self.skip_newlines()
                    if self.check("}"):
                        break
            self.consume("}", "Expected '}' after dictionary entries")
            expr = DictionaryLiteral(entries)
        elif self.match("IDENT"):
            name = self.tokens[self.current - 1].value
            if self.match("("):
                args = []
                if not self.check(")"):
                    args.append(self.expression())
                    while self.match(","): args.append(self.expression())
                self.consume(")", "Expected ')' after arguments")
                expr = Call(name, args)
            else:
                expr = Variable(name)
        elif self.match("("):
            expr = self.expression()
            self.consume(")", "Expected ')' after expression")
        else:
            t = self.peek()
            raise ParseError(f"Expected expression at {t.line}:{t.column}", t.line, t.column, code="E0102")

        while True:
            if self.match("["):
                index = self.expression()
                self.consume("]", "Expected ']' after index")
                expr = Index(expr, index)
            elif self.match("."):
                if not self.match("IDENT", "print"):
                    t = self.peek()
                    raise ParseError(f"Expected property name after '.' at {t.line}:{t.column}", t.line, t.column, code="E0103")
                name = self.tokens[self.current - 1].value
                if self.match("("):
                    args = []
                    if not self.check(")"):
                        args.append(self.expression())
                        while self.match(","): args.append(self.expression())
                    self.consume(")", "Expected ')' after method arguments")
                    expr = MethodCall(expr, name, args)
                else:
                    expr = Get(expr, name)
            else:
                break
        return expr

from . import ast
from .lexer import Lexer, Token


class ParseError(Exception):
    pass


PRECEDENCE = {
    "or": 1,
    "and": 2,
    "==": 3, "!=": 3, "<": 3, "<=": 3, ">": 3, ">=": 3,
    "+": 4, "-": 4,
    "*": 5, "/": 5, "%": 5,
}


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.current = 0

    @classmethod
    def from_source(cls, source):
        return cls(Lexer(source).tokenize())

    def peek(self):
        return self.tokens[self.current]

    def previous(self):
        return self.tokens[self.current - 1]

    def advance(self):
        token = self.peek()
        if token.kind != "EOF":
            self.current += 1
        return token

    def check(self, *kinds):
        return self.peek().kind in kinds

    def match(self, *kinds):
        if self.check(*kinds):
            self.advance()
            return True
        return False

    def consume(self, kind, message):
        if self.check(kind):
            return self.advance()
        token = self.peek()
        raise ParseError(f"{message} at {token.line}:{token.column}")

    def semicolon(self):
        self.consume(";", "Expected ';' after statement")

    def parse(self):
        self.consume("module", "A v0.8 source file must begin with a module declaration")
        module_name = self.qualified_name()
        self.semicolon()
        imports = []
        declarations = []
        while not self.check("EOF"):
            if self.match("use"):
                imports.append(self.import_decl())
            else:
                declarations.append(self.declaration())
        if not any(item.entry for item in declarations if isinstance(item, ast.FunctionDecl)):
            # Libraries may omit an entry point; executables can validate it later.
            pass
        return ast.Program(module_name, imports, declarations)

    def qualified_name(self):
        parts = [self.consume("IDENT", "Expected module name").value]
        while self.match("."):
            parts.append(self.consume("IDENT", "Expected name after '.'").value)
        return ".".join(parts)

    def import_decl(self):
        path = self.consume("STRING", "Expected quoted module path").value
        self.consume("::", "Expected '::' before imported names")
        self.consume("{", "Expected '{' before imported names")
        names = [self.consume("IDENT", "Expected imported name").value]
        while self.match(","):
            names.append(self.consume("IDENT", "Expected imported name").value)
        self.consume("}", "Expected '}' after imported names")
        self.semicolon()
        if len(names) != len(set(names)):
            raise ParseError("Duplicate name in import list")
        return ast.ImportDecl(path, names)

    def declaration(self):
        exported = self.match("export")
        entry = self.match("entry")
        if self.match("fn"):
            if entry and exported:
                raise ParseError("An entry function cannot be exported")
            return self.function_decl(exported, entry)
        if entry:
            raise ParseError("'entry' must precede a function declaration")
        if self.match("record"):
            return self.record_decl(exported)
        if exported:
            raise ParseError("'export' can only precede a function or record")
        raise ParseError(f"Expected declaration at {self.peek().line}:{self.peek().column}")

    def function_decl(self, exported=False, entry=False):
        name = self.consume("IDENT", "Expected function name").value
        self.consume("(", "Expected '(' after function name")
        parameters = []
        if not self.check(")"):
            parameters.append(self.parameter())
            while self.match(","):
                parameters.append(self.parameter())
        self.consume(")", "Expected ')' after parameters")
        self.consume("->", "Expected '->' before return type")
        return_type = self.type_ref()
        body = self.block()
        names = [parameter.name for parameter in parameters]
        if len(names) != len(set(names)):
            raise ParseError("Duplicate function parameter")
        return ast.FunctionDecl(name, parameters, return_type, body, exported, entry)

    def parameter(self):
        name = self.consume("IDENT", "Expected parameter name").value
        self.consume(":", "Expected ':' before parameter type")
        return ast.Parameter(name, self.type_ref())

    def record_decl(self, exported=False):
        name = self.consume("IDENT", "Expected record name").value
        self.consume("{", "Expected '{' after record name")
        fields = []
        while not self.check("}") and not self.check("EOF"):
            field_name = self.consume("IDENT", "Expected record field name").value
            self.consume(":", "Expected ':' before field type")
            fields.append(ast.FieldDecl(field_name, self.type_ref()))
            self.semicolon()
        self.consume("}", "Expected '}' after record fields")
        names = [item.name for item in fields]
        if len(names) != len(set(names)):
            raise ParseError("Duplicate record field")
        return ast.RecordDecl(name, fields, exported)

    def type_ref(self):
        if self.match("i32", "i64", "f32", "f64", "bool", "text", "void"):
            return ast.TypeRef(self.previous().kind)
        return ast.TypeRef(self.consume("IDENT", "Expected type name").value)

    def block(self):
        self.consume("{", "Expected '{' to begin block")
        statements = []
        while not self.check("}") and not self.check("EOF"):
            statements.append(self.statement())
        self.consume("}", "Expected '}' after block")
        return ast.Block(statements)

    def statement(self):
        if self.match("var", "const"):
            constant = self.previous().kind == "const"
            name = self.consume("IDENT", "Expected variable name").value
            self.consume(":", "Expected ':' before variable type")
            type_ref = self.type_ref()
            self.consume(":=", "Expected ':=' before initializer")
            initializer = self.expression()
            self.semicolon()
            return ast.VarDecl(name, type_ref, initializer, constant)
        if self.match("if"):
            condition = self.expression()
            then_branch = self.block()
            else_branch = self.block() if self.match("else") else None
            return ast.IfStmt(condition, then_branch, else_branch)
        if self.match("while"):
            condition = self.expression()
            return ast.WhileStmt(condition, self.block())
        if self.match("for"):
            name = self.consume("IDENT", "Expected loop variable").value
            self.consume(":", "Expected ':' before loop variable type")
            type_ref = self.type_ref()
            self.consume("in", "Expected 'in' after loop variable type")
            iterable = self.expression()
            return ast.ForStmt(name, type_ref, iterable, self.block())
        if self.match("return"):
            value = None if self.check(";") else self.expression()
            self.semicolon()
            return ast.ReturnStmt(value)
        if self.match("break"):
            self.semicolon()
            return ast.BreakStmt()
        if self.match("continue"):
            self.semicolon()
            return ast.ContinueStmt()
        expression = self.expression()
        if self.match(":="):
            value = self.expression()
            self.semicolon()
            return ast.Assign(expression, value)
        self.semicolon()
        return ast.ExprStmt(expression)

    def expression(self, minimum=0):
        expression = self.unary()
        while self.peek().kind in PRECEDENCE and PRECEDENCE[self.peek().kind] >= minimum:
            operator = self.advance().kind
            expression = ast.Binary(
                expression, operator,
                self.expression(PRECEDENCE[operator] + 1)
            )
        return expression

    def unary(self):
        if self.match("-", "!", "not"):
            return ast.Unary(self.previous().kind, self.unary())
        return self.postfix()

    def postfix(self):
        expression = self.primary()
        while True:
            if self.match("("):
                arguments = []
                if not self.check(")"):
                    arguments.append(self.expression())
                    while self.match(","):
                        arguments.append(self.expression())
                self.consume(")", "Expected ')' after arguments")
                expression = ast.Call(expression, arguments)
            elif self.match("."):
                name = self.consume("IDENT", "Expected member name after '.'").value
                expression = ast.Member(expression, name)
            elif self.match("["):
                index = self.expression()
                self.consume("]", "Expected ']' after index")
                expression = ast.Index(expression, index)
            else:
                return expression

    def primary(self):
        if self.match("NUMBER", "STRING"):
            return ast.Literal(self.previous().value)
        if self.match("true"):
            return ast.Literal(True)
        if self.match("false"):
            return ast.Literal(False)
        if self.match("IDENT", "i32", "i64", "f32", "f64"):
            return ast.Name(self.previous().value)
        if self.match("["):
            elements = []
            if not self.check("]"):
                elements.append(self.expression())
                while self.match(","):
                    elements.append(self.expression())
            self.consume("]", "Expected ']' after array elements")
            return ast.ArrayLiteral(elements)
        if self.match("("):
            expression = self.expression()
            self.consume(")", "Expected ')' after expression")
            return expression
        token = self.peek()
        raise ParseError(f"Expected expression at {token.line}:{token.column}")

from . import parser as ast
from .diagnostics import DiagnosticError
from .runtime import BUILTIN_FUNCTION_NAMES
from .stdlib import MODULES


class SemanticError(DiagnosticError):
    default_category = "semantic"


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.names = set()

    def define(self, name):
        self.names.add(name)

    def contains(self, name):
        scope = self
        while scope is not None:
            if name in scope.names:
                return True
            scope = scope.parent
        return False


class SemanticAnalyzer:
    """Validate lexical names and control-flow context without executing code."""

    def __init__(self):
        self.scope = Scope()
        self.function_depth = 0
        self.loop_depth = 0
        self.location = None
        self.pending_functions = []

    def analyze(self, program):
        self.scope = Scope()
        self.function_depth = 0
        self.loop_depth = 0
        self.location = None
        self.pending_functions = []

        if not isinstance(program, ast.Block):
            self._fail("Semantic analysis requires a program block", "E5099",
                       "Pass the parsed program block to semantic analysis.")
        self._block(program, create_scope=False)
        return program

    def _fail(self, message, code, hint):
        line, column = self.location or (None, None)
        raise SemanticError(message, line, column, code=code, hint=hint)

    def _define_name(self, name):
        if name in BUILTIN_FUNCTION_NAMES:
            self._fail(
                f"Cannot redefine builtin function '{name}'",
                "E5004",
                "Choose a different name for this declaration.",
            )
        self.scope.define(name)

    def _require_name(self, name, *, allow_builtin=True):
        if not self.scope.contains(name) and not (
            allow_builtin and name in BUILTIN_FUNCTION_NAMES
        ):
            self._fail(
                f"Undefined name '{name}'", "E5001",
                "Declare the name in the current or an enclosing scope before using it.",
            )

    def _block(self, block, *, create_scope=True):
        previous = self.scope
        pending = []
        self.pending_functions.append(pending)
        if create_scope:
            self.scope = Scope(previous)
        try:
            for statement in block.statements:
                self._statement(statement)

            if len(self.pending_functions) > 1:
                parent_pending = self.pending_functions[-2]
                parent_pending.extend(pending)
            else:
                for declaration, method, location, defining_scope in pending:
                    previous_location = self.location
                    previous_scope = self.scope
                    self.location = location
                    self.scope = defining_scope
                    try:
                        self._function(declaration, method=method)
                    finally:
                        self.scope = previous_scope
                        self.location = previous_location
        finally:
            self.pending_functions.pop()
            self.scope = previous

    def _function(self, declaration, *, method=False):
        previous_loop_depth = self.loop_depth
        previous_scope = self.scope
        self.function_depth += 1
        self.loop_depth = 0
        self.scope = Scope(previous_scope)
        if method:
            self.scope.define("self")
        for parameter in declaration.parameters:
            self.scope.define(parameter)
        try:
            self._block(declaration.body, create_scope=False)
        finally:
            self.scope = previous_scope
            self.loop_depth = previous_loop_depth
            self.function_depth -= 1

    def _statement(self, node):
        if isinstance(node, ast.Located):
            previous = self.location
            self.location = (node.line, node.column)
            try:
                self._statement(node.statement)
            finally:
                self.location = previous
            return

        if isinstance(node, ast.Block):
            self._block(node)
        elif isinstance(node, ast.Import):
            if node.name not in MODULES:
                self._fail(f"Unknown standard module '{node.name}'", "E5003",
                           "Import a module included in the Thangix standard library.")
            self.scope.define(node.name)
        elif isinstance(node, ast.Let):
            self._expression(node.initializer)
            self._define_name(node.name)
        elif isinstance(node, ast.Assign):
            self._require_name(node.name, allow_builtin=False)
            self._expression(node.value)
        elif isinstance(node, ast.Function):
            self._define_name(node.name)
            self.pending_functions[-1].append((node, False, self.location, self.scope))
        elif isinstance(node, ast.Struct):
            self._define_name(node.name)
            for method in node.methods:
                self.pending_functions[-1].append((method, True, self.location, self.scope))
        elif isinstance(node, ast.Return):
            if self.function_depth == 0:
                self._fail("'return' can only be used inside a function", "E5002",
                           "Move return into a function body.")
            if node.value is not None:
                self._expression(node.value)
        elif isinstance(node, ast.Break):
            if self.loop_depth == 0:
                self._fail("'break' can only be used inside a loop", "E5002",
                           "Move break into a while or for loop body.")
        elif isinstance(node, ast.Continue):
            if self.loop_depth == 0:
                self._fail("'continue' can only be used inside a loop", "E5002",
                           "Move continue into a while or for loop body.")
        elif isinstance(node, ast.Throw):
            self._expression(node.value)
        elif isinstance(node, ast.ExpressionStatement):
            self._expression(node.expression)
        elif isinstance(node, ast.If):
            self._expression(node.condition)
            self._block(node.then_branch)
            if node.else_branch is not None:
                self._block(node.else_branch)
        elif isinstance(node, ast.While):
            self._expression(node.condition)
            self.loop_depth += 1
            try:
                self._block(node.body)
            finally:
                self.loop_depth -= 1
        elif isinstance(node, ast.For):
            self._expression(node.iterable)
            previous = self.scope
            self.scope = Scope(previous)
            self.scope.define(node.name)
            self.loop_depth += 1
            try:
                self._block(node.body)
            finally:
                self.loop_depth -= 1
                self.scope = previous
        elif isinstance(node, ast.TryCatch):
            self._block(node.try_branch)
            previous = self.scope
            self.scope = Scope(previous)
            self.scope.define(node.catch_name)
            try:
                self._block(node.catch_branch, create_scope=False)
            finally:
                self.scope = previous
        elif isinstance(node, ast.Set):
            self._expression(node.object)
            self._expression(node.value)
        elif isinstance(node, ast.IndexAssign):
            self._expression(node.collection)
            self._expression(node.index)
            self._expression(node.value)
        else:
            self._fail(
                f"Unsupported statement in semantic analysis: {type(node).__name__}",
                "E5099",
                "Update the semantic analyzer when a new statement type is added.",
            )

    def _expression(self, node):
        if isinstance(node, ast.Literal):
            return
        if isinstance(node, ast.Variable):
            self._require_name(node.name, allow_builtin=False)
        elif isinstance(node, ast.Unary):
            self._expression(node.right)
        elif isinstance(node, ast.Binary):
            self._expression(node.left)
            self._expression(node.right)
        elif isinstance(node, ast.Call):
            if node.name not in BUILTIN_FUNCTION_NAMES:
                self._require_name(node.name)
            for argument in node.arguments:
                self._expression(argument)
        elif isinstance(node, ast.Get):
            self._expression(node.object)
        elif isinstance(node, ast.MethodCall):
            self._expression(node.object)
            for argument in node.arguments:
                self._expression(argument)
        elif isinstance(node, ast.ArrayLiteral):
            for element in node.elements:
                self._expression(element)
        elif isinstance(node, ast.DictionaryLiteral):
            for _, value in node.entries:
                self._expression(value)
        elif isinstance(node, ast.Index):
            self._expression(node.collection)
            self._expression(node.index)
        else:
            self._fail(
                f"Unsupported expression in semantic analysis: {type(node).__name__}",
                "E5099",
                "Update the semantic analyzer when a new expression type is added.",
            )


def analyze(program):
    return SemanticAnalyzer().analyze(program)

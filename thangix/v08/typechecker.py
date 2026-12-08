from . import ast


class TypeCheckError(Exception):
    pass


NUMERIC = {"i32", "i64", "f32", "f64"}
PRIMITIVES = NUMERIC | {"bool", "text", "void"}


class TypeChecker:
    def __init__(self):
        self.functions = {}
        self.records = {}
        self.entries = []
        self.loop_depth = 0
        self.expression_types = {}
        self.scope_declared = []

    def check(self, program, imported_declarations=()):
        self.functions.clear()
        self.records.clear()
        self.entries.clear()
        self.expression_types.clear()
        self.scope_declared.clear()
        imported_names = set()
        for declaration in imported_declarations:
            if not declaration.exported:
                self.fail(f"Cannot import private declaration '{declaration.name}'")
            if declaration.name in imported_names:
                self.fail(f"Duplicate imported declaration '{declaration.name}'")
            imported_names.add(declaration.name)
            if isinstance(declaration, ast.RecordDecl):
                self.records[declaration.name] = declaration
            elif isinstance(declaration, ast.FunctionDecl):
                self.functions[declaration.name] = declaration

        local_names = set()
        local_records = []
        local_functions = []
        for declaration in program.declarations:
            if declaration.name in local_names or declaration.name in imported_names:
                self.fail(f"Declaration '{declaration.name}' conflicts with another declaration")
            local_names.add(declaration.name)
            if isinstance(declaration, ast.RecordDecl):
                self.records[declaration.name] = declaration
                local_records.append(declaration)
            elif isinstance(declaration, ast.FunctionDecl):
                self.functions[declaration.name] = declaration
                local_functions.append(declaration)
                if declaration.entry:
                    self.entries.append(declaration)

        for record in local_records:
            self.check_record(record)
        for function in local_functions:
            self.check_function(function)
        if len(self.entries) > 1:
            self.fail("A program can declare only one entry function")
        if self.entries:
            entry = self.entries[0]
            if entry.parameters or entry.return_type.name != "void":
                self.fail("The entry function must have no parameters and return void")
        return program

    def check_record(self, record):
        field_names = set()
        for field in record.fields:
            if field.name in field_names:
                self.fail(f"Duplicate field '{field.name}' in record '{record.name}'")
            field_names.add(field.name)
            self.validate_type(field.type_ref, allow_void=False)

    def check_function(self, function):
        return_type = function.return_type.name
        self.validate_type(function.return_type, allow_void=True)
        scope = {}
        for parameter in function.parameters:
            self.validate_type(parameter.type_ref, allow_void=False)
            if parameter.name in scope:
                self.fail(f"Duplicate parameter '{parameter.name}' in function '{function.name}'")
            scope[parameter.name] = (parameter.type_ref.name, False)
        always_returns = self.check_block(function.body, scope, return_type, 0, create_scope=False)
        if return_type != "void" and not always_returns:
            self.fail(f"Function '{function.name}' may finish without returning {return_type}")

    def validate_type(self, type_ref, allow_void):
        name = type_ref.name
        if name == "void" and not allow_void:
            self.fail("The void type is not valid for variables, fields, or parameters")
        if name not in PRIMITIVES and name not in self.records:
            self.fail(f"Unknown type '{name}'")

    def check_block(self, block, parent_scope, return_type, loop_depth, create_scope=True):
        scope = dict(parent_scope) if create_scope else parent_scope
        declared_here = set() if create_scope else set(parent_scope)
        self.scope_declared.append(declared_here)
        try:
            returns = False
            for statement in block.statements:
                statement_returns = self.check_statement(statement, scope, return_type, loop_depth)
                returns = returns or statement_returns
            return returns
        finally:
            self.scope_declared.pop()

    def check_statement(self, statement, scope, return_type, loop_depth):
        if isinstance(statement, ast.VarDecl):
            self.validate_type(statement.type_ref, allow_void=False)
            name = statement.name
            if name in self.scope_declared[-1]:
                self.fail(f"Variable '{name}' is already declared in this scope")
            actual = self.check_expression(statement.initializer, scope)
            expected = statement.type_ref.name
            self.require_same(actual, expected, f"Initializer for '{name}'")
            scope[name] = (expected, statement.constant)
            self.scope_declared[-1].add(name)
            return False

        if isinstance(statement, ast.Assign):
            actual = self.check_expression(statement.value, scope)
            target = statement.target
            if isinstance(target, ast.Name):
                if target.value not in scope:
                    self.fail(f"Unknown variable '{target.value}'")
                expected, constant = scope[target.value]
                if constant:
                    self.fail(f"Cannot assign to constant '{target.value}'")
                self.require_same(actual, expected, f"Assignment to '{target.value}'")
                self.expression_types[id(target)] = expected
                return False
            if isinstance(target, ast.Member):
                expected = self.check_expression(target, scope)
                self.require_same(actual, expected, "Record field assignment")
                return False
            if isinstance(target, ast.Index):
                expected = self.check_expression(target, scope)
                self.require_same(actual, expected, "Indexed assignment")
                return False
            self.fail("Invalid assignment target")

        if isinstance(statement, ast.IfStmt):
            condition = self.check_expression(statement.condition, scope)
            self.require_same(condition, "bool", "If condition")
            then_returns = self.check_block(statement.then_branch, scope, return_type, loop_depth)
            else_returns = (
                self.check_block(statement.else_branch, scope, return_type, loop_depth)
                if statement.else_branch else False
            )
            return then_returns and else_returns

        if isinstance(statement, ast.WhileStmt):
            condition = self.check_expression(statement.condition, scope)
            self.require_same(condition, "bool", "While condition")
            self.check_block(statement.body, scope, return_type, loop_depth + 1)
            return False

        if isinstance(statement, ast.ForStmt):
            iterable_type = self.check_expression(statement.iterable, scope)
            if iterable_type == "text":
                element_type = "text"
            elif iterable_type.startswith("array[") and iterable_type.endswith("]"):
                element_type = iterable_type[6:-1]
            else:
                self.fail("For-loop source must be an array or text")
            self.require_same(element_type, statement.type_ref.name, "For-loop variable")
            loop_scope = dict(scope)
            loop_scope[statement.name] = (element_type, True)
            self.check_block(statement.body, loop_scope, return_type, loop_depth + 1)
            return False

        if isinstance(statement, ast.ReturnStmt):
            if return_type == "void":
                if statement.value is not None:
                    self.fail("A void function cannot return a value")
            else:
                if statement.value is None:
                    self.fail(f"Function must return a value of type {return_type}")
                actual = self.check_expression(statement.value, scope)
                self.require_same(actual, return_type, "Return value")
            return True

        if isinstance(statement, (ast.BreakStmt, ast.ContinueStmt)):
            if loop_depth == 0:
                keyword = "break" if isinstance(statement, ast.BreakStmt) else "continue"
                self.fail(f"'{keyword}' can only be used inside a loop")
            return False

        if isinstance(statement, ast.ExprStmt):
            self.check_expression(statement.expression, scope)
            return False

        self.fail(f"Unsupported statement '{type(statement).__name__}'")

    def check_expression(self, expression, scope):
        result = self._check_expression(expression, scope)
        self.expression_types[id(expression)] = result
        return result

    def _check_expression(self, expression, scope):
        if isinstance(expression, ast.Literal):
            value = expression.value
            if type(value) is bool:
                return "bool"
            if type(value) is int:
                if not -(2 ** 31) <= value < 2 ** 31:
                    self.fail("Integer literal is outside the i32 range")
                return "i32"
            if type(value) is float:
                return "f64"
            if type(value) is str:
                return "text"
            self.fail("Unsupported literal")

        if isinstance(expression, ast.Name):
            if expression.value in scope:
                return scope[expression.value][0]
            if expression.value in self.functions:
                return "function"
            if expression.value in self.records:
                return "type"
            if expression.value in {"output", "range"}:
                return "builtin"
            self.fail(f"Unknown name '{expression.value}'")

        if isinstance(expression, ast.Unary):
            if (
                expression.operator == "-"
                and isinstance(expression.operand, ast.Literal)
                and type(expression.operand.value) is int
                and expression.operand.value == 2 ** 31
            ):
                return "i32"
            operand = self.check_expression(expression.operand, scope)
            if expression.operator == "-":
                if operand not in NUMERIC:
                    self.fail("Unary '-' requires a numeric operand")
                return operand
            if expression.operator in {"!", "not"}:
                self.require_same(operand, "bool", "Logical negation")
                return "bool"

        if isinstance(expression, ast.Binary):
            left = self.check_expression(expression.left, scope)
            right = self.check_expression(expression.right, scope)
            operator = expression.operator
            if operator in {"and", "or"}:
                self.require_same(left, "bool", f"Left operand of '{operator}'")
                self.require_same(right, "bool", f"Right operand of '{operator}'")
                return "bool"
            if operator in {"+", "-", "*", "/", "%"}:
                if operator == "+" and left == right == "text":
                    return "text"
                self.require_same(left, right, f"Operands of '{operator}'")
                if left not in NUMERIC:
                    self.fail(f"Operator '{operator}' requires numeric operands")
                return left
            if operator in {"<", "<=", ">", ">="}:
                self.require_same(left, right, f"Operands of '{operator}'")
                if left not in NUMERIC:
                    self.fail(f"Operator '{operator}' requires numeric operands")
                return "bool"
            if operator in {"==", "!="}:
                self.require_same(left, right, f"Operands of '{operator}'")
                return "bool"

        if isinstance(expression, ast.Call):
            if not isinstance(expression.callee, ast.Name):
                self.fail("Only named functions and record constructors can be called in v0.8")
            name = expression.callee.value
            if name in NUMERIC:
                if len(expression.arguments) != 1:
                    self.fail(f"{name}() expects exactly one numeric argument")
                source_type = self.check_expression(expression.arguments[0], scope)
                if source_type not in NUMERIC:
                    self.fail(f"{name}() requires a numeric argument, got {source_type}")
                return name
            if name == "output":
                for argument in expression.arguments:
                    self.check_expression(argument, scope)
                return "void"
            if name == "range":
                if not 1 <= len(expression.arguments) <= 3:
                    self.fail("range() expects 1 to 3 arguments")
                for argument in expression.arguments:
                    self.require_same(self.check_expression(argument, scope), "i32", "range() argument")
                return "array[i32]"
            if name in self.records:
                if expression.arguments:
                    self.fail(f"Record constructor '{name}' currently expects no arguments")
                return name
            function = self.functions.get(name)
            if function is None:
                self.fail(f"Unknown function '{name}'")
            if len(expression.arguments) != len(function.parameters):
                self.fail(
                    f"Function '{name}' expects {len(function.parameters)} argument(s), "
                    f"got {len(expression.arguments)}"
                )
            for argument, parameter in zip(expression.arguments, function.parameters):
                actual = self.check_expression(argument, scope)
                self.require_same(actual, parameter.type_ref.name, f"Argument '{parameter.name}'")
            return function.return_type.name

        if isinstance(expression, ast.Member):
            object_type = self.check_expression(expression.object, scope)
            record = self.records.get(object_type)
            if record is None:
                self.fail(f"Type '{object_type}' has no fields")
            for field in record.fields:
                if field.name == expression.name:
                    return field.type_ref.name
            self.fail(f"Record '{object_type}' has no field '{expression.name}'")

        if isinstance(expression, ast.Index):
            object_type = self.check_expression(expression.object, scope)
            index_type = self.check_expression(expression.index, scope)
            self.require_same(index_type, "i32", "Index")
            if object_type == "text":
                return "text"
            if object_type.startswith("array[") and object_type.endswith("]"):
                return object_type[6:-1]
            self.fail(f"Type '{object_type}' cannot be indexed")

        if isinstance(expression, ast.ArrayLiteral):
            if not expression.elements:
                self.fail("An empty array needs an explicit element type")
            element_type = self.check_expression(expression.elements[0], scope)
            for element in expression.elements[1:]:
                self.require_same(self.check_expression(element, scope), element_type, "Array element")
            return f"array[{element_type}]"

        self.fail(f"Unsupported expression '{type(expression).__name__}'")

    @staticmethod
    def require_same(actual, expected, context):
        if actual != expected:
            raise TypeCheckError(f"{context}: expected {expected}, got {actual}")

    @staticmethod
    def fail(message):
        raise TypeCheckError(message)

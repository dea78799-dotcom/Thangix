"""Typed, syntax-independent intermediate representation for Thangix v0.8.

This first IR stage is an immutable typed tree. It deliberately does not execute
code; a later lowering pass can turn it into basic blocks and bytecode.
"""
from dataclasses import dataclass

from . import ast
from .typechecker import TypeChecker


IR_VERSION = "0.1.0"


class IRLoweringError(Exception):
    """Raised when a checked AST cannot be represented in the v0.8 IR."""


@dataclass(frozen=True)
class IRExpression:
    opcode: str
    type_name: str
    operands: tuple = ()
    value: object = None
    name: str = None
    operator: str = None


@dataclass(frozen=True)
class IRStatement:
    opcode: str
    operands: tuple = ()
    name: str = None
    type_name: str = None
    constant: bool = False


@dataclass(frozen=True)
class IRBlock:
    statements: tuple


@dataclass(frozen=True)
class IRParameter:
    name: str
    type_name: str


@dataclass(frozen=True)
class IRField:
    name: str
    type_name: str


@dataclass(frozen=True)
class IRFunction:
    name: str
    parameters: tuple
    return_type: str
    body: IRBlock
    exported: bool = False
    entry: bool = False


@dataclass(frozen=True)
class IRRecord:
    name: str
    fields: tuple
    exported: bool = False


@dataclass(frozen=True)
class IRImport:
    path: str
    names: tuple
    module_name: str = None


@dataclass(frozen=True)
class IRModule:
    module_name: str
    imports: tuple
    declarations: tuple


@dataclass(frozen=True)
class IRProject:
    entry_module: str
    modules: tuple


class _Lowerer:
    def __init__(self, expression_types, record_names=()):
        self.expression_types = expression_types
        self.record_names = set(record_names)
        self.scopes = []
        self.next_binding = 0

    def bind(self, name):
        binding = f"$local{self.next_binding}:{name}"
        self.next_binding += 1
        self.scopes[-1][name] = binding
        return binding

    def resolve(self, name):
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return name

    def expression(self, node):
        type_name = self.expression_types.get(id(node))
        if type_name is None:
            if (
                isinstance(node, ast.Unary)
                and node.operator == "-"
                and isinstance(node.operand, ast.Literal)
                and type(node.operand.value) is int
                and node.operand.value == 2 ** 31
            ):
                return IRExpression("constant", "i32", value=-(2 ** 31))
            raise IRLoweringError(
                f"Missing checked type for expression '{type(node).__name__}'"
            )

        if isinstance(node, ast.Literal):
            return IRExpression("constant", type_name, value=node.value)
        if isinstance(node, ast.Name):
            return IRExpression("name", type_name, name=self.resolve(node.value))
        if isinstance(node, ast.Unary):
            return IRExpression(
                "unary", type_name, (self.expression(node.operand),),
                operator=node.operator,
            )
        if isinstance(node, ast.Binary):
            return IRExpression(
                "binary", type_name,
                (self.expression(node.left), self.expression(node.right),),
                operator=node.operator,
            )
        if isinstance(node, ast.Call):
            name = node.callee.value
            operands = tuple(self.expression(item) for item in node.arguments)
            opcode = "cast" if name in {"i32", "i64", "f32", "f64"} else "call"
            if name in {"output", "range"}:
                opcode = "builtin"
            if name in self.record_names:
                opcode = "record_construct"
            return IRExpression(opcode, type_name, operands, name=name)
        if isinstance(node, ast.Member):
            return IRExpression(
                "field_get", type_name, (self.expression(node.object),),
                name=node.name,
            )
        if isinstance(node, ast.Index):
            return IRExpression(
                "index_get", type_name,
                (self.expression(node.object), self.expression(node.index)),
            )
        if isinstance(node, ast.ArrayLiteral):
            return IRExpression(
                "array", type_name,
                tuple(self.expression(item) for item in node.elements),
            )
        raise IRLoweringError(f"Unsupported expression '{type(node).__name__}'")

    def block(self, node, create_scope=True):
        if create_scope:
            self.scopes.append({})
        statements = tuple(self.statement(item) for item in node.statements)
        if create_scope:
            self.scopes.pop()
        return IRBlock(statements)

    def statement(self, node):
        if isinstance(node, ast.VarDecl):
            initializer = self.expression(node.initializer)
            binding = self.bind(node.name)
            return IRStatement(
                "declare", (initializer,),
                name=binding, type_name=node.type_ref.name,
                constant=node.constant,
            )
        if isinstance(node, ast.Assign):
            return IRStatement(
                "assign",
                (self.expression(node.target), self.expression(node.value)),
            )
        if isinstance(node, ast.IfStmt):
            operands = [self.expression(node.condition), self.block(node.then_branch)]
            if node.else_branch is not None:
                operands.append(self.block(node.else_branch))
            return IRStatement("if", tuple(operands))
        if isinstance(node, ast.WhileStmt):
            return IRStatement(
                "while", (self.expression(node.condition), self.block(node.body))
            )
        if isinstance(node, ast.ForStmt):
            iterable = self.expression(node.iterable)
            self.scopes.append({})
            binding = self.bind(node.name)
            body = self.block(node.body, create_scope=False)
            self.scopes.pop()
            return IRStatement(
                "for", (iterable, body),
                name=binding, type_name=node.type_ref.name, constant=True,
            )
        if isinstance(node, ast.ReturnStmt):
            operands = () if node.value is None else (self.expression(node.value),)
            return IRStatement("return", operands)
        if isinstance(node, ast.BreakStmt):
            return IRStatement("break")
        if isinstance(node, ast.ContinueStmt):
            return IRStatement("continue")
        if isinstance(node, ast.ExprStmt):
            return IRStatement("evaluate", (self.expression(node.expression),))
        raise IRLoweringError(f"Unsupported statement '{type(node).__name__}'")


def lower_program(program, expression_types, record_names=(), import_modules=None):
    """Lower one already type-checked source module to immutable typed IR."""
    local_records = {item.name for item in program.declarations if isinstance(item, ast.RecordDecl)}
    lowerer = _Lowerer(expression_types, set(record_names) | local_records)
    declarations = []
    for declaration in program.declarations:
        if isinstance(declaration, ast.RecordDecl):
            declarations.append(IRRecord(
                declaration.name,
                tuple(IRField(item.name, item.type_ref.name) for item in declaration.fields),
                declaration.exported,
            ))
        elif isinstance(declaration, ast.FunctionDecl):
            lowerer.scopes = [{}]
            parameters = tuple(
                IRParameter(lowerer.bind(item.name), item.type_ref.name)
                for item in declaration.parameters
            )
            body = lowerer.block(declaration.body, create_scope=False)
            lowerer.scopes = []
            declarations.append(IRFunction(
                declaration.name, parameters, declaration.return_type.name,
                body, declaration.exported, declaration.entry,
            ))
        else:
            raise IRLoweringError(
                f"Unsupported declaration '{type(declaration).__name__}'"
            )
    return IRModule(
        program.module_name,
        tuple(IRImport(item.path, tuple(item.names), (import_modules or {}).get(item.path)) for item in program.imports),
        tuple(declarations),
    )


def lower_module_graph(graph):
    """Type-check and lower every module in dependency order."""
    graph.check_types()
    modules = []
    for unit in graph.dependency_order:
        imported = []
        for import_decl in unit.program.imports:
            dependency = unit.dependency_by_import[import_decl.path]
            imported.extend(dependency.exports[name] for name in import_decl.names)
        checker = TypeChecker()
        checker.check(unit.program, imported_declarations=imported)
        import_modules = {
            item.path: unit.dependency_by_import[item.path].program.module_name
            for item in unit.program.imports
        }
        modules.append(lower_program(
            unit.program, checker.expression_types, checker.records, import_modules
        ))
    return IRProject(graph.entry.program.module_name, tuple(modules))

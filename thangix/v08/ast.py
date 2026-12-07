from dataclasses import dataclass, field


@dataclass(frozen=True)
class TypeRef:
    name: str


@dataclass
class Program:
    module_name: str
    imports: list = field(default_factory=list)
    declarations: list = field(default_factory=list)


@dataclass
class ImportDecl:
    path: str
    names: list


@dataclass
class FunctionDecl:
    name: str
    parameters: list
    return_type: TypeRef
    body: object
    exported: bool = False
    entry: bool = False


@dataclass
class Parameter:
    name: str
    type_ref: TypeRef


@dataclass
class RecordDecl:
    name: str
    fields: list
    exported: bool = False


@dataclass
class FieldDecl:
    name: str
    type_ref: TypeRef


@dataclass
class VarDecl:
    name: str
    type_ref: TypeRef
    initializer: object
    constant: bool = False


@dataclass
class Assign:
    target: object
    value: object


@dataclass
class Block:
    statements: list


@dataclass
class IfStmt:
    condition: object
    then_branch: Block
    else_branch: object = None


@dataclass
class WhileStmt:
    condition: object
    body: Block


@dataclass
class ForStmt:
    name: str
    type_ref: TypeRef
    iterable: object
    body: Block


@dataclass
class ReturnStmt:
    value: object = None


@dataclass
class BreakStmt:
    pass


@dataclass
class ContinueStmt:
    pass


@dataclass
class ExprStmt:
    expression: object


@dataclass
class Literal:
    value: object


@dataclass
class Name:
    value: str


@dataclass
class Unary:
    operator: str
    operand: object


@dataclass
class Binary:
    left: object
    operator: str
    right: object


@dataclass
class Call:
    callee: object
    arguments: list


@dataclass
class Member:
    object: object
    name: str


@dataclass
class Index:
    object: object
    index: object


@dataclass
class ArrayLiteral:
    elements: list

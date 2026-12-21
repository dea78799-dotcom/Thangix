from . import parser as ast
from .diagnostics import DiagnosticError
from .function_dependencies import function_dependency_plan
from .types import (
    ANY, BOOL, FLOAT, INT, NULL, STRING, UNKNOWN,
    array_of, dict_of, function_type, literal_type, module_type, record_of, struct_type, union_of,
)
from .type_signatures import BUILTINS, MODULES as MODULE_SIGNATURES, Signature


class TypeAnalysisError(DiagnosticError):
    default_category = "type"


class TypeScope:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}
        self.function_mutations = {}
        self.collection_ids = {}
        self.binding_ids = {}
        self.binding_alias_sources = {}
        self.function_return_aliases = {}

    @staticmethod
    def _is_mutable_collection(value):
        if value.kind in ("Array", "Dict"):
            return True
        if value.kind == "Union":
            return any(TypeScope._is_mutable_collection(member) for member in value.arguments)
        return False

    def _binding_scope(self, name):
        scope = self
        while scope is not None:
            if name in scope.values:
                return scope
            scope = scope.parent
        return None

    def _collection_bindings(self, name):
        binding = self._binding_scope(name)
        if binding is None:
            return ()
        token = binding.collection_ids.get(name)
        if token is None:
            return ((binding, name),)
        result = []
        scope = self
        while scope is not None:
            result.extend(
                (scope, candidate)
                for candidate, candidate_token in scope.collection_ids.items()
                if candidate_token is token
            )
            scope = scope.parent
        return tuple(result)

    def set_alias_source(self, name, summary):
        binding = self._binding_scope(name)
        if binding is not None:
            binding.binding_alias_sources[name] = summary

    @staticmethod
    def _alias_summary_references_binding(summary, binding_id):
        if not isinstance(summary, tuple) or len(summary) != 2:
            return False
        kind, value = summary
        if kind in ("binding", "nested_binding"):
            return value is binding_id
        if kind == "ambiguous":
            return any(
                TypeScope._alias_summary_references_binding(item, binding_id)
                for item in value
            )
        return False

    def _clear_alias_sources_for_binding(self, binding_id):
        scope = self
        while scope is not None:
            for name, summary in tuple(scope.binding_alias_sources.items()):
                if self._alias_summary_references_binding(summary, binding_id):
                    scope.binding_alias_sources.pop(name, None)
            scope = scope.parent

    def _clear_function_return_aliases_for_binding(self, binding_id):
        scope = self
        while scope is not None:
            for name, summary in tuple(scope.function_return_aliases.items()):
                if self._alias_summary_references_binding(summary, binding_id):
                    scope.function_return_aliases.pop(name, None)
            scope = scope.parent

    def bind_alias(self, name, target):
        binding = self._binding_scope(name)
        source = self._binding_scope(target)
        if binding is not None:
            binding_id = binding.binding_ids.get(name)
            if binding_id is not None and name != target:
                self._clear_alias_sources_for_binding(binding_id)
            binding.binding_alias_sources.pop(name, None)
        if binding is None:
            return
        source_value = source.values[target] if source is not None else UNKNOWN
        if source is None or (
            not self._is_mutable_collection(source_value)
            and source_value not in (ANY, UNKNOWN)
        ):
            binding.collection_ids.pop(name, None)
            return
        token = source.collection_ids.get(target)
        if token is None:
            token = object()
            source.collection_ids[target] = token
        binding.collection_ids[name] = token

    def bind_alias_to_id(self, name, binding_id):
        binding = self._binding_scope(name)
        if binding is None:
            return
        binding.binding_alias_sources.pop(name, None)
        source = None
        source_name = None
        scope = self
        while scope is not None and source is None:
            for candidate, candidate_id in scope.binding_ids.items():
                if candidate_id is binding_id:
                    source = scope
                    source_name = candidate
                    break
            scope = scope.parent
        if source is None or not self._is_mutable_collection(source.values[source_name]):
            binding.collection_ids.pop(name, None)
            return
        token = source.collection_ids.get(source_name)
        if token is None:
            token = object()
            source.collection_ids[source_name] = token
        binding.collection_ids[name] = token

    def invalidate_collection_by_id(self, binding_id):
        target_scope = None
        target_name = None
        scope = self
        while scope is not None and target_scope is None:
            for name, candidate_id in scope.binding_ids.items():
                if candidate_id is binding_id:
                    target_scope = scope
                    target_name = name
                    break
            scope = scope.parent
        if target_scope is None:
            return
        token = target_scope.collection_ids.get(target_name)
        if token is None:
            target_scope.values[target_name] = ANY
            target_scope.collection_ids.pop(target_name, None)
            target_scope.binding_alias_sources.pop(target_name, None)
            return
        scope = self
        while scope is not None:
            for name, candidate_token in tuple(scope.collection_ids.items()):
                if candidate_token is token:
                    scope.values[name] = ANY
                    scope.collection_ids.pop(name, None)
                    scope.binding_alias_sources.pop(name, None)
            scope = scope.parent

    def invalidate_all_collections(self):
        scope = self
        while scope is not None:
            for name, value in tuple(scope.values.items()):
                if self._is_mutable_collection(value) or name in scope.collection_ids:
                    scope.values[name] = ANY
                    scope.collection_ids.pop(name, None)
                    scope.binding_alias_sources.pop(name, None)
            scope = scope.parent

    def detach_alias(self, name):
        binding = self._binding_scope(name)
        if binding is None:
            return
        binding_id = binding.binding_ids.get(name)
        if binding_id is not None:
            self._clear_alias_sources_for_binding(binding_id)
        binding.binding_alias_sources.pop(name, None)
        if self._is_mutable_collection(binding.values[name]):
            binding.collection_ids[name] = object()
        else:
            binding.collection_ids.pop(name, None)

    def define(self, name, value):
        previous_id = self.binding_ids.get(name)
        if previous_id is not None:
            self._clear_alias_sources_for_binding(previous_id)
            self._clear_function_return_aliases_for_binding(previous_id)
        self.values[name] = value
        self.binding_ids[name] = object()
        self.binding_alias_sources.pop(name, None)
        self.function_return_aliases.pop(name, None)
        if self._is_mutable_collection(value):
            self.collection_ids[name] = object()
        else:
            self.collection_ids.pop(name, None)

    def get(self, name):
        scope = self
        while scope is not None:
            if name in scope.values:
                return scope.values[name]
            scope = scope.parent
        return UNKNOWN

    def assign(self, name, value):
        scope = self._binding_scope(name)
        if scope is not None:
            previous = scope.values[name]
            if previous != value:
                scope.function_return_aliases.pop(name, None)
            scope.values[name] = previous if previous == value else ANY
            if not self._is_mutable_collection(scope.values[name]):
                scope.collection_ids.pop(name, None)

    def assign_exact(self, name, value):
        scope = self._binding_scope(name)
        if scope is not None:
            scope.values[name] = value
            if self._is_mutable_collection(value):
                scope.collection_ids.setdefault(name, object())
            else:
                scope.collection_ids.pop(name, None)

    def assign_dict_key(self, name, key, value_type):
        for scope, binding_name in self._collection_bindings(name):
            previous = scope.values[binding_name]
            if previous.kind != "Dict":
                scope.values[binding_name] = ANY
            elif previous.fields is None:
                scope.values[binding_name] = dict_of(union_of(previous.arguments[1], value_type))
            else:
                fields = dict(previous.fields)
                fields[key] = union_of(fields[key], value_type) if key in fields else value_type
                scope.values[binding_name] = record_of(fields)

    def widen_collection(self, name, value_type):
        for scope, binding_name in self._collection_bindings(name):
            previous = scope.values[binding_name]
            if previous.kind == "Array":
                scope.values[binding_name] = array_of(union_of(previous.arguments[0], value_type))
            elif previous.kind == "Dict":
                if previous.fields == ():
                    scope.values[binding_name] = dict_of(value_type)
                else:
                    scope.values[binding_name] = dict_of(union_of(previous.arguments[1], value_type))
            else:
                scope.values[binding_name] = ANY

    def invalidate_collection(self, name):
        for scope, binding_name in self._collection_bindings(name):
            scope.values[binding_name] = ANY
            scope.collection_ids.pop(binding_name, None)
            scope.binding_alias_sources.pop(binding_name, None)


class _FunctionSignature:
    def __init__(self, parameters, returns):
        self.minimum = self.maximum = len(parameters)
        self.parameters = parameters
        self.returns = returns
        self.variadic = None


class TypeChecker:
    """Conservative expression inference; this pass never evaluates Thangix code."""

    def __init__(self):
        self.scope = TypeScope()
        self.location = None
        self._last_location = None
        self.pending_functions = []
        self.struct_fields = {}
        self.struct_field_types = {}
        self.struct_methods = {}
        self._method_mutation_effects = {}
        self._method_return_aliases = {}
        self._recursive_function_names = set()
        self._recursive_method_names = set()
        self._recursive_method_struct = None
        self._active_parameter_constraints = None
        self._active_parameter_scope = None
        self._parameter_constraint_conflicts = set()
        self._active_parameter_aliases = None
        self._active_parameter_mutation_effects = None
        self._active_return_captured_binding_ids = None
        self._active_return_parameter_ids = None
        self._active_return_aliases = None
        self._last_return_alias_summary = None

    def analyze(self, program):
        if not isinstance(program, ast.Block):
            self._fail(
                "Type analysis requires a program block",
                "E5199",
                "Pass the parsed program block to type analysis.",
            )
        self._last_location = None
        try:
            self._block(program, create_scope=False)
        except RecursionError:
            self._fail(
                "Maximum type analysis nesting depth exceeded",
                "E5198",
                "Reduce deeply nested expressions or blocks before type analysis.",
            )
        return program

    def _fail(self, message, code, hint):
        line, column = self.location or self._last_location or (None, None)
        raise TypeAnalysisError(message, line, column, code=code, hint=hint)

    def _block(self, block, *, create_scope=True):
        previous = self.scope
        pending = []
        self.pending_functions.append(pending)
        if create_scope:
            self.scope = TypeScope(previous)
        try:
            declarations = []
            function_declarations = []
            for wrapped in block.statements:
                declaration = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
                if isinstance(declaration, ast.Import):
                    self.scope.define(declaration.name, module_type(declaration.name))
                elif isinstance(declaration, ast.Function):
                    self.scope.define(declaration.name, function_type((UNKNOWN,) * len(declaration.parameters), UNKNOWN))
                    declarations.append((declaration, False))
                    function_declarations.append(declaration)
                elif isinstance(declaration, ast.Struct):
                    self.scope.define(declaration.name, struct_type(declaration.name))
                    self.struct_fields[declaration.name] = set(declaration.fields)
                    self.struct_field_types[declaration.name] = {
                        field: NULL for field in declaration.fields
                    }
                    self.struct_methods[declaration.name] = {
                        method.name: function_type((UNKNOWN,) * len(method.parameters), UNKNOWN)
                        for method in declaration.methods
                    }
                    declarations.extend((method, True, declaration.name) for method in declaration.methods)
            for wrapped in block.statements:
                node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
                previous_location = self.location
                if isinstance(wrapped, ast.Located):
                    self.location = (wrapped.line, wrapped.column)
                    self._last_location = self.location
                try:
                    if isinstance(node, ast.Let):
                        value_type = self._scan_expression_type(node.initializer)
                        self.scope.define(node.name, value_type)
                        self._bind_collection_value(node.name, node.initializer, value_type)
                    elif isinstance(node, ast.Assign):
                        value_type = self._scan_expression_type(node.value)
                        self.scope.assign(node.name, value_type)
                        self._bind_collection_value(node.name, node.value, value_type)
                finally:
                    self.location = previous_location
            self._collect_struct_field_writes(block)
            active_functions = [
                (declaration.name, declaration)
                for declaration in function_declarations
                if self.scope.values.get(declaration.name) is not None
                and self.scope.values[declaration.name].kind == "Function"
            ]
            inference_order, recursive_functions = function_dependency_plan(active_functions, BUILTINS)
            for index in inference_order:
                if index in recursive_functions:
                    continue
                declaration = active_functions[index][1]
                signature = self._infer_function_signature(declaration)
                self.scope.assign_exact(declaration.name, signature)
            for index in recursive_functions:
                name, declaration = active_functions[index]
                current = self.scope.get(name)
                parameters = self._infer_parameter_types(declaration)
                self.scope.assign_exact(
                    name,
                    function_type(parameters, current.return_type),
                )
            for _ in range(len(recursive_functions) + 1):
                previous_effects = tuple(
                    (
                        active_functions[index][0],
                        self.scope.function_mutations.get(active_functions[index][0], ()),
                    )
                    for index in recursive_functions
                )
                for index in inference_order:
                    if index not in recursive_functions:
                        continue
                    name, declaration = active_functions[index]
                    current = self.scope.get(name)
                    parameters = self._infer_parameter_types(declaration)
                    self.scope.assign_exact(
                        name,
                        function_type(parameters, current.return_type),
                    )
                current_effects = tuple(
                    (
                        active_functions[index][0],
                        self.scope.function_mutations.get(active_functions[index][0], ()),
                    )
                    for index in recursive_functions
                )
                if current_effects == previous_effects:
                    break
            self._infer_recursive_functions(
                active_functions,
                inference_order,
                recursive_functions,
            )
            for index in inference_order:
                if index in recursive_functions:
                    continue
                declaration = active_functions[index][1]
                signature = self._infer_function_signature(declaration)
                self.scope.assign_exact(declaration.name, signature)
            methods_by_struct = {}
            for entry in declarations:
                declaration, method = entry[:2]
                if method:
                    methods_by_struct.setdefault(entry[2], []).append(declaration)
            for struct_name, methods in methods_by_struct.items():
                active_methods = [(method.name, method) for method in methods]
                method_order, recursive_methods = function_dependency_plan(
                    active_methods,
                    BUILTINS,
                    method_receiver="self",
                )
                for index in method_order:
                    if index in recursive_methods:
                        continue
                    declaration = active_methods[index][1]
                    signature = self._infer_function_signature(
                        declaration, method=True, struct_name=struct_name
                    )
                    self.struct_methods[struct_name][declaration.name] = signature
                for index in recursive_methods:
                    name, declaration = active_methods[index]
                    current = self.struct_methods[struct_name][name]
                    parameters = self._infer_parameter_types(
                        declaration, method=True, struct_name=struct_name
                    )
                    self.struct_methods[struct_name][name] = function_type(
                        parameters, current.return_type
                    )
                for _ in range(len(recursive_methods) + 1):
                    previous_effects = tuple(
                        (
                            active_methods[index][0],
                            self._method_mutation_effects.get((struct_name, active_methods[index][0]), ()),
                        )
                        for index in sorted(recursive_methods)
                    )
                    previous_signatures = tuple(
                        self.struct_methods[struct_name][active_methods[index][0]]
                        for index in sorted(recursive_methods)
                    )
                    for index in method_order:
                        if index not in recursive_methods:
                            continue
                        name, declaration = active_methods[index]
                        current = self.struct_methods[struct_name][name]
                        parameters = self._infer_parameter_types(
                            declaration, method=True, struct_name=struct_name
                        )
                        self.struct_methods[struct_name][name] = function_type(
                            parameters, current.return_type
                        )
                    current_effects = tuple(
                        (
                            active_methods[index][0],
                            self._method_mutation_effects.get((struct_name, active_methods[index][0]), ()),
                        )
                        for index in sorted(recursive_methods)
                    )
                    current_signatures = tuple(
                        self.struct_methods[struct_name][active_methods[index][0]]
                        for index in sorted(recursive_methods)
                    )
                    if (
                        current_effects == previous_effects
                        and current_signatures == previous_signatures
                    ):
                        break
                self._infer_recursive_methods(
                    active_methods,
                    method_order,
                    recursive_methods,
                    struct_name,
                )
                for index in method_order:
                    if index in recursive_methods:
                        continue
                    declaration = active_methods[index][1]
                    signature = self._infer_function_signature(
                        declaration, method=True, struct_name=struct_name
                    )
                    self.struct_methods[struct_name][declaration.name] = signature
            for index in inference_order:
                if index in recursive_functions:
                    continue
                declaration = active_functions[index][1]
                signature = self._infer_function_signature(declaration)
                self.scope.assign_exact(declaration.name, signature)
            for _ in range(len(recursive_functions) + 1):
                previous_effects = tuple(
                    (
                        active_functions[index][0],
                        self.scope.function_mutations.get(active_functions[index][0], ()),
                    )
                    for index in sorted(recursive_functions)
                )
                for index in inference_order:
                    if index not in recursive_functions:
                        continue
                    name, declaration = active_functions[index]
                    current = self.scope.get(name)
                    parameters = self._infer_parameter_types(declaration)
                    self.scope.assign_exact(
                        name,
                        function_type(parameters, current.return_type),
                    )
                current_effects = tuple(
                    (
                        active_functions[index][0],
                        self.scope.function_mutations.get(active_functions[index][0], ()),
                    )
                    for index in sorted(recursive_functions)
                )
                if current_effects == previous_effects:
                    break
            self._infer_recursive_functions(
                active_functions,
                inference_order,
                recursive_functions,
            )
            for index in inference_order:
                if index in recursive_functions:
                    continue
                declaration = active_functions[index][1]
                signature = self._infer_function_signature(declaration)
                self.scope.assign_exact(declaration.name, signature)
            for statement in block.statements:
                self._statement(statement)
            for declaration, method, location, struct_name in pending:
                previous_location = self.location
                self.location = location
                try:
                    self._function(declaration, method=method, struct_name=struct_name)
                finally:
                    self.location = previous_location
        finally:
            self.pending_functions.pop()
            self.scope = previous

    def _function(self, declaration, *, method=False, struct_name=None):
        previous = self.scope
        self.scope = TypeScope(self._snapshot_scope(previous))
        if method:
            self.scope.define("self", struct_type(struct_name))
        parameter_types = self._infer_parameter_types(
            declaration, method=method, struct_name=struct_name
        )
        for parameter, parameter_type in zip(declaration.parameters, parameter_types):
            self.scope.define(parameter, parameter_type)
        try:
            self._block(declaration.body, create_scope=False)
        finally:
            self.scope = previous

    @staticmethod
    def _nested_alias_source(summary):
        if summary is None:
            return None
        kind, value = summary
        if kind == "parameter":
            return ("nested_parameter", value)
        if kind == "binding":
            return ("nested_binding", value)
        if kind == "ambiguous":
            sources = []
            for source in value:
                nested = TypeChecker._nested_alias_source(source)
                if nested is not None and nested not in sources:
                    sources.append(nested)
            return ("ambiguous", tuple(sources))
        if kind in ("nested_parameter", "nested_binding", "nested_field", "unknown", "fresh"):
            return summary
        return ("unknown", None)

    def _collection_alias_source(self, expression):
        if isinstance(expression, ast.Variable):
            binding = self.scope._binding_scope(expression.name)
            if binding is None:
                return None
            alias_source = binding.binding_alias_sources.get(expression.name)
            if alias_source is not None:
                return alias_source
            binding_id = binding.binding_ids.get(expression.name)
            parameter_index = (self._active_return_parameter_ids or {}).get(binding_id)
            if parameter_index is not None:
                return ("parameter", parameter_index)
            if (
                self._active_return_parameter_ids is None
                and TypeScope._is_mutable_collection(binding.values[expression.name])
            ):
                return ("binding", binding_id)
            if (
                binding_id in (self._active_return_captured_binding_ids or set())
                and TypeScope._is_mutable_collection(binding.values[expression.name])
            ):
                return ("binding", binding_id)
            token = binding.collection_ids.get(expression.name)
            if token is not None:
                scope = self.scope
                while scope is not None:
                    for candidate, candidate_token in scope.collection_ids.items():
                        if candidate_token is token:
                            candidate_id = scope.binding_ids.get(candidate)
                            parameter_index = (self._active_return_parameter_ids or {}).get(candidate_id)
                            if parameter_index is not None:
                                return ("parameter", parameter_index)
                            if candidate_id in (self._active_return_captured_binding_ids or set()):
                                return ("binding", candidate_id)
                    scope = scope.parent
            if TypeScope._is_mutable_collection(binding.values[expression.name]):
                return ("fresh", None)
            if binding.values[expression.name] in (ANY, UNKNOWN):
                return ("unknown", None)
            return None
        if isinstance(expression, (ast.ArrayLiteral, ast.DictionaryLiteral)):
            return ("fresh", None)
        if isinstance(expression, ast.Index):
            root = expression.collection
            while isinstance(root, ast.Index):
                root = root.collection
            if isinstance(root, ast.Variable):
                binding = self.scope._binding_scope(root.name)
                if binding is not None:
                    alias_source = binding.binding_alias_sources.get(root.name)
                    if alias_source is not None:
                        return self._nested_alias_source(alias_source)
                    binding_id = binding.binding_ids.get(root.name)
                    parameter_index = (self._active_return_parameter_ids or {}).get(binding_id)
                    if parameter_index is not None:
                        return ("nested_parameter", parameter_index)
                    value_type = binding.values[root.name]
                    if TypeScope._is_mutable_collection(value_type):
                        if (
                            self._active_return_parameter_ids is None
                            or binding_id in (self._active_return_captured_binding_ids or set())
                        ):
                            return ("nested_binding", binding_id)
                        return ("fresh", None)
                    if value_type in (ANY, UNKNOWN):
                        return ("unknown", None)
                    return None
            if isinstance(root, ast.Get):
                return ("nested_field", root.name)
            return ("unknown", None)
        if isinstance(expression, ast.Get):
            return ("nested_field", expression.name)
        if isinstance(expression, ast.Call):
            binding = self.scope._binding_scope(expression.name)
            summary = (
                binding.function_return_aliases.get(expression.name)
                if binding is not None else None
            )
        elif isinstance(expression, ast.MethodCall):
            receiver_type = (
                self.scope.get(expression.object.name)
                if isinstance(expression.object, ast.Variable)
                else UNKNOWN
            )
            summary = (
                self._method_return_aliases.get((receiver_type.name, expression.name))
                if receiver_type.kind == "Struct" else None
            )
        else:
            summary = None
        if summary is None:
            return None
        kind, value = summary
        arguments = expression.arguments
        if kind in ("binding", "fresh", "unknown", "nested_binding", "nested_field"):
            return summary
        if kind == "nested_parameter" and value < len(arguments):
            return self._nested_alias_source(
                self._collection_alias_source(arguments[value])
            )
        if kind == "parameter" and value < len(arguments):
            return self._collection_alias_source(arguments[value])
        if kind == "ambiguous":
            resolved = []

            def resolve_source(source):
                source_kind, source_value = source
                if source_kind == "parameter" and source_value < len(arguments):
                    return self._collection_alias_source(arguments[source_value])
                if source_kind == "nested_parameter" and source_value < len(arguments):
                    return self._nested_alias_source(
                        self._collection_alias_source(arguments[source_value])
                    )
                if source_kind == "ambiguous":
                    nested = []
                    for candidate in source_value:
                        candidate_source = resolve_source(candidate)
                        if candidate_source is not None:
                            self._flatten_return_alias_sources(candidate_source, nested)
                    if not nested:
                        return None
                    return nested[0] if len(nested) == 1 else ("ambiguous", tuple(nested))
                return source

            for source in value:
                source = resolve_source(source)
                if source is not None:
                    self._flatten_return_alias_sources(source, resolved)
            return ("ambiguous", tuple(resolved)) if resolved else None
        return None

    def _bind_collection_value(self, name, expression, value_type):
        if isinstance(expression, ast.Variable):
            alias_source = self._collection_alias_source(expression)
            target_scope = self.scope._binding_scope(name)
            source_scope = self.scope._binding_scope(expression.name)
            if target_scope is not None:
                function_alias = (
                    source_scope.function_return_aliases.get(expression.name)
                    if source_scope is not None else None
                )
                if function_alias is None:
                    target_scope.function_return_aliases.pop(name, None)
                else:
                    target_scope.function_return_aliases[name] = function_alias
            self.scope.bind_alias(name, expression.name)
            if alias_source is not None:
                self.scope.set_alias_source(name, alias_source)
            return
        if isinstance(expression, (ast.Call, ast.MethodCall)):
            summary = self._collection_alias_source(expression)
            if summary is None and isinstance(expression, ast.MethodCall):
                if TypeScope._is_mutable_collection(value_type):
                    self.scope.invalidate_all_collections()
                    self._invalidate_all_struct_fields()
                    self.scope.assign_exact(name, ANY)
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, ("unknown", None))
                else:
                    self.scope.detach_alias(name)
                return
            target_scope = self.scope._binding_scope(name)
            if target_scope is not None:
                target_scope.function_return_aliases.pop(name, None)
            if summary is None and TypeScope._is_mutable_collection(value_type):
                summary = ("unknown", None)
            if summary is not None:
                kind, value = summary
                if (
                    self._active_return_parameter_ids is not None
                    and kind in ("nested_parameter", "nested_binding", "nested_field", "unknown", "ambiguous")
                ):
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "binding":
                    self.scope.bind_alias_to_id(name, value)
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "parameter" and value < len(expression.arguments):
                    self._bind_collection_value(
                        name, expression.arguments[value], value_type
                    )
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "fresh":
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "ambiguous":
                    sources = value
                    tracked = any(
                        source[0] in (
                            "binding", "parameter", "unknown",
                            "nested_binding", "nested_field",
                        )
                        for source in sources
                    )
                    if tracked:
                        for source_kind, source_value in sources:
                            if source_kind in ("binding", "nested_binding"):
                                self.scope.invalidate_collection_by_id(source_value)
                            elif source_kind == "parameter":
                                parameter_ids = self._active_return_parameter_ids or {}
                                parameter_binding_id = next(
                                    (
                                        binding_id
                                        for binding_id, index in parameter_ids.items()
                                        if index == source_value
                                    ),
                                    None,
                                )
                                if parameter_binding_id is not None:
                                    self.scope.invalidate_collection_by_id(parameter_binding_id)
                            elif source_kind == "nested_field":
                                self._invalidate_struct_field(source_value)
                            elif source_kind == "unknown":
                                self.scope.invalidate_all_collections()
                                self._invalidate_all_struct_fields()
                        self.scope.assign_exact(name, ANY)
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "nested_binding":
                    self.scope.invalidate_collection_by_id(value)
                    self.scope.assign_exact(name, ANY)
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "nested_field":
                    self._invalidate_struct_field(value)
                    self.scope.assign_exact(name, ANY)
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, summary)
                    return
                if kind == "unknown":
                    self.scope.invalidate_all_collections()
                    self._invalidate_all_struct_fields()
                    self.scope.assign_exact(name, ANY)
                    self.scope.detach_alias(name)
                    self.scope.set_alias_source(name, summary)
                    return
            self.scope.detach_alias(name)
            return
        target_scope = self.scope._binding_scope(name)
        if target_scope is not None:
            target_scope.function_return_aliases.pop(name, None)
        if (
            not TypeScope._is_mutable_collection(value_type)
            and value_type not in (ANY, UNKNOWN)
        ):
            self.scope.detach_alias(name)
            return
        if isinstance(expression, ast.Index):
            alias_source = self._collection_alias_source(expression)
            if self._active_return_parameter_ids is not None and alias_source is not None:
                self.scope.detach_alias(name)
                self.scope.set_alias_source(name, alias_source)
                return
            root = expression.collection
            while isinstance(root, ast.Index):
                root = root.collection
            if isinstance(root, ast.Variable):
                self.scope.invalidate_collection(root.name)
            elif isinstance(root, ast.Get):
                self._invalidate_struct_field(root.name)
            self.scope.assign_exact(name, ANY)
            self.scope.detach_alias(name)
            if alias_source is not None:
                self.scope.set_alias_source(name, alias_source)
            return
        if isinstance(expression, ast.Get):
            alias_source = self._collection_alias_source(expression)
            if self._active_return_parameter_ids is not None and alias_source is not None:
                self.scope.detach_alias(name)
                self.scope.set_alias_source(name, alias_source)
                return
            self._invalidate_struct_field(expression.name)
            self.scope.assign_exact(name, ANY)
            self.scope.detach_alias(name)
            if alias_source is not None:
                self.scope.set_alias_source(name, alias_source)
            return
        self.scope.detach_alias(name)

    def _statement(self, node):
        if isinstance(node, ast.Located):
            previous = self.location
            self.location = (node.line, node.column)
            self._last_location = self.location
            try:
                self._statement(node.statement)
            finally:
                self.location = previous
            return

        if isinstance(node, ast.Block):
            self._block(node)
        elif isinstance(node, ast.Import):
            self.scope.define(node.name, module_type(node.name))
        elif isinstance(node, ast.Let):
            value_type = self._expression(node.initializer)
            if node.name in self.scope.values:
                binding = self.scope._binding_scope(node.name)
                if binding is not None:
                    binding.function_return_aliases.pop(node.name, None)
                self.scope.assign_exact(node.name, value_type)
            else:
                self.scope.define(node.name, value_type)
            self._bind_collection_value(node.name, node.initializer, value_type)
        elif isinstance(node, ast.Assign):
            value_type = self._expression(node.value)
            self.scope.assign(node.name, value_type)
            self._bind_collection_value(node.name, node.value, value_type)
        elif isinstance(node, ast.Function):
            self.pending_functions[-1].append((node, False, self.location, None))
        elif isinstance(node, ast.Struct):
            for method in node.methods:
                self.pending_functions[-1].append((method, True, self.location, node.name))
        elif isinstance(node, ast.Return):
            if node.value is not None:
                self._expression(node.value)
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
            self._block(node.body)
        elif isinstance(node, ast.For):
            iterable_type = self._expression(node.iterable)
            item_type = self._iterable_item_type(iterable_type)
            previous = self.scope
            self.scope = TypeScope(previous)
            self.scope.define(node.name, item_type)
            try:
                self._block(node.body, create_scope=False)
            finally:
                self.scope = previous
        elif isinstance(node, ast.TryCatch):
            self._block(node.try_branch)
            previous = self.scope
            self.scope = TypeScope(previous)
            self.scope.define(node.catch_name, ANY)
            try:
                self._block(node.catch_branch, create_scope=False)
            finally:
                self.scope = previous
        elif isinstance(node, ast.Set):
            self._mark_parameter_mutation(node.object)
            object_type = self._expression(node.object)
            if object_type.kind == "Struct":
                if node.name not in self.struct_fields.get(object_type.name, set()):
                    self._member_error(object_type.name, node.name)
                value_type = self._expression(node.value)
                if self._contains_member_access(node.value):
                    value_type = UNKNOWN
                self._record_struct_field_write(
                    object_type.name,
                    node.name,
                    value_type,
                )
            elif object_type in (ANY, UNKNOWN) or object_type.kind == "Union":
                self._invalidate_struct_field(node.name)
                self._expression(node.value)
            else:
                self._expression(node.value)
        elif isinstance(node, ast.IndexAssign):
            self._mark_parameter_mutation(node.collection)
            collection_type = self._expression(node.collection)
            index_type = self._expression(node.index)
            value_type = self._expression(node.value)
            key = node.index.value if isinstance(node.index, ast.Literal) and isinstance(node.index.value, str) else None
            self._check_index(collection_type, index_type, key=key)
            if isinstance(node.collection, ast.Variable) and collection_type.kind == "Dict" and key is not None:
                self.scope.assign_dict_key(node.collection.name, key, value_type)
            elif isinstance(node.collection, ast.Variable):
                self.scope.widen_collection(node.collection.name, value_type)
            elif isinstance(node.collection, (ast.Index, ast.Get)):
                self._widen_nested_collection(node.collection)
        elif isinstance(node, (ast.Break, ast.Continue)):
            return
        else:
            self._fail(
                f"Unsupported statement in type analysis: {type(node).__name__}",
                "E5199",
                "Update the type checker when a new statement type is added.",
            )

    def _widen_nested_collection(self, node):
        if isinstance(node, ast.Variable):
            self.scope.invalidate_collection(node.name)
        elif isinstance(node, ast.Get):
            self._invalidate_struct_field(node.name)
        elif isinstance(node, ast.Index):
            self._widen_nested_collection(node.collection)

    def _apply_mutation_effect(self, node, value_type=None):
        if self._active_parameter_aliases is not None:
            self._mark_parameter_mutation(node)
            return
        if value_type is None and isinstance(node, ast.Variable):
            value_type = self.scope.get(node.name)
        if value_type is not None and value_type.kind == "Struct":
            self._invalidate_struct_fields_for_type(value_type.name)
            return
        if value_type in (ANY, UNKNOWN) or (
            value_type is not None and value_type.kind == "Union"
        ):
            self._invalidate_all_struct_fields()
        if isinstance(node, ast.Variable):
            self.scope.invalidate_collection(node.name)
        elif isinstance(node, (ast.Index, ast.Get)):
            self._widen_nested_collection(node)
        else:
            self.scope.invalidate_all_collections()
            self._invalidate_all_struct_fields()

    def _iterable_item_type(self, value_type):
        if value_type in (ANY, UNKNOWN):
            return UNKNOWN
        members = value_type.arguments if value_type.kind == "Union" else (value_type,)
        results = []
        for member in members:
            if member.kind == "Array":
                results.append(member.arguments[0])
            elif member == STRING:
                results.append(STRING)
            elif member.kind == "Dict":
                results.append(member.arguments[0])
            else:
                return ANY
        return union_of(*results)

    def _expression(self, node):
        if isinstance(node, ast.Literal):
            return literal_type(node.value)
        if isinstance(node, ast.Variable):
            return self.scope.get(node.name)
        if isinstance(node, ast.ArrayLiteral):
            return array_of(union_of(*(self._expression(item) for item in node.elements)))
        if isinstance(node, ast.DictionaryLiteral):
            return record_of({key: self._expression(value) for key, value in node.entries})
        if isinstance(node, ast.Unary):
            operand = self._expression(node.right)
            if node.operator == "-":
                self._record_parameter_constraint(node.right, union_of(INT, FLOAT))
            if node.operator == "!":
                return BOOL
            if not self._is_dynamic(operand) and not self._all_members(operand, self._is_numeric):
                self._fail(
                    f"Unary '-' does not support operand type {operand}",
                    "E5101",
                    "Use a numeric value (Int or Float) with unary '-'.",
                )
            return operand
        if isinstance(node, ast.Binary):
            left = self._expression(node.left)
            right = self._expression(node.right)
            self._constrain_binary_parameters(node, left, right)
            return self._binary_type(left, node.operator, right)
        if isinstance(node, ast.Index):
            collection_type = self._expression(node.collection)
            index_type = self._expression(node.index)
            expected_index = self._index_parameter_type(collection_type)
            if expected_index is not None:
                self._record_parameter_constraint(node.index, expected_index)
            key = node.index.value if isinstance(node.index, ast.Literal) and isinstance(node.index.value, str) else None
            return self._check_index(collection_type, index_type, key=key)
        if isinstance(node, ast.Call):
            if node.name in ("push", "pop") and node.arguments:
                self._mark_parameter_mutation(node.arguments[0])
            argument_types = [self._expression(argument) for argument in node.arguments]
            signature = BUILTINS.get(node.name)
            if signature is not None:
                self._constrain_call_parameters(node.arguments, signature)
                result = self._check_signature(node.name, signature, argument_types)
                if node.name == "push" and node.arguments:
                    target = node.arguments[0]
                    if isinstance(target, ast.Variable):
                        self.scope.widen_collection(target.name, argument_types[1])
                    else:
                        self._widen_nested_collection(target)
                if node.name == "pop" and argument_types and argument_types[0].kind == "Array":
                    return argument_types[0].arguments[0]
                if node.name == "choice" and argument_types and argument_types[0].kind == "Array":
                    return argument_types[0].arguments[0]
                return result
            callee_type = self.scope.get(node.name)
            if callee_type in (ANY, UNKNOWN):
                for argument, argument_type in zip(node.arguments, argument_types):
                    self._mark_parameter_mutation(argument)
                    self._apply_mutation_effect(argument, argument_type)
                self._invalidate_all_struct_fields()
            if callee_type.kind == "Struct":
                if node.arguments:
                    self._arity_error(node.name, 0, 0, len(node.arguments))
                return callee_type
            if callee_type.kind == "Function":
                signature = _FunctionSignature(callee_type.parameters, callee_type.return_type)
                callee_scope = self._binding_scope(node.name)
                mutated_indices = (
                    callee_scope.function_mutations.get(node.name, ())
                    if callee_scope is not None else ()
                )
                for index in mutated_indices:
                    if index < len(node.arguments):
                        self._apply_mutation_effect(
                            node.arguments[index],
                            argument_types[index],
                        )
                self._constrain_call_parameters(node.arguments, signature)
                return self._check_signature(node.name, signature, argument_types)
            return UNKNOWN
        if isinstance(node, ast.Get):
            object_type = self._expression(node.object)
            if object_type.kind == "Module":
                members = MODULE_SIGNATURES.get(object_type.name, {})
                if node.name not in members:
                    self._member_error(object_type.name, node.name)
                value_type = members[node.name]
                if isinstance(value_type, Signature):
                    self._fail(
                        f"Module function '{object_type.name}.{node.name}' must be called directly",
                        "E5105",
                        "Call the standard-library function with parentheses.",
                    )
                return value_type
            if object_type.kind == "Struct":
                if node.name not in self.struct_fields.get(object_type.name, set()):
                    self._member_error(object_type.name, node.name)
                return self.struct_field_types.get(object_type.name, {}).get(node.name, UNKNOWN)
            return UNKNOWN
        if isinstance(node, ast.MethodCall):
            object_type = self._expression(node.object)
            if (
                object_type.kind == "Module"
                and object_type.name == "list"
                and node.name in ("push", "pop", "sort", "reverse")
                and node.arguments
            ):
                self._mark_parameter_mutation(node.arguments[0])
            argument_types = [self._expression(argument) for argument in node.arguments]
            if object_type.kind == "Module":
                signature = MODULE_SIGNATURES.get(object_type.name, {}).get(node.name)
                if not isinstance(signature, Signature):
                    self._member_error(object_type.name, node.name)
                self._constrain_call_parameters(node.arguments, signature)
                result = self._check_signature(f"{object_type.name}.{node.name}", signature, argument_types)
                if object_type.name == "list" and node.name == "push" and node.arguments:
                    target = node.arguments[0]
                    if isinstance(target, ast.Variable):
                        self.scope.widen_collection(target.name, argument_types[1])
                    else:
                        self._widen_nested_collection(target)
                if node.name in ("pop", "choice") and argument_types and argument_types[0].kind == "Array":
                    return argument_types[0].arguments[0]
                if node.name in ("copy", "sort", "reverse", "unique") and argument_types and argument_types[0].kind == "Array":
                    return argument_types[0]
                return result
            if object_type in (ANY, UNKNOWN) or object_type.kind == "Union":
                self._apply_mutation_effect(node.object, object_type)
                for argument, argument_type in zip(node.arguments, argument_types):
                    self._apply_mutation_effect(argument, argument_type)
            if object_type.kind == "Struct":
                signature = self.struct_methods.get(object_type.name, {}).get(node.name)
                if signature is None:
                    self._member_error(object_type.name, node.name)
                method_signature = _FunctionSignature(signature.parameters, signature.return_type)
                for index in self._method_mutation_effects.get((object_type.name, node.name), ()):
                    if index == -1:
                        self._apply_mutation_effect(node.object, object_type)
                    elif index < len(node.arguments):
                        self._apply_mutation_effect(
                            node.arguments[index],
                            argument_types[index],
                        )
                self._constrain_call_parameters(node.arguments, method_signature)
                return self._check_signature(f"{object_type.name}.{node.name}", method_signature, argument_types)
            return UNKNOWN
        self._fail(
            f"Unsupported expression in type analysis: {type(node).__name__}",
            "E5199",
            "Update the type checker when a new expression type is added.",
        )

    @staticmethod
    def _is_dynamic(value_type):
        return value_type in (ANY, UNKNOWN)

    @staticmethod
    def _is_numeric(value_type):
        return value_type in (INT, FLOAT)

    @staticmethod
    def _members(value_type):
        return value_type.arguments if value_type.kind == "Union" else (value_type,)

    def _all_members(self, value_type, predicate):
        return all(predicate(member) for member in self._members(value_type))

    def _binary_type(self, left, operator, right):
        if operator in ("and", "or", "==", "!="):
            return BOOL
        if self._is_dynamic(left) or self._is_dynamic(right):
            return UNKNOWN
        left_members = self._members(left)
        right_members = self._members(right)
        if operator == "+":
            results = []
            for first in left_members:
                for second in right_members:
                    if first == STRING and second == STRING:
                        results.append(STRING)
                    elif self._is_numeric(first) and self._is_numeric(second):
                        results.append(FLOAT if FLOAT in (first, second) else INT)
                    else:
                        self._operator_error(operator, left, right)
            return union_of(*results)
        if operator in ("-", "*", "/", "%"):
            if not self._all_members(left, self._is_numeric) or not self._all_members(right, self._is_numeric):
                self._operator_error(operator, left, right)
            if operator == "/":
                return FLOAT
            results = [
                FLOAT if FLOAT in (first, second) else INT
                for first in left_members for second in right_members
            ]
            return union_of(*results)
        if operator in ("<", "<=", ">", ">="):
            if any(
                first != second or first not in (INT, FLOAT, STRING)
                for first in left_members for second in right_members
            ):
                self._operator_error(operator, left, right)
            return BOOL
        self._fail(
            f"Unsupported binary operator '{operator}' in type analysis",
            "E5199",
            "Update the type checker when a new binary operator is added.",
        )


    def _arity_error(self, name, minimum, maximum, actual):
        expected = str(minimum) if minimum == maximum else f"{minimum} to {maximum}"
        self._fail(f"{name}() expects {expected} argument(s), got {actual}", "E5103", f"Pass {expected} argument(s) to {name}().")

    def _member_error(self, owner, member):
        self._fail(f"Unknown member '{member}' on {owner}", "E5105", "Check the standard-library API or declared struct members.")

    def _check_signature(self, name, signature, arguments):
        if not signature.minimum <= len(arguments) <= signature.maximum:
            self._arity_error(name, signature.minimum, signature.maximum, len(arguments))
        for index, actual in enumerate(arguments):
            expected = signature.parameters[index] if index < len(signature.parameters) else signature.variadic
            if expected is not None and not self._assignable(actual, expected):
                self._fail(f"Argument {index + 1} to {name}() expects {expected}, got {actual}", "E5104", f"Pass a value compatible with {expected} as argument {index + 1}.")
        return signature.returns

    def _assignable(self, actual, expected):
        if actual in (ANY, UNKNOWN) or expected in (ANY, UNKNOWN):
            return True
        if expected.kind == "Union":
            actual_members = actual.arguments if actual.kind == "Union" else (actual,)
            return all(
                any(self._assignable(member, expected_member) for expected_member in expected.arguments)
                for member in actual_members
            )
        if actual.kind == "Union":
            return all(self._assignable(member, expected) for member in actual.arguments)
        if actual.kind == "Array" and expected.kind == "Array":
            return self._assignable(actual.arguments[0], expected.arguments[0])
        if actual.kind == "Dict" and expected.kind == "Dict":
            return actual.arguments[0] == expected.arguments[0] and self._assignable(actual.arguments[1], expected.arguments[1])
        return actual == expected


    def _record_struct_field_write(self, struct_name, field_name, value_type):
        fields = self.struct_field_types.get(struct_name)
        if fields is None or field_name not in fields:
            return
        fields[field_name] = union_of(fields[field_name], value_type)

    def _invalidate_struct_field(self, field_name):
        for fields in self.struct_field_types.values():
            if field_name in fields:
                fields[field_name] = UNKNOWN

    def _invalidate_struct_fields_for_type(self, struct_name):
        for field_name in self.struct_field_types.get(struct_name, {}):
            self.struct_field_types[struct_name][field_name] = UNKNOWN

    def _invalidate_all_struct_fields(self):
        for fields in self.struct_field_types.values():
            for field_name in fields:
                fields[field_name] = UNKNOWN

    @staticmethod
    def _contains_member_access(node):
        stack = [node]
        while stack:
            current = stack.pop()
            if isinstance(current, (ast.Get, ast.MethodCall)):
                return True
            if isinstance(current, ast.Located):
                stack.append(current.statement)
            elif isinstance(current, (list, tuple)):
                stack.extend(current)
            elif (
                hasattr(current, "__dict__")
                and type(current).__module__ == ast.__name__
            ):
                stack.extend(vars(current).values())
        return False

    def _field_write_value_type(self, node):
        if self._contains_member_access(node):
            return UNKNOWN
        return self._scan_expression_type(node)

    def _scan_expression_type(self, node):
        try:
            return self._expression(node)
        except TypeAnalysisError:
            return UNKNOWN

    def _scan_dynamic_calls(self, node):
        stack = [node]
        while stack:
            current = stack.pop()
            if isinstance(current, ast.Call):
                if current.name not in BUILTINS:
                    callee_type = self.scope.get(current.name)
                    if callee_type in (ANY, UNKNOWN):
                        self._invalidate_all_struct_fields()
                stack.extend(current.arguments)
            elif isinstance(current, ast.MethodCall):
                receiver = current.object
                if isinstance(receiver, ast.Variable):
                    receiver_type = self.scope.get(receiver.name)
                elif isinstance(receiver, ast.Call):
                    if receiver.name in BUILTINS:
                        receiver_type = UNKNOWN
                    else:
                        callee_type = self.scope.get(receiver.name)
                        if callee_type.kind == "Function":
                            receiver_type = callee_type.return_type
                        else:
                            receiver_type = callee_type
                else:
                    receiver_type = UNKNOWN
                if receiver_type in (ANY, UNKNOWN) or receiver_type.kind == "Union":
                    self._invalidate_all_struct_fields()
                stack.append(current.object)
                stack.extend(current.arguments)
            elif isinstance(current, ast.Located):
                stack.append(current.statement)
            elif isinstance(current, (list, tuple)):
                stack.extend(current)
            elif (
                hasattr(current, "__dict__")
                and type(current).__module__ == ast.__name__
            ):
                stack.extend(vars(current).values())

    def _collect_struct_field_writes(self, block):
        previous = self.scope
        self.scope = TypeScope(self._snapshot_scope(previous))
        try:
            self._scan_struct_field_writes(block)
        finally:
            self.scope = previous

    def _scan_struct_field_writes(self, block, *, create_scope=False):
        previous = self.scope
        if create_scope:
            self.scope = TypeScope(previous)
        try:
            for wrapped in block.statements:
                node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
                previous_location = self.location
                if isinstance(wrapped, ast.Located):
                    self.location = (wrapped.line, wrapped.column)
                    self._last_location = self.location
                try:
                    if isinstance(node, ast.Let):
                        value_type = self._expression(node.initializer)
                        self.scope.define(node.name, value_type)
                        self._bind_collection_value(node.name, node.initializer, value_type)
                    elif isinstance(node, ast.Assign):
                        value_type = self._expression(node.value)
                        self.scope.assign(node.name, value_type)
                        self._bind_collection_value(node.name, node.value, value_type)
                    elif isinstance(node, ast.Set):
                        object_type = self._scan_expression_type(node.object)
                        if object_type.kind == "Struct":
                            if node.name not in self.struct_fields.get(object_type.name, set()):
                                self._member_error(object_type.name, node.name)
                            self._record_struct_field_write(
                                object_type.name,
                                node.name,
                                self._field_write_value_type(node.value),
                            )
                        elif object_type in (ANY, UNKNOWN) or object_type.kind == "Union":
                            self._invalidate_struct_field(node.name)
                            self._scan_dynamic_calls(node.value)
                        else:
                            self._scan_dynamic_calls(node.value)
                    elif isinstance(node, ast.Block):
                        self._scan_struct_field_writes(node, create_scope=True)
                    elif isinstance(node, ast.If):
                        self._scan_dynamic_calls(node.condition)
                        self._scan_struct_field_writes(node.then_branch, create_scope=True)
                        if node.else_branch is not None:
                            self._scan_struct_field_writes(node.else_branch, create_scope=True)
                    elif isinstance(node, ast.While):
                        self._scan_dynamic_calls(node.condition)
                        self._scan_struct_field_writes(node.body, create_scope=True)
                    elif isinstance(node, ast.For):
                        iterable_type = self._scan_expression_type(node.iterable)
                        outer_scope = self.scope
                        self.scope = TypeScope(outer_scope)
                        self.scope.define(node.name, self._iterable_item_type(iterable_type))
                        try:
                            self._scan_struct_field_writes(node.body)
                        finally:
                            self.scope = outer_scope
                    elif isinstance(node, ast.TryCatch):
                        self._scan_struct_field_writes(node.try_branch, create_scope=True)
                        outer_scope = self.scope
                        self.scope = TypeScope(outer_scope)
                        self.scope.define(node.catch_name, ANY)
                        try:
                            self._scan_struct_field_writes(node.catch_branch)
                        finally:
                            self.scope = outer_scope
                    elif isinstance(node, ast.Function):
                        outer_scope = self.scope
                        self.scope = TypeScope(self._snapshot_scope(outer_scope))
                        for parameter in node.parameters:
                            self.scope.define(parameter, UNKNOWN)
                        try:
                            self._scan_struct_field_writes(node.body)
                        finally:
                            self.scope = outer_scope
                    elif isinstance(node, ast.Struct):
                        for method in node.methods:
                            outer_scope = self.scope
                            self.scope = TypeScope(self._snapshot_scope(outer_scope))
                            self.scope.define("self", struct_type(node.name))
                            for parameter in method.parameters:
                                self.scope.define(parameter, UNKNOWN)
                            try:
                                self._scan_struct_field_writes(method.body)
                            finally:
                                self.scope = outer_scope
                    elif isinstance(node, ast.ExpressionStatement):
                        self._scan_dynamic_calls(node.expression)
                    elif isinstance(node, (ast.Return, ast.Throw)) and node.value is not None:
                        self._scan_dynamic_calls(node.value)
                    elif isinstance(node, ast.IndexAssign):
                        self._scan_dynamic_calls(node.collection)
                        self._scan_dynamic_calls(node.index)
                        self._scan_dynamic_calls(node.value)
                finally:
                    self.location = previous_location
        finally:
            self.scope = previous

    @staticmethod
    def _snapshot_scope(scope):
        chain = []
        while scope is not None:
            chain.append(scope)
            scope = scope.parent
        snapshot = None
        token_map = {}
        for original in reversed(chain):
            copied = TypeScope(snapshot)
            copied.values = dict(original.values)
            copied.function_mutations = dict(original.function_mutations)
            copied.binding_ids = dict(original.binding_ids)
            copied.binding_alias_sources = dict(original.binding_alias_sources)
            copied.function_return_aliases = dict(original.function_return_aliases)
            copied.collection_ids = {
                name: token_map.setdefault(token, object())
                for name, token in original.collection_ids.items()
            }
            snapshot = copied
        return snapshot

    def _infer_recursive_functions(self, functions, order, recursive):
        if not recursive:
            return
        previous_names = self._recursive_function_names
        self._recursive_function_names = {
            functions[index][0] for index in recursive
        }
        try:
            for _ in range(len(recursive) + 1):
                changed = False
                for index in order:
                    if index not in recursive:
                        continue
                    name, declaration = functions[index]
                    inferred = self._infer_return_type(declaration)
                    current = self.scope.get(name)
                    if inferred == UNKNOWN:
                        continue
                    result = (
                        inferred
                        if current.return_type == UNKNOWN
                        else union_of(current.return_type, inferred)
                    )
                    if result != current.return_type:
                        self.scope.assign_exact(
                            name,
                            function_type(current.parameters, result),
                        )
                        changed = True
                if not changed:
                    break

            alias_iterations = len(recursive) + 1
            for _ in range(alias_iterations):
                aliases_changed = False
                for index in order:
                    if index not in recursive:
                        continue
                    name, declaration = functions[index]
                    self._infer_return_type(declaration)
                    binding = self.scope._binding_scope(name)
                    alias_summary = self._last_return_alias_summary
                    if binding is None or alias_summary is None:
                        continue
                    previous_alias_summary = binding.function_return_aliases.get(name)
                    alias_sources = []
                    for summary in (previous_alias_summary, alias_summary):
                        if summary is not None:
                            self._flatten_return_alias_sources(summary, alias_sources)
                    merged_alias_summary = (
                        alias_sources[0]
                        if len(alias_sources) == 1
                        else ("ambiguous", tuple(alias_sources))
                    )
                    if merged_alias_summary != previous_alias_summary:
                        binding.function_return_aliases[name] = merged_alias_summary
                        aliases_changed = True
                if not aliases_changed:
                    break
        finally:
            self._recursive_function_names = previous_names

    def _infer_recursive_methods(self, methods, order, recursive, struct_name):
        if not recursive:
            return
        previous_names = self._recursive_method_names
        previous_struct = self._recursive_method_struct
        self._recursive_method_names = {methods[index][0] for index in recursive}
        self._recursive_method_struct = struct_name
        try:
            for _ in range(len(recursive) + 1):
                changed = False
                for index in order:
                    if index not in recursive:
                        continue
                    name, declaration = methods[index]
                    key = (struct_name, name)
                    previous_alias_summary = self._method_return_aliases.get(key)
                    inferred = self._infer_return_type(
                        declaration,
                        method=True,
                        struct_name=struct_name,
                    )
                    if previous_alias_summary is None:
                        self._method_return_aliases.pop(key, None)
                    else:
                        self._method_return_aliases[key] = previous_alias_summary
                    current = self.struct_methods[struct_name][name]
                    if inferred == UNKNOWN:
                        continue
                    result = (
                        inferred
                        if current.return_type == UNKNOWN
                        else union_of(current.return_type, inferred)
                    )
                    if result != current.return_type:
                        self.struct_methods[struct_name][name] = function_type(
                            current.parameters,
                            result,
                        )
                        changed = True
                if not changed:
                    break

            max_alias_iterations = (
                len(recursive)
                * max(len(methods[index][1].parameters) for index in recursive)
                + 1
            )
            for _ in range(max_alias_iterations):
                aliases_changed = False
                for index in order:
                    if index not in recursive:
                        continue
                    name, declaration = methods[index]
                    key = (struct_name, name)
                    previous_alias_summary = self._method_return_aliases.get(key)
                    self._infer_return_type(
                        declaration,
                        method=True,
                        struct_name=struct_name,
                    )
                    alias_summary = self._last_return_alias_summary
                    if alias_summary is None:
                        if previous_alias_summary is not None:
                            self._method_return_aliases[key] = previous_alias_summary
                        continue
                    alias_sources = []
                    for summary in (previous_alias_summary, alias_summary):
                        if summary is not None:
                            self._flatten_return_alias_sources(summary, alias_sources)
                    merged_alias_summary = (
                        alias_sources[0]
                        if len(alias_sources) == 1
                        else ("ambiguous", tuple(alias_sources))
                    )
                    if merged_alias_summary != previous_alias_summary:
                        self._method_return_aliases[key] = merged_alias_summary
                        aliases_changed = True
                if not aliases_changed:
                    break

        finally:
            self._recursive_method_names = previous_names
            self._recursive_method_struct = previous_struct

    def _is_unresolved_recursive_return(self, value):
        if isinstance(value, ast.Call) and value.name in self._recursive_function_names:
            signature = self.scope.get(value.name)
            return signature.kind == "Function" and signature.return_type == UNKNOWN
        if (
            isinstance(value, ast.MethodCall)
            and isinstance(value.object, ast.Variable)
            and value.object.name == "self"
            and value.name in self._recursive_method_names
            and self._recursive_method_struct is not None
        ):
            signature = self.struct_methods[self._recursive_method_struct].get(value.name)
            return signature is not None and signature.return_type == UNKNOWN
        return False


    @staticmethod
    def _constraint_members(value_type):
        return value_type.arguments if value_type.kind == "Union" else (value_type,)

    def _is_constraint_subtype(self, actual, expected):
        if actual == expected or expected == ANY:
            return True
        if actual in (ANY, UNKNOWN) or expected == UNKNOWN:
            return False
        if expected.kind == "Union":
            return all(
                any(
                    self._is_constraint_subtype(member, option)
                    for option in expected.arguments
                )
                for member in self._constraint_members(actual)
            )
        if actual.kind == "Union":
            return all(
                self._is_constraint_subtype(member, expected)
                for member in actual.arguments
            )
        if actual.kind == "Array" and expected.kind == "Array":
            return self._is_constraint_subtype(actual.arguments[0], expected.arguments[0])
        if actual.kind == "Dict" and expected.kind == "Dict":
            return (
                actual.arguments[0] == expected.arguments[0]
                and self._is_constraint_subtype(actual.arguments[1], expected.arguments[1])
            )
        return False

    def _intersect_parameter_constraints(self, current, expected):
        if current == UNKNOWN:
            return expected
        candidates = []
        for existing in self._constraint_members(current):
            for required in self._constraint_members(expected):
                if self._is_constraint_subtype(existing, required):
                    candidates.append(existing)
                elif self._is_constraint_subtype(required, existing):
                    candidates.append(required)
        return union_of(*candidates) if candidates else UNKNOWN

    def _is_active_parameter_binding(self, name):
        if self._active_parameter_scope is None:
            return False
        scope = self.scope
        while scope is not None:
            if name in scope.values:
                return scope is self._active_parameter_scope
            scope = scope.parent
        return False

    def _parameter_aliases(self, node):
        if isinstance(node, ast.Variable):
            scope = self.scope
            while scope is not None:
                if node.name in scope.values:
                    if (
                        scope is self._active_parameter_scope
                        and node.name == "self"
                        and scope.values[node.name].kind == "Struct"
                    ):
                        return {"__self__"}
                    if (
                        scope is self._active_parameter_scope
                        and node.name in self._active_parameter_constraints
                    ):
                        return {node.name}
                    if self._active_parameter_aliases is not None:
                        return self._active_parameter_aliases.get((scope, node.name), set())
                    return set()
                scope = scope.parent
        if isinstance(node, ast.Index):
            return self._parameter_aliases(node.collection)
        if isinstance(node, ast.Get):
            return self._parameter_aliases(node.object)
        return set()

    def _snapshot_parameter_aliases(self):
        visible_scopes = set()
        scope = self.scope
        while scope is not None:
            visible_scopes.add(scope)
            scope = scope.parent
        return {
            key: set(aliases)
            for key, aliases in self._active_parameter_aliases.items()
            if key[0] in visible_scopes
        }

    @staticmethod
    def _merge_parameter_alias_states(*states):
        merged = {}
        for state in states:
            for key, aliases in state.items():
                merged.setdefault(key, set()).update(aliases)
        return merged

    def _mark_parameter_mutation(self, node):
        if self._active_parameter_aliases is None:
            return
        aliases = self._parameter_aliases(node)
        self._parameter_constraint_conflicts.update(aliases)
        if self._active_parameter_mutation_effects is not None:
            self._active_parameter_mutation_effects.update(aliases)

    def _binding_scope(self, name):
        scope = self.scope
        while scope is not None:
            if name in scope.values:
                return scope
            scope = scope.parent
        return None

    def _record_parameter_constraint(self, node, expected):
        if (
            self._active_parameter_constraints is None
            or not isinstance(node, ast.Variable)
            or node.name not in self._active_parameter_constraints
            or not self._is_active_parameter_binding(node.name)
            or expected in (ANY, UNKNOWN)
        ):
            return
        name = node.name
        if name in self._parameter_constraint_conflicts:
            return
        narrowed = self._intersect_parameter_constraints(
            self._active_parameter_constraints[name], expected
        )
        if narrowed == UNKNOWN:
            self._parameter_constraint_conflicts.add(name)
        else:
            self._active_parameter_constraints[name] = narrowed

    def _constrain_binary_parameters(self, node, left, right):
        numeric = union_of(INT, FLOAT)
        if node.operator in ("-", "*", "/", "%"):
            self._record_parameter_constraint(node.left, numeric)
            self._record_parameter_constraint(node.right, numeric)
        elif node.operator == "+":
            if left == UNKNOWN and self._all_members(right, self._is_numeric):
                self._record_parameter_constraint(node.left, numeric)
            elif right == UNKNOWN and self._all_members(left, self._is_numeric):
                self._record_parameter_constraint(node.right, numeric)
            elif left == UNKNOWN and right == STRING:
                self._record_parameter_constraint(node.left, STRING)
            elif right == UNKNOWN and left == STRING:
                self._record_parameter_constraint(node.right, STRING)
        elif node.operator in ("<", "<=", ">", ">="):
            if left == UNKNOWN and right in (INT, FLOAT, STRING):
                self._record_parameter_constraint(node.left, right)
            elif right == UNKNOWN and left in (INT, FLOAT, STRING):
                self._record_parameter_constraint(node.right, left)

    def _constrain_call_parameters(self, nodes, signature):
        for index, node in enumerate(nodes):
            expected = (
                signature.parameters[index]
                if index < len(signature.parameters)
                else signature.variadic
            )
            if expected is not None:
                self._record_parameter_constraint(node, expected)

    def _index_parameter_type(self, collection_type):
        if self._is_dynamic(collection_type):
            return None
        expected = set()
        for member in self._members(collection_type):
            if member.kind == "Dict":
                expected.add(STRING)
            elif member.kind == "Array" or member == STRING:
                expected.add(INT)
            else:
                return None
        return next(iter(expected)) if len(expected) == 1 else None

    def _collect_parameter_constraint_expressions(self, block, *, create_scope=False):
        previous_scope = self.scope
        if create_scope:
            self.scope = TypeScope(previous_scope)
        try:
            for wrapped in block.statements:
                node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
                previous_location = self.location
                if isinstance(wrapped, ast.Located):
                    self.location = (wrapped.line, wrapped.column)
                    self._last_location = self.location
                try:
                    if isinstance(node, ast.Let):
                        aliases = self._parameter_aliases(node.initializer)
                        value_type = self._expression(node.initializer)
                        if (
                            node.name in self._active_parameter_constraints
                            and self.scope is self._active_parameter_scope
                        ):
                            self._parameter_constraint_conflicts.add(node.name)
                        self.scope.define(node.name, value_type)
                        if aliases:
                            self._active_parameter_aliases[(self.scope, node.name)] = aliases
                    elif isinstance(node, ast.Assign):
                        aliases = self._parameter_aliases(node.value)
                        if self._is_active_parameter_binding(node.name):
                            self._parameter_constraint_conflicts.add(node.name)
                        target_scope = self._binding_scope(node.name)
                        self._expression(node.value)
                        self.scope.assign(node.name, ANY)
                        if target_scope is not None:
                            key = (target_scope, node.name)
                            if aliases:
                                self._active_parameter_aliases[key] = aliases
                            else:
                                self._active_parameter_aliases.pop(key, None)
                    elif isinstance(node, ast.Set):
                        self._mark_parameter_mutation(node.object)
                        self._expression(node.object)
                        self._expression(node.value)
                    elif isinstance(node, ast.IndexAssign):
                        self._mark_parameter_mutation(node.collection)
                        collection_type = self._expression(node.collection)
                        self._expression(node.index)
                        expected_index = self._index_parameter_type(collection_type)
                        if expected_index is not None:
                            self._record_parameter_constraint(node.index, expected_index)
                        self._expression(node.value)
                    elif isinstance(node, ast.ExpressionStatement):
                        self._expression(node.expression)
                    elif isinstance(node, (ast.Return, ast.Throw)) and node.value is not None:
                        self._expression(node.value)
                    elif isinstance(node, ast.If):
                        self._expression(node.condition)
                        baseline_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = {
                            key: set(aliases)
                            for key, aliases in baseline_aliases.items()
                        }
                        self._collect_parameter_constraint_expressions(node.then_branch, create_scope=True)
                        then_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = {
                            key: set(aliases)
                            for key, aliases in baseline_aliases.items()
                        }
                        if node.else_branch is not None:
                            self._collect_parameter_constraint_expressions(node.else_branch, create_scope=True)
                            else_aliases = self._snapshot_parameter_aliases()
                        else:
                            else_aliases = baseline_aliases
                        self._active_parameter_aliases = self._merge_parameter_alias_states(
                            then_aliases, else_aliases
                        )
                    elif isinstance(node, ast.While):
                        self._expression(node.condition)
                        baseline_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = {
                            key: set(aliases)
                            for key, aliases in baseline_aliases.items()
                        }
                        self._collect_parameter_constraint_expressions(node.body, create_scope=True)
                        body_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = self._merge_parameter_alias_states(
                            baseline_aliases, body_aliases
                        )
                    elif isinstance(node, ast.For):
                        iterable_type = self._expression(node.iterable)
                        baseline_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = {
                            key: set(aliases)
                            for key, aliases in baseline_aliases.items()
                        }
                        outer_scope = self.scope
                        self.scope = TypeScope(outer_scope)
                        self.scope.define(node.name, self._iterable_item_type(iterable_type))
                        try:
                            self._collect_parameter_constraint_expressions(node.body)
                        finally:
                            self.scope = outer_scope
                        body_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = self._merge_parameter_alias_states(
                            baseline_aliases, body_aliases
                        )
                    elif isinstance(node, ast.TryCatch):
                        baseline_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = {
                            key: set(aliases)
                            for key, aliases in baseline_aliases.items()
                        }
                        self._collect_parameter_constraint_expressions(node.try_branch, create_scope=True)
                        try_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = {
                            key: set(aliases)
                            for key, aliases in baseline_aliases.items()
                        }
                        outer_scope = self.scope
                        self.scope = TypeScope(outer_scope)
                        self.scope.define(node.catch_name, ANY)
                        try:
                            self._collect_parameter_constraint_expressions(node.catch_branch)
                        finally:
                            self.scope = outer_scope
                        catch_aliases = self._snapshot_parameter_aliases()
                        self._active_parameter_aliases = self._merge_parameter_alias_states(
                            baseline_aliases, try_aliases, catch_aliases
                        )
                    elif isinstance(node, ast.Block):
                        self._collect_parameter_constraint_expressions(node, create_scope=True)
                except TypeAnalysisError:
                    continue
                finally:
                    self.location = previous_location
        finally:
            self.scope = previous_scope

    def _infer_parameter_types(self, declaration, *, method=False, struct_name=None):
        previous_scope = self.scope
        previous_constraints = self._active_parameter_constraints
        previous_parameter_scope = self._active_parameter_scope
        previous_conflicts = self._parameter_constraint_conflicts
        previous_aliases = self._active_parameter_aliases
        previous_mutation_effects = self._active_parameter_mutation_effects
        previous_fields = {
            name: dict(fields) for name, fields in self.struct_field_types.items()
        }
        constraints = {name: UNKNOWN for name in declaration.parameters}
        self.scope = TypeScope(self._snapshot_scope(previous_scope))
        self._active_parameter_constraints = constraints
        self._parameter_constraint_conflicts = set()
        self._active_parameter_aliases = {}
        self._active_parameter_mutation_effects = set()
        if method:
            self.scope.define("self", struct_type(struct_name))
        for name in declaration.parameters:
            self.scope.define(name, UNKNOWN)
        self._active_parameter_scope = self.scope
        try:
            self._collect_parameter_constraint_expressions(declaration.body)
            mutated_indices = tuple(
                index
                for index, name in enumerate(declaration.parameters)
                if name in self._active_parameter_mutation_effects
            )
            if method:
                if "__self__" in self._active_parameter_mutation_effects:
                    mutated_indices = (-1, *mutated_indices)
                self._method_mutation_effects[(struct_name, declaration.name)] = mutated_indices
            else:
                previous_scope.function_mutations[declaration.name] = mutated_indices
            return tuple(
                UNKNOWN if name in self._parameter_constraint_conflicts else constraints[name]
                for name in declaration.parameters
            )
        finally:
            self.scope = previous_scope
            self._active_parameter_constraints = previous_constraints
            self._active_parameter_scope = previous_parameter_scope
            self._parameter_constraint_conflicts = previous_conflicts
            self._active_parameter_aliases = previous_aliases
            self._active_parameter_mutation_effects = previous_mutation_effects
            self.struct_field_types = previous_fields

    def _infer_function_signature(self, declaration, *, method=False, struct_name=None):
        parameters = self._infer_parameter_types(
            declaration, method=method, struct_name=struct_name
        )
        returns = self._infer_return_type(
            declaration, method=method, struct_name=struct_name
        )
        if method:
            key = (struct_name, declaration.name)
            if (
                self._last_return_alias_summary is None
                or (
                    returns == UNKNOWN
                    and self._last_return_alias_summary[0] not in ("parameter", "nested_parameter")
                )
            ):
                self._method_return_aliases.pop(key, None)
            else:
                self._method_return_aliases[key] = self._last_return_alias_summary
        else:
            binding = self.scope._binding_scope(declaration.name)
            if binding is not None:
                if self._last_return_alias_summary is None:
                    binding.function_return_aliases.pop(declaration.name, None)
                else:
                    binding.function_return_aliases[declaration.name] = self._last_return_alias_summary
        return function_type(parameters, returns)

    def _infer_return_type(self, declaration, *, method=False, struct_name=None):
        previous = self.scope
        snapshot = self._snapshot_scope(previous)
        captured_ids = set()
        captured_scope = snapshot
        while captured_scope is not None:
            captured_ids.update(captured_scope.binding_ids.values())
            captured_scope = captured_scope.parent
        self.scope = TypeScope(snapshot)
        if method:
            self.scope.define("self", struct_type(struct_name))
        parameter_types = self._infer_parameter_types(
            declaration, method=method, struct_name=struct_name
        )
        for parameter, parameter_type in zip(declaration.parameters, parameter_types):
            self.scope.define(parameter, parameter_type)
        previous_captured = self._active_return_captured_binding_ids
        previous_parameters = self._active_return_parameter_ids
        previous_aliases = self._active_return_aliases
        self._active_return_captured_binding_ids = captured_ids
        self._active_return_parameter_ids = {
            self.scope.binding_ids[parameter]: index
            for index, parameter in enumerate(declaration.parameters)
        }
        self._active_return_aliases = []
        try:
            results = self._collect_returns(declaration.body)
            if not self._block_always_terminates(declaration.body):
                results.append(NULL)
                self._active_return_aliases.append(None)
            aliases = self._active_return_aliases
            known_aliases = []
            for item in aliases:
                if item is not None and item not in known_aliases:
                    known_aliases.append(item)
            self._last_return_alias_summary = (
                aliases[0]
                if aliases and aliases[0] is not None and all(item == aliases[0] for item in aliases)
                else ("ambiguous", tuple(known_aliases)) if known_aliases
                else None
            )
            return union_of(*results)
        finally:
            self._active_return_captured_binding_ids = previous_captured
            self._active_return_parameter_ids = previous_parameters
            self._active_return_aliases = previous_aliases
            self.scope = previous

    def _snapshot_return_alias_state(self):
        state = {}
        scope = self.scope
        while scope is not None:
            state[scope] = {
                "aliases": dict(scope.binding_alias_sources),
                "function_aliases": dict(scope.function_return_aliases),
                "collections": dict(scope.collection_ids),
            }
            scope = scope.parent
        return state

    def _restore_return_alias_state(self, state):
        for scope, values in state.items():
            scope.binding_alias_sources = dict(values["aliases"])
            scope.function_return_aliases = dict(values["function_aliases"])
            scope.collection_ids = dict(values["collections"])

    @staticmethod
    def _flatten_return_alias_sources(source, output):
        if source[0] == "ambiguous":
            for nested in source[1]:
                TypeChecker._flatten_return_alias_sources(nested, output)
        elif source not in output:
            output.append(source)

    def _merge_return_alias_states(self, *states):
        scopes = set().union(*(set(state) for state in states))
        for scope in scopes:
            alias_names = set().union(*(
                set(state.get(scope, {}).get("aliases", {}))
                for state in states
            ))
            merged_aliases = {}
            for name in alias_names:
                sources = []
                missing = False
                for state in states:
                    values = state.get(scope)
                    aliases = values["aliases"] if values is not None else {}
                    if name not in aliases:
                        missing = True
                    else:
                        self._flatten_return_alias_sources(aliases[name], sources)
                if missing:
                    self._flatten_return_alias_sources(("unknown", None), sources)
                if len(sources) == 1:
                    merged_aliases[name] = sources[0]
                elif sources:
                    merged_aliases[name] = ("ambiguous", tuple(sources))
            scope.binding_alias_sources = merged_aliases

            common_function_names = set.intersection(*(
                set(state.get(scope, {}).get("function_aliases", {}))
                for state in states
            )) if states else set()
            merged_function_aliases = {}
            for name in common_function_names:
                summaries = [
                    state[scope]["function_aliases"][name]
                    for state in states
                ]
                if all(summary == summaries[0] for summary in summaries[1:]):
                    merged_function_aliases[name] = summaries[0]
            scope.function_return_aliases = merged_function_aliases

            common_collection_names = set.intersection(*(
                set(state.get(scope, {}).get("collections", {}))
                for state in states
            )) if states else set()
            merged_collections = {}
            for name in common_collection_names:
                tokens = [state[scope]["collections"][name] for state in states]
                if all(token is tokens[0] for token in tokens[1:]):
                    merged_collections[name] = tokens[0]
            scope.collection_ids = merged_collections

    def _collect_returns(self, block, *, create_scope=False):
        previous = self.scope
        if create_scope:
            self.scope = TypeScope(previous)
        results = []
        try:
            for wrapped in block.statements:
                node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
                previous_location = self.location
                if isinstance(wrapped, ast.Located):
                    self.location = (wrapped.line, wrapped.column)
                    self._last_location = self.location
                try:
                    if isinstance(node, ast.Return):
                        if node.value is None:
                            results.append(NULL)
                            self._active_return_aliases.append(None)
                        elif not self._is_unresolved_recursive_return(node.value):
                            value_type = self._expression(node.value)
                            alias_source = self._collection_alias_source(node.value)
                            if (
                                not TypeScope._is_mutable_collection(value_type)
                                and value_type not in (ANY, UNKNOWN)
                            ):
                                alias_source = None
                            if (
                                alias_source is None
                                and (
                                    TypeScope._is_mutable_collection(value_type)
                                    or value_type in (ANY, UNKNOWN)
                                )
                                and isinstance(node.value, (ast.Index, ast.Get, ast.MethodCall, ast.Call))
                            ):
                                alias_source = ("unknown", None)
                            results.append(value_type)
                            self._active_return_aliases.append(alias_source)
                        else:
                            unresolved_method_cycle = (
                                isinstance(node.value, ast.MethodCall)
                                and isinstance(node.value.object, ast.Variable)
                                and node.value.object.name == "self"
                                and node.value.name in self._recursive_method_names
                                and self._recursive_method_struct is not None
                            )
                            alias_source = (
                                self._collection_alias_source(node.value)
                                if unresolved_method_cycle else ("unknown", None)
                            )
                            self._active_return_aliases.append(alias_source)
                    elif isinstance(node, ast.Block):
                        results.extend(self._collect_returns(node, create_scope=True))
                    elif isinstance(node, ast.If):
                        self._expression(node.condition)
                        baseline = self._snapshot_return_alias_state()
                        results.extend(self._collect_returns(node.then_branch, create_scope=True))
                        then_state = self._snapshot_return_alias_state()
                        self._restore_return_alias_state(baseline)
                        if node.else_branch is not None:
                            results.extend(self._collect_returns(node.else_branch, create_scope=True))
                            else_state = self._snapshot_return_alias_state()
                        else:
                            else_state = baseline
                        self._merge_return_alias_states(then_state, else_state)
                    elif isinstance(node, ast.While):
                        self._expression(node.condition)
                        baseline = self._snapshot_return_alias_state()
                        results.extend(self._collect_returns(node.body, create_scope=True))
                        body_state = self._snapshot_return_alias_state()
                        self._merge_return_alias_states(baseline, body_state)
                    elif isinstance(node, ast.For):
                        iterable_type = self._expression(node.iterable)
                        baseline = self._snapshot_return_alias_state()
                        loop_scope = TypeScope(self.scope)
                        loop_scope.define(node.name, self._iterable_item_type(iterable_type))
                        outer_scope = self.scope
                        self.scope = loop_scope
                        try:
                            results.extend(self._collect_returns(node.body))
                        finally:
                            self.scope = outer_scope
                        body_state = self._snapshot_return_alias_state()
                        self._merge_return_alias_states(baseline, body_state)
                    elif isinstance(node, ast.TryCatch):
                        baseline = self._snapshot_return_alias_state()
                        results.extend(self._collect_returns(node.try_branch, create_scope=True))
                        try_state = self._snapshot_return_alias_state()
                        self._restore_return_alias_state(baseline)
                        catch_scope = TypeScope(self.scope)
                        catch_scope.define(node.catch_name, ANY)
                        outer_scope = self.scope
                        self.scope = catch_scope
                        try:
                            results.extend(self._collect_returns(node.catch_branch))
                        finally:
                            self.scope = outer_scope
                        catch_state = self._snapshot_return_alias_state()
                        self._merge_return_alias_states(try_state, catch_state)
                    else:
                        self._statement(node)
                    if self._statement_always_terminates(node):
                        break
                finally:
                    self.location = previous_location
        finally:
            self.scope = previous
        return results

    def _statement_always_terminates(self, node):
        if isinstance(node, (ast.Return, ast.Throw)):
            return True
        if isinstance(node, ast.Block):
            return self._block_always_terminates(node)
        if isinstance(node, ast.If) and node.else_branch is not None:
            return (
                self._block_always_terminates(node.then_branch)
                and self._block_always_terminates(node.else_branch)
            )
        if isinstance(node, ast.TryCatch):
            return (
                self._block_always_terminates(node.try_branch)
                and self._block_always_terminates(node.catch_branch)
            )
        return False

    def _block_always_terminates(self, block):
        for wrapped in block.statements:
            node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
            if self._statement_always_terminates(node):
                return True
        return False

    def _operator_error(self, operator, left, right):
        self._fail(
            f"Operator '{operator}' does not support operand types {left} and {right}",
            "E5101",
            "Use compatible numeric operands, or two strings with '+'.",
        )

    def _check_index(self, collection_type, index_type, *, key=None):
        if self._is_dynamic(collection_type) or self._is_dynamic(index_type):
            return UNKNOWN
        index_members = self._members(index_type)
        results = []
        for member in self._members(collection_type):
            if member.kind == "Array" or member == STRING:
                if any(index != INT for index in index_members):
                    self._fail(
                        f"Index must be Int, got {index_type}",
                        "E5102",
                        "Use an integer index for arrays and strings.",
                    )
                results.append(member.arguments[0] if member.kind == "Array" else STRING)
            elif member.kind == "Dict":
                if any(index != STRING for index in index_members):
                    self._fail(
                        f"Dictionary key must be String, got {index_type}",
                        "E5102",
                        "Use a string key when indexing a dictionary.",
                    )
                if key is not None and member.fields is not None:
                    results.append(dict(member.fields).get(key, member.arguments[1]))
                else:
                    results.append(member.arguments[1])
            else:
                self._fail(
                    f"Cannot index value of type {member}",
                    "E5102",
                    "Index an Array, String, or Dict value.",
                )
        return union_of(*results)


def analyze_types(program):
    return TypeChecker().analyze(program)


def infer_expression(expression, *, scope=None):
    checker = TypeChecker()
    if scope:
        for name, value_type in scope.items():
            checker.scope.define(name, value_type)
    return checker._expression(expression)

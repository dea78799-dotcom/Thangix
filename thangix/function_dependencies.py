"""Conservative dependency ordering for same-block function return inference."""

from dataclasses import fields, is_dataclass
import heapq

from . import parser as ast


def _iter_nodes(root):
    """Iterate AST nodes without entering nested function or struct bodies."""
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Located):
            stack.append(node.statement)
            continue
        if not is_dataclass(node):
            continue
        yield node
        if isinstance(node, (ast.Function, ast.Struct)):
            continue
        children = []
        for descriptor in fields(node):
            value = getattr(node, descriptor.name)
            if is_dataclass(value):
                children.append(value)
            elif isinstance(value, (list, tuple)):
                pending = list(value)
                while pending:
                    item = pending.pop()
                    if is_dataclass(item):
                        children.append(item)
                    elif isinstance(item, (list, tuple)):
                        pending.extend(item)
        stack.extend(reversed(children))


def _scoped_dependencies(function, builtins, method_receiver):
    def expression_dependencies(expression, shadowed, assigned):
        if expression is None:
            return
        for node in _iter_nodes(expression):
            if isinstance(node, ast.Call):
                if (
                    node.name not in builtins
                    and node.name not in shadowed
                    and node.name not in assigned
                ):
                    yield node.name
            elif (
                method_receiver is not None
                and isinstance(node, ast.MethodCall)
                and isinstance(node.object, ast.Variable)
                and node.object.name == method_receiver
                and method_receiver not in shadowed
                and method_receiver not in assigned
            ):
                yield node.name

    def visit_block(block, inherited, inherited_assigned):
        shadowed = set(inherited)
        assigned = set(inherited_assigned)
        # These declarations are registered before the block's let/assign
        # pre-scan, so they shadow outer names in every initializer.
        for wrapped in block.statements:
            declaration = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
            if isinstance(declaration, (ast.Import, ast.Function, ast.Struct)):
                shadowed.add(declaration.name)

        # TypeChecker pre-scans direct let/assign statements before inferring
        # functions in this block. Let initializers see only earlier lets;
        # function bodies and other statements see every direct let binding.
        scan_shadowed = set(shadowed)
        for wrapped in block.statements:
            node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
            if isinstance(node, ast.Let):
                yield from expression_dependencies(node.initializer, scan_shadowed, assigned)
                scan_shadowed.add(node.name)
            elif isinstance(node, ast.Assign):
                yield from expression_dependencies(node.value, scan_shadowed, assigned)
                if node.name not in scan_shadowed:
                    assigned.add(node.name)
        shadowed.update(scan_shadowed)

        for wrapped in block.statements:
            node = wrapped.statement if isinstance(wrapped, ast.Located) else wrapped
            yield from visit_statement(node, shadowed, assigned)
        return

    def visit_statement(node, shadowed, assigned):
        if isinstance(node, ast.Block):
            yield from visit_block(node, shadowed, assigned)
        elif isinstance(node, ast.Let):
            shadowed.add(node.name)
        elif isinstance(node, ast.Assign):
            if node.name not in shadowed:
                assigned.add(node.name)
        elif isinstance(node, ast.Import):
            shadowed.add(node.name)
        elif isinstance(node, (ast.Function, ast.Struct)):
            shadowed.add(node.name)
        elif isinstance(node, ast.If):
            yield from expression_dependencies(node.condition, shadowed, assigned)
            yield from visit_block(node.then_branch, shadowed, assigned)
            if node.else_branch is not None:
                yield from visit_block(node.else_branch, shadowed, assigned)
        elif isinstance(node, ast.While):
            yield from expression_dependencies(node.condition, shadowed, assigned)
            yield from visit_block(node.body, shadowed, assigned)
        elif isinstance(node, ast.For):
            yield from expression_dependencies(node.iterable, shadowed, assigned)
            loop_scope = set(shadowed)
            loop_scope.add(node.name)
            yield from visit_block(node.body, loop_scope, assigned)
        elif isinstance(node, ast.TryCatch):
            yield from visit_block(node.try_branch, shadowed, assigned)
            catch_scope = set(shadowed)
            catch_scope.add(node.catch_name)
            yield from visit_block(node.catch_branch, catch_scope, assigned)
        elif isinstance(node, ast.Set):
            yield from expression_dependencies(node.object, shadowed, assigned)
            yield from expression_dependencies(node.value, shadowed, assigned)
        elif isinstance(node, ast.IndexAssign):
            yield from expression_dependencies(node.collection, shadowed, assigned)
            yield from expression_dependencies(node.index, shadowed, assigned)
            yield from expression_dependencies(node.value, shadowed, assigned)
        elif isinstance(node, ast.ExpressionStatement):
            yield from expression_dependencies(node.expression, shadowed, assigned)
        elif isinstance(node, (ast.Return, ast.Throw)):
            yield from expression_dependencies(node.value, shadowed, assigned)

    yield from visit_block(function.body, set(function.parameters), set())


def function_dependency_plan(functions, builtins, *, method_receiver=None):
    """Return dependency-first function indexes and indexes in recursive SCCs.

    The functions argument is a source-ordered sequence of (name, Function)
    pairs. Edges are added only for direct calls whose names are not shadowed
    by a parameter or local binding. Unknown or ambiguous calls are omitted,
    preserving conservative inference. When method_receiver is supplied,
    direct calls through that receiver (for example, self.other()) are also
    treated as dependencies.
    """
    count = len(functions)
    if not count:
        return [], set()

    name_to_index = {name: index for index, (name, _) in enumerate(functions)}
    graph = [set() for _ in functions]
    reverse = [set() for _ in functions]

    for index, (_, declaration) in enumerate(functions):
        for target_name in _scoped_dependencies(
            declaration, builtins, method_receiver
        ):
            target = name_to_index.get(target_name)
            if target is None:
                continue
            graph[index].add(target)
            reverse[target].add(index)

    # Iterative Kosaraju pass 1: finishing order.
    visited = set()
    finished = []
    for start in range(count):
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, iter(sorted(graph[start])))]
        while stack:
            node, children = stack[-1]
            try:
                child = next(children)
            except StopIteration:
                finished.append(node)
                stack.pop()
                continue
            if child not in visited:
                visited.add(child)
                stack.append((child, iter(sorted(graph[child]))))

    # Iterative Kosaraju pass 2: strongly connected components.
    component_of = [-1] * count
    components = []
    for start in reversed(finished):
        if component_of[start] != -1:
            continue
        component_index = len(components)
        members = []
        stack = [start]
        component_of[start] = component_index
        while stack:
            node = stack.pop()
            members.append(node)
            for child in sorted(reverse[node], reverse=True):
                if component_of[child] == -1:
                    component_of[child] = component_index
                    stack.append(child)
        components.append(sorted(members))

    recursive = set()
    for members in components:
        if len(members) > 1:
            recursive.update(members)
        elif members[0] in graph[members[0]]:
            recursive.add(members[0])

    # A component depends on each distinct callee component it points to.
    dependencies = [set() for _ in components]
    callers = [set() for _ in components]
    for caller, targets in enumerate(graph):
        caller_component = component_of[caller]
        for target in targets:
            target_component = component_of[target]
            if caller_component != target_component:
                dependencies[caller_component].add(target_component)
                callers[target_component].add(caller_component)

    ready = [
        (components[index][0], index)
        for index, required in enumerate(dependencies)
        if not required
    ]
    heapq.heapify(ready)
    order = []
    while ready:
        _, component_index = heapq.heappop(ready)
        order.extend(components[component_index])
        for caller in sorted(callers[component_index]):
            dependencies[caller].discard(component_index)
            if not dependencies[caller]:
                heapq.heappush(ready, (components[caller][0], caller))

    if len(order) != count:
        raise RuntimeError("Function dependency component graph is not acyclic")
    return order, recursive

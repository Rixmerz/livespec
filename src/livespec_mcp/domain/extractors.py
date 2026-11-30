"""Symbol and reference extractors per language.

Each extractor returns:
  symbols: list[ExtractedSymbol]
  refs:    list[ExtractedRef]   (raw call / reference names; resolved later)
"""

from __future__ import annotations

import ast
import re as _re_rs
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from livespec_mcp.domain.languages import (
    SCHEMA_ONLY_LANGUAGES,
    GrammarUnavailableError,
    detect_language,
    get_parser,
)
from livespec_mcp.domain.matcher import ANNOTATION_HEAD_RE
from livespec_mcp.domain.schema_types import (
    MappedType,
    name_key,
    py_field_alias,
    py_optional,
    py_type,
    ts_type,
    zod_type,
)


@dataclass
class ExtractedSymbol:
    name: str
    qualified_name: str
    kind: str
    signature: str | None
    docstring: str | None
    body_hash_seed: str
    start_line: int
    end_line: int
    parent_qname: str | None = None
    decorators: list[str] = field(default_factory=list)  # v0.5 P1: ordered, dotted form
    visibility: str | None = None  # v0.7 B4: pub / pub(crate) / private / exported / ...


@dataclass
class ExtractedRef:
    src_qname: str
    target_name: str  # last name of the call (e.g. "foo" or "Cls.method")
    line: int
    ref_type: str = "call"
    scope_module: str | None = None  # P0.4: module name imported as the source of `target_name`
    # What `X` is in an attribute call `X.f()` (RECEIVER_* below); None for a
    # call by bare name, and for languages whose receivers are not classified.
    receiver: str | None = None
    # The class a receiver evidently is: `super(Cls, self).f()` names `Cls`;
    # `c = Child(); c.f()` names `Child` (written `scope::Name` when `Child` was
    # imported). The resolver checks it against the project's classes.
    receiver_class: str | None = None


@dataclass
class ExtractedRoute:
    """v0.21 P2: one side of a cross-repo route edge.

    role='server' — an HTTP handler (`@app.get('/x')`); role='client' — a call
    site that hits a route (`fetch('/x')`, `requests.get('/x')`). The resolver
    joins client↔server by normalized path.
    """

    src_qname: str
    role: str  # 'client' | 'server'
    method: str | None
    path: str
    line: int


@dataclass
class ExtractedField:
    """One field of a schema declaration, typed in the neutral model
    (domain/schema_types.py). `optional` = may be absent; `nullable` = may
    hold null. Neither is derived from the other."""

    name: str
    field_key: str
    type: str
    item_type: str | None
    ref_target: str | None
    raw_type: str | None
    optional: bool
    nullable: bool
    line: int
    # The name the field travels under when it is not `name` (a Pydantic alias).
    wire_name: str | None = None


@dataclass
class ExtractedSchema:
    """The fields of the ExtractedSymbol named `src_qname` in the same result,
    in source order (same-file base fields first)."""

    src_qname: str
    flavor: str  # one of schema_types.FLAVORS
    fields: list[ExtractedField]


@dataclass
class ExtractedAccess:
    """One place a symbol reads, writes or defines a table (domain/data_access.py).

    Either `table` is set (the name is written at the site: SQL text, a query
    builder's string argument) or `ref_name` is (a model / entity class, or a
    Spring Data repository type) and the table is resolved after indexing from
    the project's model declarations. `src_qname` is the innermost symbol
    spanning `line`.
    """

    src_qname: str
    access: str  # read | write | ddl
    mechanism: str  # sql | sqlalchemy | django | prisma | knex | typeorm | jpa | ...
    line: int
    table: str | None = None
    schema: str | None = None
    ref_name: str | None = None
    ref_kind: str | None = None  # model | repository


@dataclass
class ExtractedModel:
    """A class that maps to a table (`role='model'`) or a repository interface
    that maps to an entity (`role='repository'`). `table` stays None when the
    source does not state it; `table_source` says whether it was declared or
    follows the framework's naming convention (`flask_candidate`: the
    Flask-SQLAlchemy convention, valid only once the resolver has seen that its
    base `db` is a Flask-SQLAlchemy instance). `src_qname` is empty for a
    declaration outside every symbol (a module-level SQLAlchemy `Table`).

    Other roles feed the resolver and the inventory: `table` (a CREATE TABLE
    written in code), `sqlconst` / `constref` (tables of a module-level SQL
    constant / a use of one imported from another module), `relationship` (a
    write-only or dynamic collection: `name`=attribute, `entity`=target model,
    `owner`=declaring class, `secondary`=association table, `detail`=mode),
    `flask_db` and `skip` (a statement whose table is interpolated)."""

    src_qname: str
    name: str
    role: str  # model | repository | table | sqlconst | constref | relationship | flask_db | skip
    mechanism: str
    line: int
    table: str | None = None
    schema: str | None = None
    entity: str | None = None
    table_source: str | None = None  # declared | convention | flask_candidate
    owner: str | None = None
    secondary: str | None = None
    detail: str | None = None


@dataclass
class ExtractResult:
    symbols: list[ExtractedSymbol] = field(default_factory=list)
    refs: list[ExtractedRef] = field(default_factory=list)
    routes: list[ExtractedRoute] = field(default_factory=list)
    schemas: list[ExtractedSchema] = field(default_factory=list)
    # Data access map: where symbols touch tables, and the model -> table
    # declarations that resolve the ORM ones.
    accesses: list[ExtractedAccess] = field(default_factory=list)
    models: list[ExtractedModel] = field(default_factory=list)
    # P0.4: per-file imports map. local_name -> source_module (qualified name of
    # the module providing it). Used by the resolver to scope short-name lookups.
    imports: dict[str, str] = field(default_factory=dict)
    # TS/JS only: `import { Widget as W }` -> {"W": "Widget"}. A ref to the
    # alias is stored under the ORIGINAL name (scoped by `imports["W"]`).
    import_aliases: dict[str, str] = field(default_factory=dict)
    # Python only: local_name -> the dotted path the name itself is bound to
    # (`from pkg import mod` binds `mod` to `pkg.mod`; `import a.b as m` binds
    # `m` to `a.b`; `import a.b` binds `a` to `a`). Scopes an attribute call's
    # receiver to the module it names, not the package it came from.
    bindings: dict[str, str] = field(default_factory=dict)
    # Python only: the names this file itself defines as a class or binds at
    # module level. A bare name in a type position that is neither imported
    # nor in here cannot name a project symbol, so no ref is stored for it.
    local_type_names: set[str] = field(default_factory=set)
    # True when the source could not be parsed (Python ast.parse SyntaxError).
    # The indexer uses this to PRESERVE the file's existing symbols instead of
    # wiping them (and their spec_symbol links) on a transient parse failure —
    # e.g. a file saved mid-edit. tree-sitter is error-recovering, so this is
    # effectively Python-only.
    parse_error: bool = False
    # Set to the language id when the tree-sitter GRAMMAR could not be loaded,
    # so the file was never parsed at all. Distinct from `parse_error`: there
    # the file was read and rejected, here it was never read. The indexer must
    # not persist such a file — doing so records zero symbols AND advances the
    # content hash, so the next run treats it as unchanged and never retries.
    grammar_missing: str | None = None
    # The load error behind `grammar_missing` (GrammarUnavailableError.error).
    grammar_error: str | None = None


# Compound statements whose bodies can hold conditionally-defined symbols.
# `visit()` descends into these without changing scope so a def under
# `if TYPE_CHECKING:` / a try-import shim / a version guard is still extracted.
_COMPOUND_STMTS: tuple[type, ...] = (
    ast.If,
    ast.Try,
    ast.With,
    ast.AsyncWith,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,  # `except ...: def fallback()` import shims
)
if hasattr(ast, "Match"):  # py3.10+ — descend Match and its case bodies
    _COMPOUND_STMTS = (*_COMPOUND_STMTS, ast.Match, ast.match_case)
if hasattr(ast, "TryStar"):  # py3.11+
    _COMPOUND_STMTS = (*_COMPOUND_STMTS, ast.TryStar)


# ---------- Inheritance and type-position refs ----------

# `symbol_ref.ref_type` values the resolver turns into something other than a
# `calls` edge (indexer._resolve_refs). A class naming its base emits
# REF_INHERIT (-> `inherits`); a name used in a type position (annotation,
# generic argument, isinstance/instanceof, except/catch, throws, as/satisfies)
# emits REF_TYPE (-> `references`). Both resolve only to an indexed symbol of
# a type-like kind, so a builtin or a stdlib name produces no edge.
REF_INHERIT = "inherit"
REF_TYPE = "type"

# Subscripts whose arguments are values, not types: `Literal["users"]` must not
# read as a forward reference to something named `users`.
_PY_VALUE_SUBSCRIPTS = frozenset({"Literal"})


def _py_type_names(node: ast.AST | None) -> Iterator[tuple[str, str | None, int]]:
    """Names in a type expression: ``(name, dotted receiver or None, line)``.

    Walks only the shapes a type is written in (name, attribute, subscript,
    `X | Y`, tuple/list of types, a quoted forward reference); a call or any
    other value expression inside an annotation (`Annotated[int, Field(...)]`)
    names no type and is skipped.
    """
    stack: list[tuple[ast.AST, int]] = [(node, getattr(node, "lineno", 0))] if node else []
    while stack:
        cur, line = stack.pop()
        line = getattr(cur, "lineno", line) or line
        if isinstance(cur, ast.Name):
            yield cur.id, None, line
        elif isinstance(cur, ast.Attribute):
            chain: list[str] = []
            base: ast.AST = cur.value
            while isinstance(base, ast.Attribute):
                chain.append(base.attr)
                base = base.value
            if isinstance(base, ast.Name):
                yield cur.attr, ".".join([base.id, *reversed(chain)]), line
        elif isinstance(cur, ast.Subscript):
            stack.append((cur.value, line))
            head = cur.value
            head_name = (
                head.id
                if isinstance(head, ast.Name)
                else head.attr
                if isinstance(head, ast.Attribute)
                else None
            )
            if head_name not in _PY_VALUE_SUBSCRIPTS:
                stack.append((cur.slice, line))
        elif isinstance(cur, ast.BinOp):
            stack.append((cur.left, line))
            stack.append((cur.right, line))
        elif isinstance(cur, (ast.Tuple, ast.List)):
            stack.extend((e, line) for e in cur.elts)
        elif isinstance(cur, ast.Starred):
            stack.append((cur.value, line))
        elif isinstance(cur, ast.Constant) and isinstance(cur.value, str):
            # A quoted forward reference: `def f() -> "Node"`.
            text = cur.value.strip()
            if text and len(text) <= 200:
                try:
                    stack.append((ast.parse(text, mode="eval").body, line))
                except (SyntaxError, ValueError):
                    pass


def _py_emit_type_refs(
    expr: ast.AST | None,
    src_qname: str,
    out: ExtractResult,
    seen: set[tuple[str, str, str | None]],
    ref_type: str = REF_TYPE,
) -> None:
    """Emit one ref per distinct type name in `expr`, scoped by the file's
    imports the way a call is. A bare name that this file neither imports nor
    defines cannot be a project symbol (it is a builtin, or a type variable),
    so no ref is stored for it."""
    if expr is None:
        return
    for name, receiver, line in _py_type_names(expr):
        scope: str | None
        if receiver is None:
            scope = out.imports.get(name)
            if scope is None:
                if name not in out.local_type_names:
                    continue
            else:
                # `from m import Foo as F`: the symbol is named `Foo`.
                bound = out.bindings.get(name, "")
                real = bound.rsplit(".", 1)[-1]
                if real and real != name and bound.endswith(f".{real}"):
                    name = real
        else:
            first, _, rest = receiver.partition(".")
            base = out.bindings.get(first)
            if base is not None:
                scope = f"{base}.{rest}" if rest else base
            elif first in out.local_type_names:
                scope = None  # `Outer.Inner`, both in this file
            else:
                continue  # `self.x`, a local object: no type named here
        key = (ref_type, name, scope)
        if key in seen:
            continue
        seen.add(key)
        out.refs.append(
            ExtractedRef(
                src_qname=src_qname,
                target_name=name,
                line=line,
                ref_type=ref_type,
                scope_module=scope,
            )
        )


# ---------- Python via ast ----------


def _py_unalias(name: str, out: ExtractResult) -> str:
    """`from m import Foo as F`: a bare call `F()` names the symbol `Foo`. Any
    other name (not imported, or a module bound with `import a.b as m`) stays."""
    scope = out.imports.get(name)
    bound = out.bindings.get(name, "")
    if scope is None or bound == scope:
        return name
    real = bound.rsplit(".", 1)[-1]
    return real if real and real != name and bound.endswith(f".{real}") else name


def _py_annotation(node: ast.AST | None) -> str:
    """Render an annotation back to source, or "" when there is none.

    ``ast.unparse`` can raise on a node this module did not build (it is only
    guaranteed for trees produced by ``ast.parse``, which is all we feed it) —
    an unparseable annotation must degrade to an unannotated parameter, never
    lose the whole symbol.
    """
    if node is None:
        return ""
    try:
        return ast.unparse(node)
    except Exception:
        return ""


def _py_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Full signature INCLUDING annotations and return type.

    The annotations were previously dropped — only ``arg.arg`` was kept — which
    made every Python signature in the index untyped: `_cmd_index(path, force)`
    instead of `_cmd_index(path: str, force: bool) -> int`. That is the single
    most load-bearing part of a signature for a reader who is not opening the
    file, and `node.returns` was never read at all.

    Defaults are rendered as a bare `=...` marker rather than their literal:
    what a caller needs to know is *that* the parameter is optional, and a
    default can be an arbitrary expression that would bloat every signature in
    the store for no added meaning.
    """
    a = node.args
    posonly = list(getattr(a, "posonlyargs", []))
    regular = list(a.args)

    # Defaults bind to the TAIL of posonly+regular, so the offset has to be
    # computed against the combined list or every default lands on the wrong
    # parameter.
    positional = posonly + regular
    first_default = len(positional) - len(a.defaults)

    def render(arg: ast.arg, optional: bool) -> str:
        ann = _py_annotation(arg.annotation)
        out = f"{arg.arg}: {ann}" if ann else arg.arg
        return f"{out}=..." if optional else out

    args = [render(arg, i >= first_default) for i, arg in enumerate(positional)]
    if posonly:
        args.insert(len(posonly), "/")
    if a.vararg:
        ann = _py_annotation(a.vararg.annotation)
        args.append(f"*{a.vararg.arg}: {ann}" if ann else f"*{a.vararg.arg}")
    elif a.kwonlyargs:
        args.append("*")
    # strict=True: the AST guarantees these two are the same length (kw_defaults
    # holds None for kwonly args without a default), so a mismatch is a bug worth
    # hearing about rather than silently truncating the parameter list.
    for arg, default in zip(a.kwonlyargs, a.kw_defaults, strict=True):
        args.append(render(arg, default is not None))
    if a.kwarg:
        ann = _py_annotation(a.kwarg.annotation)
        args.append(f"**{a.kwarg.arg}: {ann}" if ann else f"**{a.kwarg.arg}")

    returns = _py_annotation(node.returns)
    tail = f" -> {returns}" if returns else ""
    return f"{node.name}({', '.join(args)}){tail}"


def _py_extract(source: str, module_name: str) -> ExtractResult:
    out = ExtractResult()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        out.parse_error = True
        return out

    # P0.4: collect imports for resolver scoping. Maps `local_name` -> source module.
    # Module-level imports first; then the ones nested in a function, a class,
    # a `try:` or an `if TYPE_CHECKING:` block, which never override a
    # module-level binding of the same name. A lazy `from pkg import mod`
    # inside a function is the evidence that `mod.f()` there is a module call:
    # without it the receiver reads as an unknown object.
    def _bind(node: ast.Import | ast.ImportFrom, *, nested: bool) -> None:
        # (local name, source module, what the local name itself is bound to)
        triples: list[tuple[str, str, str]] = []
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                triples.append(
                    (alias.asname or top, alias.name, alias.name if alias.asname else top)
                )
        else:
            # A relative import keeps its leading dots (`.blueprints`, `..`):
            # the resolver counts them from the importing file's package. The
            # bare module name it used to store matched every module of that
            # name in the tree.
            mod = "." * node.level + (node.module or "")
            for alias in node.names:
                if alias.name == "*":
                    continue
                bound = (
                    f"{mod}{alias.name}" if not mod or mod.endswith(".") else f"{mod}.{alias.name}"
                )
                triples.append((alias.asname or alias.name, mod, bound))
        for local, mod, bound in triples:
            if nested:
                out.imports.setdefault(local, mod)
                out.bindings.setdefault(local, bound)
            else:
                out.imports[local] = mod
                out.bindings[local] = bound

    top_level = {id(n) for n in tree.body}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            _bind(node, nested=False)
    # One walk of the file's statements (breadth-first, in ast.walk's order)
    # for both the nested imports and the classes `_py_enum_names` needs.
    classes: list[ast.ClassDef] = []
    for node in _py_walk_statements(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if id(node) not in top_level:
                _bind(node, nested=True)
        elif isinstance(node, ast.ClassDef):
            classes.append(node)

    out.local_type_names = {c.name for c in classes}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            out.local_type_names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.local_type_names.add(node.target.id)
        elif hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            if isinstance(node.name, ast.Name):
                out.local_type_names.add(node.name.id)

    enum_names = _py_enum_names(classes)
    # Same-file schema classes by name, in source order: a base declared
    # earlier in the file contributes its fields to a subclass.
    schema_classes: dict[str, tuple[str, list[ExtractedField]]] = {}

    def add_func(
        node: ast.FunctionDef | ast.AsyncFunctionDef, parent_qname: str | None, kind: str
    ) -> str:
        qname = f"{parent_qname}.{node.name}" if parent_qname else f"{module_name}.{node.name}"
        start = node.lineno
        end = getattr(node, "end_lineno", start) or start
        doc = ast.get_docstring(node)
        sig = _py_signature(node)
        seed = f"{sig}|{ast.dump(node, annotate_fields=False, include_attributes=False)}"
        out.symbols.append(
            ExtractedSymbol(
                name=node.name,
                qualified_name=qname,
                kind=kind,
                signature=sig,
                docstring=doc,
                body_hash_seed=seed,
                start_line=start,
                end_line=end,
                parent_qname=parent_qname,
                decorators=_py_decorator_names(node),
            )
        )
        # v0.21 P2: server-side route — record every HTTP handler decorator so
        # the resolver can join it to a frontend call site by path.
        for dec in getattr(node, "decorator_list", []) or []:
            method, path = _http_route_from_decorator_call(dec)
            if path is not None:
                out.routes.append(
                    ExtractedRoute(
                        src_qname=qname,
                        role="server",
                        method=method,
                        path=path,
                        line=start,
                    )
                )
        _collect_calls(node, qname, out)
        return qname

    def add_class(node: ast.ClassDef, parent_qname: str | None) -> str:
        qname = f"{parent_qname}.{node.name}" if parent_qname else f"{module_name}.{node.name}"
        start = node.lineno
        end = getattr(node, "end_lineno", start) or start
        doc = ast.get_docstring(node)
        bases = [ast.unparse(b) if hasattr(ast, "unparse") else "" for b in node.bases]
        sig = f"class {node.name}({', '.join(bases)})"
        seed = f"{sig}|{ast.dump(node, annotate_fields=False, include_attributes=False)}"
        out.symbols.append(
            ExtractedSymbol(
                name=node.name,
                qualified_name=qname,
                kind="class",
                signature=sig,
                docstring=doc,
                body_hash_seed=seed,
                start_line=start,
                end_line=end,
                parent_qname=parent_qname,
                decorators=_py_decorator_names(node),
            )
        )
        # Bases -> `inherits`; generic arguments of a base and the class
        # body's own annotated fields -> `references`, all from the class.
        seen_types: set[tuple[str, str, str | None]] = set()
        for base in node.bases:
            while isinstance(base, ast.Subscript):
                _py_emit_type_refs(base.slice, qname, out, seen_types)
                base = base.value
            if isinstance(base, ast.Name) and base.id == "object":
                continue
            if isinstance(base, (ast.Name, ast.Attribute)):
                _py_emit_type_refs(base, qname, out, seen_types, REF_INHERIT)
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign):
                _py_emit_type_refs(stmt.annotation, qname, out, seen_types)
        # The class body RUNS when the class is defined: `input_formats =
        # Formats()`, `objects = Manager()`, `@register(Cls)` are calls the
        # class makes. Nested defs keep their own calls.
        _collect_calls(node, qname, out, seen_types)
        flavor = _py_schema_flavor(node, schema_classes)
        if flavor is not None:
            fields = _py_class_fields(node, enum_names, schema_classes)
            schema_classes[node.name] = (flavor, fields)
            out.schemas.append(ExtractedSchema(src_qname=qname, flavor=flavor, fields=fields))
        return qname

    def add_type_alias(child: ast.AST, parent_qname: str | None) -> None:
        """Emit a module-level type alias as a `type_alias` symbol.

        `QName = Annotated[str, Field(...)]`, `Workspace = Annotated[...]`,
        `type UserId = int` (3.12+). These are the vocabulary a signature is
        written in — `get_symbol(qname: QName, limit: Limit)` says nothing to a
        reader who cannot look up `QName`, and until now nothing could: the
        extractor emitted only function/class/method, so a consumer resolving
        the types named in a signature found no symbol at all.

        Deliberately NARROW. Only names that look like types by convention
        (CapWords) bound to a subscripted/annotated expression, so ordinary
        module constants (`MAX_ENTRIES = 500`, `_CACHE = {}`) stay out of the
        symbol table and out of dead-code reports.
        """
        targets: list[str] = []
        value: ast.AST | None = None

        if isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
            targets = [child.target.id]
            value = child.value
        elif isinstance(child, ast.Assign):
            targets = [tg.id for tg in child.targets if isinstance(tg, ast.Name)]
            value = child.value
        elif hasattr(ast, "TypeAlias") and isinstance(child, ast.TypeAlias):
            # PEP 695 `type X = ...`, unambiguous by construction.
            if isinstance(child.name, ast.Name):
                targets = [child.name.id]
                value = child.value
        if not targets or value is None:
            return

        pep695 = hasattr(ast, "TypeAlias") and isinstance(child, ast.TypeAlias)
        # A subscript (`Annotated[...]`, `Union[...]`, `dict[str, int]`) or a
        # bare name/attribute alias. A call, literal, or comprehension is a
        # value, not a type.
        looks_typish = isinstance(value, (ast.Subscript, ast.Name, ast.Attribute, ast.BinOp))

        for name in targets:
            if not pep695:
                if not (name[:1].isupper() and not name.isupper()):
                    continue  # not CapWords -> a constant, not a type alias
                if not looks_typish:
                    continue
            qname = f"{module_name}.{name}" if module_name else name
            start = getattr(child, "lineno", 1)
            end = getattr(child, "end_lineno", start) or start
            try:
                rendered = ast.unparse(value)
            except Exception:
                rendered = ""
            out.symbols.append(
                ExtractedSymbol(
                    name=name,
                    qualified_name=qname,
                    kind="type_alias",
                    signature=f"{name} = {rendered}" if rendered else name,
                    docstring=None,
                    body_hash_seed=rendered,
                    start_line=start,
                    end_line=end,
                    parent_qname=parent_qname,
                )
            )
            # The types an alias is built from: `Rows = list[Row]` uses `Row`.
            _py_emit_type_refs(value, qname, out, set())

    def visit(node: ast.AST, parent_qname: str | None, in_class: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if parent_qname is None and not in_class:
                add_type_alias(child, parent_qname)
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if in_class else "function"
                qn = add_func(child, parent_qname, kind)
                visit(child, qn, in_class=False)
            elif isinstance(child, ast.ClassDef):
                qn = add_class(child, parent_qname)
                visit(child, qn, in_class=True)
            elif isinstance(child, _COMPOUND_STMTS):
                # Descend into if/try/with/for/while/match bodies WITHOUT
                # changing scope, so conditionally defined functions/classes
                # (``if TYPE_CHECKING:``, ``try: import X ... except: def X``,
                # version-guarded ``if sys.version_info...`` shims) are still
                # extracted. Without this they were invisible — missing symbols
                # and false dead-code positives on their callers.
                visit(child, parent_qname, in_class)

    visit(tree, None, in_class=False)
    return out


# ---------- Schema declarations (fields in the neutral type model) ----------


def make_schema_field(
    name: str,
    mapped: MappedType,
    raw_type: str | None,
    line: int,
    *,
    optional: bool | None = None,
    wire_name: str | None = None,
) -> ExtractedField:
    """An ExtractedField from a mapped type. `optional` overrides the mapped
    flag where the language decides it outside the type (a Python default, a
    TypeScript `name?:`). `wire_name` is the name the field travels under
    when it is not `name` (a Pydantic alias); the field is matched by it."""
    return ExtractedField(
        name=name,
        field_key=name_key(wire_name or name),
        type=mapped.type,
        item_type=mapped.item_type,
        ref_target=mapped.ref_target,
        raw_type=raw_type,
        optional=mapped.optional if optional is None else optional,
        nullable=mapped.nullable,
        line=line,
        wire_name=wire_name,
    )


_PY_ENUM_BASES = frozenset({"Enum", "StrEnum", "IntEnum", "IntFlag", "Flag"})
_PY_NOT_FIELDS = frozenset({"ClassVar", "InitVar"})


def _py_base_name(node: ast.expr) -> str | None:
    """`pydantic.BaseModel` -> 'BaseModel'; `Generic[T]` -> 'Generic'."""
    return _call_target_name(node.value if isinstance(node, ast.Subscript) else node)


def _py_enum_names(classes: list[ast.ClassDef]) -> frozenset[str]:
    """Enum subclasses declared anywhere in the file (``classes``: every class
    of it), including subclasses of a same-file enum. A field may name one
    declared after its model."""
    names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for c in classes:
            if c.name in names:
                continue
            bases = {_py_base_name(b) for b in c.bases}
            if bases & _PY_ENUM_BASES or bases & names:
                names.add(c.name)
                changed = True
    return frozenset(names)


def _py_schema_flavor(
    node: ast.ClassDef, schema_classes: dict[str, tuple[str, list[ExtractedField]]]
) -> str | None:
    """'dataclass' for `@dataclass` / `@dataclasses.dataclass` / a pydantic
    dataclass; 'pydantic' for a BaseModel subclass or a subclass of a model
    declared earlier in the file; None for any other class."""
    for dec in node.decorator_list:
        if _call_target_name(dec.func if isinstance(dec, ast.Call) else dec) == "dataclass":
            return "dataclass"
    for base in node.bases:
        name = _py_base_name(base)
        if name == "BaseModel":
            return "pydantic"
        if name in schema_classes and schema_classes[name][0] == "pydantic":
            return "pydantic"
    return None


def _py_class_fields(
    node: ast.ClassDef,
    enum_names: frozenset[str],
    schema_classes: dict[str, tuple[str, list[ExtractedField]]],
) -> list[ExtractedField]:
    """@spec:schemas-schema-field-extraction

    Fields of a Pydantic model or dataclass from its class-body annotations:
    same-file base fields first, a redeclared field keeping its base position.
    ClassVar, InitVar, private names and `model_config` are not fields. A
    `Field(alias='...')` keys the field by its alias; its name stays the
    attribute.
    """
    fields: dict[str, ExtractedField] = {}
    for base in node.bases:
        inherited = schema_classes.get(_py_base_name(base) or "")
        if inherited is not None:
            for f in inherited[1]:
                fields[f.name] = f
    for stmt in node.body:
        if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
            continue
        name = stmt.target.id
        if name.startswith("_") or name == "model_config":
            continue
        if _py_base_name(stmt.annotation) in _PY_NOT_FIELDS:
            continue
        fields[name] = make_schema_field(
            name,
            py_type(stmt.annotation, enum_names),
            _py_annotation(stmt.annotation) or None,
            stmt.lineno,
            optional=py_optional(stmt.value),
            wire_name=py_field_alias(stmt.annotation, stmt.value),
        )
    return list(fields.values())


def _ts_property_name(node, text) -> str | None:
    """`id`, `"id"` or `0` as a property key; None for a computed key."""
    if node is None:
        return None
    if node.type in ("property_identifier", "identifier", "number"):
        return text(node)
    if node.type == "string":
        return text(node)[1:-1] or None
    return None


def _ts_object_fields(body, text, enum_names: frozenset[str], inherited: list[ExtractedField]):
    """@spec:schemas-schema-field-extraction

    Fields of a TypeScript interface body or object type: the
    `property_signature` members after the inherited ones (methods, index and
    call signatures are not fields). `name?:` makes a field optional.
    """
    fields: dict[str, ExtractedField] = {f.name: f for f in inherited}
    for c in body.named_children:
        if c.type != "property_signature":
            continue
        name = _ts_property_name(c.child_by_field_name("name"), text)
        if name is None:
            continue
        ann = c.child_by_field_name("type")
        mapped = ts_type(ann, text, enum_names)
        raw = " ".join(text(ann.named_children[-1]).split()) if ann and ann.named_children else None
        question = any(ch.type == "?" for ch in c.children)
        fields[name] = make_schema_field(
            name, mapped, raw, c.start_point[0] + 1, optional=mapped.optional or question
        )
    return list(fields.values())


def _ts_extends_names(node, text) -> list[str]:
    """Same-file candidates in `interface X extends A, B<T>` -> ['A', 'B']."""
    out: list[str] = []
    for c in node.children:
        if c.type != "extends_type_clause":
            continue
        for t in c.named_children:
            if t.type == "generic_type":
                t = t.child_by_field_name("name")
            if t is not None and t.type == "type_identifier":
                out.append(text(t))
    return out


def _ts_enum_names(root, text) -> frozenset[str]:
    """Same-file `enum X` and `type X = 'a' | 'b'` names."""
    names: set[str] = set()
    for c in root.named_children:
        decl = c.child_by_field_name("declaration") if c.type == "export_statement" else c
        if decl is None:
            continue
        name = decl.child_by_field_name("name")
        if name is None:
            continue
        if decl.type == "enum_declaration":
            names.add(text(name))
        elif decl.type == "type_alias_declaration":
            value = decl.child_by_field_name("value")
            if value is not None and ts_type(value, text, frozenset()).type == "enum":
                names.add(text(name))
    return frozenset(names)


# Chained after `z.object({...})` without changing its fields.
_ZOD_OBJECT_MODIFIERS = frozenset(
    {
        "strict",
        "passthrough",
        "strip",
        "catchall",
        "refine",
        "superRefine",
        "describe",
        "brand",
        "readonly",
        "transform",
    }
)


def _zod_object_decl(value, text, receivers: frozenset[str], zod_schemas: dict):
    """(base, object literal) for `z.object({...})` -> (None, obj) or a
    same-file `Base.extend({...})` -> ('Base', obj), either optionally chained
    with .strict()/.passthrough()/.strip()/.refine()/.describe()/…. None for anything else."""
    cur = value
    while cur is not None and cur.type == "call_expression":
        fn = cur.child_by_field_name("function")
        if fn is None or fn.type != "member_expression":
            return None
        obj = fn.child_by_field_name("object")
        prop = fn.child_by_field_name("property")
        method = text(prop) if prop is not None else ""
        if method in _ZOD_OBJECT_MODIFIERS:
            cur = obj
            continue
        args = cur.child_by_field_name("arguments")
        first = args.named_children[0] if args is not None and args.named_children else None
        if first is None or first.type != "object" or obj is None or obj.type != "identifier":
            return None
        if method == "object" and text(obj) in receivers:
            return None, first
        if method == "extend" and text(obj) in zod_schemas:
            return text(obj), first
        return None
    return None


def _zod_object_fields(obj, text, receivers: frozenset[str], inherited: list[ExtractedField]):
    """@spec:schemas-schema-field-extraction

    Fields of a Zod object literal after the inherited ones (`Base.extend`).
    A shorthand `{ address }` is a reference to that schema; spreads are not
    resolved.
    """
    fields: dict[str, ExtractedField] = {f.name: f for f in inherited}
    for c in obj.named_children:
        if c.type == "pair":
            name = _ts_property_name(c.child_by_field_name("key"), text)
            value = c.child_by_field_name("value")
            if name is None or value is None:
                continue
            mapped = zod_type(value, text, receivers)
            raw = " ".join(text(value).split())
        elif c.type == "shorthand_property_identifier":
            name = raw = text(c)
            mapped = MappedType("ref", ref_target=name)
        else:
            continue
        fields[name] = make_schema_field(name, mapped, raw, c.start_point[0] + 1)
    return list(fields.values())


# Per AST class, the fields that can hold child nodes, in `_fields` order.
# `ctx` (Load/Store/Del) is left out: it is a leaf no walk here acts on.
_PY_CHILD_FIELDS: dict[type, tuple[str, ...]] = {}
_AST = ast.AST


def _py_children(node: ast.AST) -> list[ast.AST]:
    """``list(ast.iter_child_nodes(node))`` without the generator machinery
    and without ``ctx`` leaves. Same nodes, same order otherwise."""
    cls = type(node)
    fields = _PY_CHILD_FIELDS.get(cls)
    if fields is None:
        fields = _PY_CHILD_FIELDS[cls] = tuple(f for f in cls._fields if f != "ctx")
    out: list[ast.AST] = []
    for name in fields:
        value = getattr(node, name, None)
        if value is None:
            continue
        if isinstance(value, _AST):
            out.append(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, _AST):
                    out.append(item)
    return out


# The fields that hold statements (or the handlers / match cases that hold
# them). An expression never contains a statement, so these are the only
# paths from the module to an import or a class.
_PY_STATEMENT_FIELDS = ("body", "handlers", "orelse", "finalbody", "cases")


def _py_walk_statements(tree: ast.AST) -> Iterator[ast.AST]:
    """The statements of ``tree`` (plus except handlers and match cases), in
    the order ``ast.walk`` yields them, without visiting a single expression.

    ``ast.walk`` is breadth-first. A statement's depth in the whole tree is
    its depth along this statement-only tree (every step from a statement to
    another goes through a statement, a handler or a case), and within one
    depth the order is inherited from the parents in field order, so the
    statements come out in the same relative order."""
    todo = deque([tree])
    while todo:
        node = todo.popleft()
        cls = type(node)
        fields = _PY_STMT_FIELDS_OF.get(cls)
        if fields is None:
            fields = _PY_STMT_FIELDS_OF[cls] = tuple(
                f for f in cls._fields if f in _PY_STATEMENT_FIELDS
            )
        for name in fields:
            value = getattr(node, name, None)
            if type(value) is list:
                todo.extend(value)
        yield node


_PY_STMT_FIELDS_OF: dict[type, tuple[str, ...]] = {}


_PY_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _py_callee_class(call: ast.Call, out: ExtractResult) -> str | None:
    """`Child(...)` / `mod.Child(...)` as the class name (`scope::Name` when the
    name was imported), for `c = Child()` evidence. Whether it IS a class is the
    resolver's question."""
    fn = call.func
    if isinstance(fn, ast.Name):
        scope = out.imports.get(fn.id)
        return f"{scope}::{fn.id}" if scope else fn.id
    if isinstance(fn, ast.Attribute) and isinstance(fn.value, (ast.Name, ast.Attribute)):
        receiver, scope = _py_receiver(fn, out.bindings)
        if receiver == RECEIVER_MODULE and scope:
            return f"{scope}::{fn.attr}"
    return None


def _py_annotation_class(ann: ast.AST | None, out: ExtractResult) -> str | None:
    if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
        name = ann.value
        return name if name.isidentifier() else None
    if isinstance(ann, ast.Name):
        scope = out.imports.get(ann.id)
        return f"{scope}::{ann.id}" if scope else ann.id
    return None


def _py_local_classes(func_node: ast.AST, out: ExtractResult) -> dict[str, str]:
    """Local names that are evidently an instance of one class in this function:
    bound only by `x = Cls(...)` / `x: Cls = ...` (a parameter without an annotation only
    once a direct body statement rebinds it before any other mention), or a parameter annotated `x: Cls` and
    never rebound to another class. Any other binding of the name (a second class,
    a loop target, `with ... as x`, a call result) drops it."""
    evidence: dict[str, str] = {}
    dropped: set[str] = set()
    unannotated: set[str] = set()

    def note(name: str, cls: str | None) -> None:
        if cls is None or (name in evidence and evidence[name] != cls):
            dropped.add(name)
        else:
            evidence.setdefault(name, cls)

    args = getattr(func_node, "args", None)
    if args is not None:
        for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]:
            if a.annotation is not None and a.arg not in ("self", "cls"):
                note(a.arg, _py_annotation_class(a.annotation, out))
            else:
                unannotated.add(a.arg)
        for a in (args.vararg, args.kwarg):
            if a is not None:
                dropped.add(a.arg)
    stack: list[ast.AST] = _py_children(func_node)
    while stack:
        node = stack.pop()
        if isinstance(node, _PY_SCOPE_NODES):
            continue
        stack.extend(_py_children(node))
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    note(
                        t.id,
                        _py_callee_class(node.value, out)
                        if isinstance(node.value, ast.Call)
                        else None,
                    )
                else:
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            dropped.add(n.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            cls = _py_annotation_class(node.annotation, out)
            if node.value is not None and isinstance(node.value, ast.Call):
                cls = _py_callee_class(node.value, out) or cls
            note(node.target.id, cls)
        elif isinstance(node, (ast.AugAssign, ast.For, ast.AsyncFor, ast.withitem, ast.NamedExpr)):
            tgt = getattr(node, "target", None) or getattr(node, "optional_vars", None)
            if tgt is not None:
                for n in ast.walk(tgt):
                    if isinstance(n, ast.Name):
                        dropped.add(n.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            dropped.add(node.name)
    if unannotated:
        # An unannotated parameter holds what the caller passed, until a direct
        # statement of the body rebinds it (`t = Template(t)`) before any other
        # mention of it: from then on it is that class. A rebinding inside an
        # if/try/loop/with leaves the caller's value possibly intact.
        body = getattr(func_node, "body", None)
        pinned: set[str] = set()
        if isinstance(body, list):
            for i, stmt in enumerate(body):
                if (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and stmt.targets[0].id in unannotated
                    and stmt.targets[0].id not in pinned
                    and isinstance(stmt.value, ast.Call)
                ):
                    name = stmt.targets[0].id
                    if not any(
                        isinstance(n, ast.Name) and n.id == name
                        for prev in body[:i]
                        for n in ast.walk(prev)
                    ):
                        pinned.add(name)
        dropped |= unannotated - pinned
    return {k: v for k, v in evidence.items() if k not in dropped}


def _collect_calls(
    func_node: ast.AST,
    src_qname: str,
    out: ExtractResult,
    seen_types: set[tuple[str, str, str | None]] | None = None,
) -> None:
    # Walk this symbol's body but STOP at nested def/class boundaries — their
    # call sites belong to the nested symbol (extracted separately), not to
    # every enclosing def. ast.walk() would descend into them and attribute an
    # inner call to each ancestor, inflating the edge table and making
    # who_calls report a class/outer that never issues the call.
    stack: list[ast.AST] = _py_children(func_node)
    call_type = ast.Call
    # Type-position names of this symbol (parameter, return and variable
    # annotations, isinstance/issubclass targets, except types), one ref per
    # distinct name.
    if seen_types is None:
        seen_types = set()
    _py_emit_type_refs(getattr(func_node, "returns", None), src_qname, out, seen_types)
    local_classes: dict[str, str] | None = None
    while stack:
        node = stack.pop()
        if isinstance(node, _PY_SCOPE_NODES):
            continue
        stack.extend(_py_children(node))
        node_type = type(node)
        if node_type is ast.arg or node_type is ast.AnnAssign:
            _py_emit_type_refs(node.annotation, src_qname, out, seen_types)
        elif node_type is ast.ExceptHandler:
            _py_emit_type_refs(node.type, src_qname, out, seen_types)
        if node_type is call_type:
            if (
                type(node.func) is ast.Name
                and node.func.id in ("isinstance", "issubclass")
                and len(node.args) == 2
            ):
                _py_emit_type_refs(node.args[1], src_qname, out, seen_types)
            _emit_py_callback_refs(node, src_qname, out)
            # A class handed over as a value (`warnings.warn(msg, Warn)`,
            # `Thread(target=..., cls=Foo)`) is used by the callee. Only names
            # this file imports or defines become refs, and the resolver keeps
            # the ones that name a class.
            for arg in (*node.args, *(k.value for k in node.keywords)):
                if isinstance(arg, (ast.Name, ast.Attribute)):
                    _py_emit_type_refs(arg, src_qname, out, seen_types)
            client = _py_client_route(node)
            if client is not None:
                method, path = client
                out.routes.append(
                    ExtractedRoute(
                        src_qname=src_qname,
                        role="client",
                        method=method,
                        path=path,
                        line=getattr(node, "lineno", 0),
                    )
                )
            if (
                type(node.func) is ast.Name
                and node.func.id == "super"
                and "super" not in out.imports
            ):
                # The builtin: it reaches no project symbol, whatever a project
                # method or function happens to be called (Django's template
                # tag `BlockNode.super`). `super().f()` is the attribute call.
                continue
            target = _call_target_name(node.func)
            if target:
                receiver: str | None = None
                receiver_class: str | None = None
                if isinstance(node.func, ast.Attribute):
                    # An attribute call is scoped by its RECEIVER only, never by
                    # its bare name: `"".join(x)` in a file that imported some
                    # project `join` is still str.join.
                    receiver, scope = _py_receiver(node.func, out.bindings)
                    if receiver == RECEIVER_LITERAL:
                        # A method of a builtin value; no project symbol.
                        continue
                    if receiver == RECEIVER_SUPER:
                        sup = node.func.value
                        if (
                            isinstance(sup, ast.Call)
                            and sup.args
                            and isinstance(sup.args[0], ast.Name)
                        ):
                            receiver_class = sup.args[0].id  # super(Cls, self)
                    elif receiver == RECEIVER_OBJECT and isinstance(node.func.value, ast.Name):
                        if local_classes is None:
                            local_classes = _py_local_classes(func_node, out)
                        receiver_class = local_classes.get(node.func.value.id)
                else:
                    # P0.4: if the target name was imported in this file, tag
                    # the ref with the originating module so the resolver can
                    # scope.
                    scope = out.imports.get(target)
                    target = _py_unalias(target, out)
                out.refs.append(
                    ExtractedRef(
                        src_qname=src_qname,
                        target_name=target,
                        line=getattr(node, "lineno", 0),
                        scope_module=scope,
                        receiver=receiver,
                        receiver_class=receiver_class,
                    )
                )


# v0.21: Python callback-argument refs. A function passed as an argument is
# invoked later by the callee (`atexit.register(cleanup)`, `Thread(target=fn)`,
# `Watcher(on_reindex=cb)`, `sorted(xs, key=fn)`) — without a ref it looks dead.
# Mirror the TS `callback_arg` handling, but conservatively scoped so we don't
# emit a ref for every bare-Name data argument: only when the CALLEE is a known
# registration/scheduling call, or the KEYWORD name signals a callback.
_PY_CALLBACK_REG_NAMES = frozenset(
    {
        "register",
        "connect",
        "subscribe",
        "signal",
        "add_callback",
        "add_done_callback",
        "add_signal_handler",
        "call_soon",
        "call_later",
        "submit",
        "apply_async",
        "add_handler",
        "addhandler",
    }
)
_PY_CALLBACK_KW_NAMES = frozenset(
    {
        "target",
        "key",
        "callback",
        "hook",
        "fn",
        "func",
        "handler",
        "default_factory",
        "on_reindex",
    }
)


def _emit_py_callback_refs(node: ast.Call, src_qname: str, out: ExtractResult) -> None:
    """Emit ``callback_arg`` refs for a function passed as an argument.

    Conservative (mirrors the TS side): a bare-``Name`` argument only counts as
    a callback when the callee is a known registration/scheduling call
    (``atexit.register(fn)``, ``executor.submit(task)``) OR it is a keyword whose
    name signals a callback (``target=``, ``key=``, ``on_reindex=``, ``on_*``).
    The resolver's name index self-limits these to actually-defined symbols, and
    ambiguous multi-candidate matches land at the default-filtered weight 0.5.
    """
    callee = _call_target_name(node.func)
    callee_is_reg = callee is not None and callee.lower() in _PY_CALLBACK_REG_NAMES

    def _emit(name_node: ast.AST) -> None:
        if isinstance(name_node, ast.Name):
            out.refs.append(
                ExtractedRef(
                    src_qname=src_qname,
                    target_name=_py_unalias(name_node.id, out),
                    line=getattr(name_node, "lineno", getattr(node, "lineno", 0)),
                    ref_type="callback_arg",
                    scope_module=out.imports.get(name_node.id),
                )
            )

    if callee_is_reg:
        for a in node.args:
            _emit(a)
    for kw in node.keywords:
        if kw.arg is None:  # **kwargs splat
            continue
        if callee_is_reg or kw.arg in _PY_CALLBACK_KW_NAMES or kw.arg.startswith("on_"):
            _emit(kw.value)


_HTTP_CLIENT_VERBS = frozenset({"get", "post", "put", "delete", "patch", "head", "options"})
_TS_TEMPLATE_URL_WITH_SLASH = _re_rs.compile(r"^\$\{[^}]{1,80}\}(/[^`${]{1,200})$")
_TS_TEMPLATE_URL_WITHOUT_SLASH = _re_rs.compile(r"^\$\{[^}]{1,80}\}([^`${/][^`${]{0,200})$")


def _strip_balanced_template_interps(raw: str, *, max_len: int = 500) -> str:
    """Replace ``${...}`` (nested-brace aware, bounded) with ``{}``."""
    s = raw[:max_len]
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "$" and i + 1 < n and s[i + 1] == "{":
            depth = 0
            j = i + 1
            end = min(n, i + 240)
            while j < end:
                ch = s[j]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                j += 1
            out.append("{}")
            i = j
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _path_from_template_raw(raw: str) -> str | None:
    """Turn a template/string URL into a path matchable by ``normalize_route_path``.

    Handles ``${base}/flights/v2``, multi-segment
    ``${base}/list/${a}/${b}/${c}``, and nested-ternary URL builders
    that collapse to ``/list/{}/{}/{}``.

    Do **not** strip on bare ``?`` before collapsing: JS ternaries inside
    ``${cond ? `x/` : ""}`` contain ``?`` and are not query strings.
    Query/fragment are stripped after collapse (or by ``normalize_route_path``).
    """
    raw = raw.strip()
    if not raw:
        return None
    if "${" not in raw:
        raw = raw.split("?", 1)[0].split("#", 1)[0].strip()
        return raw if raw.startswith(("/", "http")) else None
    matched = _TS_TEMPLATE_URL_WITH_SLASH.fullmatch(raw[:300])
    if matched is not None:
        return matched.group(1)
    matched = _TS_TEMPLATE_URL_WITHOUT_SLASH.fullmatch(raw[:300])
    if matched is not None:
        return f"/{matched.group(1)}"
    collapsed = _strip_balanced_template_interps(raw)
    collapsed = collapsed.split("?", 1)[0].split("#", 1)[0]
    if collapsed.startswith("{}"):
        collapsed = collapsed[2:]
    if not collapsed.startswith("/"):
        return None
    # Adjacent interps from optional ternaries (`${a}${b}${c}`) become
    # `{}{}{}` — split into path segments so they match `/list/{}/{}/{}`.
    while "{}{}" in collapsed:
        collapsed = collapsed.replace("{}{}", "{}/{}", 1)
    parts = [p for p in collapsed.split("/") if p != ""]
    return "/" + "/".join(parts) if parts else None


def _ts_call_fn_node(call_node):
    """Return the callee node, unwrapping ``await_expression`` if needed.

    tree-sitter-typescript quirk: ``await axios.get<T>(...)`` (and the same
    shape for wrapper calls) puts ``await_expression`` in the call's function
    field when type arguments are present.
    """
    fn = (
        call_node.child_by_field_name("function")
        if hasattr(call_node, "child_by_field_name")
        else None
    )
    while fn is not None and fn.type == "await_expression":
        fn = next((c for c in fn.children if c.type != "await"), None)
    return fn


def _ts_http_call_uses_param(call_node, param: str, text) -> bool:
    """True if ``call_node`` is fetch/axios/got whose first arg is ``param``."""
    fn = _ts_call_fn_node(call_node)
    if fn is None:
        return False
    is_http = False
    if fn.type == "identifier" and text(fn) in ("fetch", "axios", "got"):
        is_http = True
    elif fn.type == "member_expression":
        prop = fn.child_by_field_name("property")
        obj = fn.child_by_field_name("object")
        if prop is None or obj is None:
            return False
        if text(prop).lower() not in _HTTP_CLIENT_VERBS:
            return False
        obj_name = (_ts_leftmost_ident(fn, text) or text(obj)).lower().lstrip("$")
        if obj_name not in _TS_HTTP_CLIENT_OBJS:
            return False
        is_http = True
    if not is_http:
        return False
    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return False
    positional = [a for a in args_node.children if a.type not in ("(", ")", ",", "comment")]
    return bool(positional) and positional[0].type == "identifier" and text(positional[0]) == param


def _ts_fn_first_param(fn_node, text) -> str | None:
    """First formal parameter name of a JS/TS function-like node."""
    params = None
    if hasattr(fn_node, "child_by_field_name"):
        params = fn_node.child_by_field_name("parameters")
        if params is None:
            params = fn_node.child_by_field_name("formal_parameters")
        # Single-param arrow: ``url =>`` uses a bare `parameter` field.
        if params is None:
            single = fn_node.child_by_field_name("parameter")
            if single is not None and single.type == "identifier":
                return text(single)
            if single is not None:
                ident = single.child_by_field_name("pattern") or single.child_by_field_name("name")
                if ident is not None and ident.type == "identifier":
                    return text(ident)
    if params is None:
        return None
    for child in params.children:
        if child.type == "identifier":
            return text(child)
        if child.type in ("required_parameter", "optional_parameter", "assignment_pattern"):
            pat = child.child_by_field_name("pattern") or child.child_by_field_name("name")
            if pat is not None and pat.type == "identifier":
                return text(pat)
            for c in child.children:
                if c.type == "identifier":
                    return text(c)
    return None


def _ts_find_http_wrappers(root, src_bytes: bytes) -> frozenset[str]:
    """Same-file helpers whose first param is forwarded to fetch/axios/got.

    Covers ``makeRequest(url, body)`` wrappers: callers pass a URL
    template and the helper performs the HTTP call. Names only — method stays
    agnostic at the call site (matches ``fetch`` weight).
    """

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    wrappers: set[str] = set()

    def body_forwards_param(body, param: str) -> bool:
        stack = [body]
        while stack:
            node = stack.pop()
            if node.type == "call_expression" and _ts_http_call_uses_param(node, param, text):
                return True
            # Do not descend into nested named functions (their params differ).
            if node is not body and node.type in (
                "function_declaration",
                "function_expression",
                "arrow_function",
                "method_definition",
            ):
                continue
            stack.extend(node.children)
        return False

    def consider(name: str | None, fn_node) -> None:
        if not name:
            return
        param = _ts_fn_first_param(fn_node, text)
        if not param:
            return
        body = (
            fn_node.child_by_field_name("body") if hasattr(fn_node, "child_by_field_name") else None
        )
        if body is None:
            return
        if body_forwards_param(body, param):
            wrappers.add(name)

    stack = [root]
    while stack:
        node = stack.pop()
        if node.type == "function_declaration":
            name_node = node.child_by_field_name("name")
            consider(text(name_node) if name_node else None, node)
        elif node.type == "method_definition":
            name_node = node.child_by_field_name("name")
            consider(text(name_node) if name_node else None, node)
        elif node.type == "variable_declarator":
            name_node = node.child_by_field_name("name")
            value = node.child_by_field_name("value")
            if (
                name_node is not None
                and name_node.type == "identifier"
                and value is not None
                and value.type in ("arrow_function", "function_expression")
            ):
                consider(text(name_node), value)
        stack.extend(node.children)
    return frozenset(wrappers)


# TS/JS: object identifiers that denote an HTTP client, so `axios.get('/x')` is
# a client call but Hono's `app.get('/x', handler)` (object `app`) is not. The
# allowlist is a first filter only — the definitive server-vs-client
# discriminator is a trailing handler arg (see `_TS_HANDLER_ARG_TYPES`), since
# router variables are commonly named `api`/`client`/`request` too.
_TS_HTTP_CLIENT_OBJS = frozenset(
    {
        "axios",
        "api",
        "http",
        "https",
        "client",
        "request",
        "httpclient",
        "$http",
        "fetch",
        "got",
    }
)
# tree-sitter node types for a route-handler argument: a function/arrow, or a
# bare identifier naming a handler. Their presence after the URL marks a SERVER
# route registration (`api.get('/x', handler)`), never a client call.
_TS_HANDLER_ARG_TYPES = frozenset(
    {
        "arrow_function",
        "function_expression",
        "function",
        "generator_function",
        "identifier",
    }
)


def _py_client_route(call: ast.Call) -> tuple[str | None, str] | None:
    """Detect a Python HTTP client call — ``requests.get('/x')`` /
    ``httpx.post('/x')`` / ``session.get('/x')`` — returning (method, path).

    Conservative: the attribute must be an HTTP verb AND the first positional
    arg a string literal that looks like a path/URL (``/...`` or ``http...``),
    so ``some_dict.get('key')`` never registers as a route."""
    fn = call.func
    if not isinstance(fn, ast.Attribute) or fn.attr.lower() not in _HTTP_CLIENT_VERBS:
        return None
    if not call.args:
        return None
    path = _ast_str_constant(call.args[0])
    if not path or not (path.startswith("/") or path.startswith("http")):
        return None
    return fn.attr.upper(), path


def _leftmost_name(node: ast.AST) -> str | None:
    """For `a.b.c`, return `a`."""
    while isinstance(node, ast.Attribute):
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    return None


# What the receiver of an attribute call (`X.f()`) is known to be. Stored on
# symbol_ref.receiver; the resolver reads it (indexer._resolve_refs). A call by
# bare name (`f()`) has no receiver (None) and resolves as it always did.
RECEIVER_MODULE = "module"  # X is a name this file imports: `mod.f()`, `os.path.join()`
RECEIVER_SELF = "self"  # `self.f()`, `cls.f()`: a method of a class
RECEIVER_OBJECT = "object"  # anything else: a local, a parameter, `a.b.f()`, `g().f()`
RECEIVER_SUPER = "super"  # `super().f()`, `super(Cls, self).f()`, `super.f()`: the BASE's method
RECEIVER_TYPE = (
    "type"  # Java `Type::method`: X is a class NAME (resolved strictly, never by method name)
)
RECEIVER_LITERAL = "literal"  # `"".join()`, `[].append()`: never emitted as a ref

_PY_LITERAL_RECEIVERS = (
    ast.Constant,
    ast.JoinedStr,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Set,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
)


def _py_receiver(func: ast.Attribute, bindings: dict[str, str]) -> tuple[str, str | None]:
    """Classify the receiver of ``X.f()`` and return ``(receiver, scope_module)``.

    For an imported receiver the scope is the dotted path it names: the
    import's binding plus the attributes between it and the call
    (``os.path.join`` → ``os.path``; ``from pkg import mod; mod.f()`` →
    ``pkg.mod``; ``import pkg.mod as m; m.f()`` → ``pkg.mod``).

    Only a receiver rooted in an imported name is evidence of a module (or of a
    class imported from one); ``self``/``cls``/``super()`` are evidence of a
    method; a literal is a builtin type. Everything else is an object of
    unknown type, which can only reach a method, never a module-level function.
    """
    value = func.value
    if isinstance(value, _PY_LITERAL_RECEIVERS):
        return RECEIVER_LITERAL, None
    if isinstance(value, ast.Name) and value.id in ("self", "cls"):
        return RECEIVER_SELF, None
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "super"
    ):
        return RECEIVER_SUPER, None
    chain: list[str] = []
    cur: ast.AST = value
    while isinstance(cur, ast.Attribute):
        chain.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name) and cur.id in bindings:
        # The function lives inside the imported module (`from pkg import mod;
        # mod.func()`), or is a method of a class imported from one.
        return RECEIVER_MODULE, ".".join([bindings[cur.id], *reversed(chain)])
    return RECEIVER_OBJECT, None


def _call_target_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _py_decorator_names(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> list[str]:
    """Return ordered dotted names for each decorator on a Python def/class.

    Captures both bare (`@route`) and called (`@app.route("/")`) forms, plus
    deeply attribute-accessed (`@router.api.v1.get`). Falls back to
    `ast.unparse(...)` for exotic decorators (lambdas, subscripts) so the
    field is never empty for an actually-decorated symbol."""
    out: list[str] = []
    for d in getattr(node, "decorator_list", []) or []:
        target = d.func if isinstance(d, ast.Call) else d
        name = _decorator_dotted(target)
        if name is None:
            try:
                name = ast.unparse(d)
            except Exception:
                name = None
        if name:
            out.append(name)
    return out


def _decorator_dotted(node: ast.AST) -> str | None:
    """Return `a.b.c` for nested ast.Attribute on ast.Name; else None."""
    parts: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


# Flask / FastAPI / Starlette HTTP route decorators (last dotted segment).
_HTTP_VERB_DECORATOR_LASTSEGS = frozenset(
    {
        "get",
        "post",
        "put",
        "delete",
        "patch",
        "head",
        "options",
    }
)
HTTP_ROUTE_DECORATOR_LASTSEGS = _HTTP_VERB_DECORATOR_LASTSEGS | frozenset(
    {
        "route",
        "api_route",
        "websocket",
    }
)

# v0.21 P2: route path normalization — the join key between a frontend call
# site and a backend handler. Every framework's path-param syntax collapses to
# a single `{}` placeholder so `/users/<int:id>` (Flask), `/users/{id}`
# (FastAPI/Hono) and `/users/:id` (Express/React-router) all match, and a
# concrete client call `/users/123` matches the template too.
_ROUTE_PARAM_PATTERNS = (
    _re_rs.compile(r"<[^>]+>"),  # Flask <int:id>, <id>
    _re_rs.compile(r"\{[^}]+\}"),  # FastAPI / Hono {id}
    _re_rs.compile(r":[A-Za-z_][A-Za-z0-9_]*"),  # Express / React-router :id
    _re_rs.compile(r"\*+"),  # wildcards
)
_URL_SCHEME_RE = _re_rs.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://[^/]+(/.*)?$")


def normalize_route_path(raw: str | None) -> str:
    """Canonicalize a route/URL string into a match key.

    Strips scheme+host and query/fragment, collapses every path parameter (and
    bare numeric segments) to ``{}``, dedups slashes, and enforces a leading
    slash with no trailing slash (root ``/`` excepted). Returns ``""`` for an
    empty/None input so the resolver can skip it.
    """
    if not raw:
        return ""
    s = raw.strip()
    m = _URL_SCHEME_RE.match(s)
    if m:
        s = m.group(1) or "/"
    s = s.split("?", 1)[0].split("#", 1)[0]
    for pat in _ROUTE_PARAM_PATTERNS:
        s = pat.sub("{}", s)
    norm_parts = ["{}" if (seg and seg != "{}" and seg.isdigit()) else seg for seg in s.split("/")]
    s = "/".join(norm_parts)
    s = _re_rs.sub(r"/{2,}", "/", s)
    if not s.startswith("/"):
        s = "/" + s
    if len(s) > 1 and s.endswith("/"):
        s = s.rstrip("/")
    return s


def _ast_str_constant(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _ast_http_methods(node: ast.AST) -> list[str]:
    """Extract HTTP method strings from ``methods=[...]`` / ``methods=(...)``."""
    if isinstance(node, (ast.List, ast.Tuple)):
        out: list[str] = []
        for elt in node.elts:
            s = _ast_str_constant(elt)
            if s:
                out.append(s.upper())
        return out
    s = _ast_str_constant(node)
    return [s.upper()] if s else []


def _http_route_parts(dec: ast.AST) -> tuple[list[str], str | None, str | None]:
    """Parse one route decorator call into ``(methods, path, receiver)``.

    ``methods`` keeps every verb of ``methods=[...]`` in source order (Flask
    defaults to ``["GET"]``); ``receiver`` is the object the decorator hangs off
    (``bp`` in ``@bp.route``) when it is a plain name, else ``None``.
    """
    if not isinstance(dec, ast.Call):
        return [], None, None
    name = _decorator_dotted(dec.func)
    if not name:
        return [], None, None
    last = name.rsplit(".", 1)[-1].lower()
    if last not in HTTP_ROUTE_DECORATOR_LASTSEGS:
        return [], None, None
    path = _ast_str_constant(dec.args[0]) if dec.args else None
    methods: list[str]
    if last in _HTTP_VERB_DECORATOR_LASTSEGS:
        methods = [last.upper()]
    elif last == "websocket":
        methods = ["WEBSOCKET"]
    else:
        methods = []
        for kw in dec.keywords:
            if kw.arg == "methods" and kw.value is not None:
                methods = list(dict.fromkeys(_ast_http_methods(kw.value)))
                if methods:
                    break
        if not methods:
            methods = ["GET"]
    parts = name.split(".")
    receiver = parts[0] if len(parts) == 2 else None
    return methods, path, receiver


def _http_route_from_decorator_call(dec: ast.AST) -> tuple[str | None, str | None]:
    """Parse one ``@app.get('/x')`` / ``@app.route('/x', methods=[...])`` call."""
    methods, path, _receiver = _http_route_parts(dec)
    return (methods[0] if methods else None), path


def parse_python_http_route_details(source: str, start_line: int) -> dict[str, Any] | None:
    """Like :func:`parse_python_http_route` but keeps every method and the receiver.

    Returns ``{"methods": [...], "path": str, "receiver": str | None}`` for the
    handler at ``start_line`` (first stacked decorator with a string path), or
    ``None`` when there is none.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.lineno != start_line:
            continue
        for dec in node.decorator_list:
            methods, path, receiver = _http_route_parts(dec)
            if path is not None:
                return {"methods": methods, "path": path, "receiver": receiver}
        return None
    return None


def parse_python_http_route(source: str, start_line: int) -> dict[str, str | None]:
    """Return ``http_method`` / ``http_path`` for a Python handler at ``start_line``.

    Reads Flask/FastAPI/Starlette-style decorator calls on the function or
    async function whose ``lineno`` equals ``start_line``. When several HTTP
    decorators are stacked, the first with a string path wins.
    """
    details = parse_python_http_route_details(source, start_line)
    if details is None:
        return {"http_method": None, "http_path": None}
    methods = details["methods"]
    return {"http_method": methods[0] if methods else None, "http_path": details["path"]}


def infer_python_http_framework(source: str) -> str:
    """Guess flask vs fastapi from bounded import scan of module source."""
    head = source[:8192].lower()
    if "fastapi" in head or "starlette" in head:
        return "fastapi"
    if "flask" in head:
        return "flask"
    return "fastapi"


# ---------- Generic tree-sitter ----------


def _extract_visibility(node, src_bytes: bytes, language: str) -> str | None:
    """Best-effort visibility extraction for tree-sitter languages.

    Returns one of:
      - 'pub', 'pub(crate)', 'pub(super)' (Rust)
      - 'public', 'private', 'protected' (Java/PHP)
      - 'exported' (TS/JS, presence of `export` keyword)
      - 'private' (Rust default for items WITHOUT a visibility_modifier)
      - None (language doesn't have a known model — Go, etc.)

    Rust convention: capitalized identifiers in Go are 'public'-equivalent
    but Go's grammar doesn't tag them so we leave them unmarked.
    """
    if language == "rust":
        for c in node.children:
            if c.type == "visibility_modifier":
                txt = src_bytes[c.start_byte : c.end_byte].decode("utf-8", errors="replace")
                # Strip whitespace; preserve `pub`, `pub(crate)`, `pub(super)`, `pub(in path)`.
                return txt.strip()
        return "private"
    if language in ("javascript", "typescript", "tsx"):
        # Walk siblings — `export` typically wraps the declaration in an
        # export_statement node, so check the parent.
        parent = node.parent if hasattr(node, "parent") else None
        if parent is not None and parent.type in ("export_statement", "export_default_declaration"):
            return "exported"
        return None
    if language == "java":
        for c in node.children:
            if c.type == "modifiers":
                txt = src_bytes[c.start_byte : c.end_byte].decode("utf-8", errors="replace")
                if "public" in txt:
                    return "public"
                if "protected" in txt:
                    return "protected"
                if "private" in txt:
                    return "private"
        return None
    if language == "php":
        for c in node.children:
            if c.type in ("visibility_modifier", "modifiers"):
                txt = src_bytes[c.start_byte : c.end_byte].decode("utf-8", errors="replace").lower()
                for vis in ("public", "private", "protected"):
                    if vis in txt:
                        return vis
        return None
    return None


def _normalize_ts_body(node, src_bytes: bytes, *, drop_trailing_commas: bool = False) -> str:
    """Reformat-stable body seed for tree-sitter languages.

    Walks the syntax tree and emits only LEAF tokens joined by single spaces.
    This makes the seed invariant under:
    - any whitespace change (indent, blank lines, spacing around punctuation)
    - comment add/remove (comment nodes are skipped by type prefix)
    A real semantic change (literal, identifier, operator) still alters the
    leaf token stream and produces a different hash.

    Falls back to the raw source slice if the walk yields nothing (defensive).
    """
    parts: list[str] = []

    def visit(n) -> None:
        # Skip comment-like nodes regardless of grammar
        ntype = n.type
        if ntype == "comment" or "comment" in ntype:
            return
        if not n.children:
            raw = src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")
            # Whitespace INSIDE a string/char/template literal is semantic —
            # `"pad "` vs `"pad"` must drift the hash — so only strip tokens
            # that are not string content.
            parent_type = n.parent.type if n.parent is not None else ""
            in_literal = (
                "string" in ntype
                or "string" in parent_type
                or "template" in parent_type
                or "char" in parent_type
            )
            txt = raw if in_literal else raw.strip()
            if txt:
                parts.append(txt)
            return
        for c in n.children:
            visit(c)

    visit(node)
    if not parts:
        return src_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    if drop_trailing_commas:
        # `f(a, b)` -> `f(\n  a,\n  b,\n)` is what deno fmt / prettier do to
        # a call once it wraps. Only applied to symbols that span a wrapper
        # call (`define.middleware(…)`), which have no seeds from before this
        # rule; applying it everywhere would drift every existing TS hash once.
        parts = [
            t
            for i, t in enumerate(parts)
            if not (t == "," and parts[i + 1 : i + 2] in ([")"], ["]"], ["}"]))
        ]
    return " ".join(parts)


# Node-type heuristics: covers most C-family + Go.
_DEF_NODE_TYPES = {
    "function_declaration",
    "method_declaration",
    "function_definition",
    "method_definition",
    "class_declaration",
    "class_definition",
    "interface_declaration",
    # Java / TypeScript enums, Java `@interface`: type declarations like the
    # class and interface above (kind "class", as Rust's `enum_item`).
    "enum_declaration",
    "annotation_type_declaration",
    "record_declaration",
    # Rust
    "function_item",  # plain Rust functions
    "impl_item",  # walked specially to qualify methods as Type::method
    "trait_item",  # trait definitions and their default methods
    "struct_item",  # treated as classes
    "enum_item",
    # Go: structs/interfaces declared as type_spec inside type_declaration
    "type_spec",
    # Ruby
    "method",  # def foo
    "singleton_method",  # def self.foo
    "class",  # class Foo
    "module",  # module Foo
}

_CALL_NODE_TYPES = {
    "call_expression",
    "function_call",
    "method_invocation",
    "invocation_expression",
    "call",
    # PHP-specific
    "function_call_expression",
    "method_call_expression",
    "scoped_call_expression",
    "member_call_expression",
    # Ruby is just `call` (already covered)
}

# Anonymous function literals — name comes from the surrounding binding
_ANONYMOUS_FN_TYPES = {
    "arrow_function",  # JS/TS: const f = () => {}
    "function_expression",  # JS/TS: const f = function () {}
}

# How deep `_ts_call_wraps_function` looks through nested wrappers
# (`withAuth(handle(async () => …))`) and object-literal arguments.
_CALL_WRAP_MAX_DEPTH = 3


def _ts_call_wraps_function(call_node, depth: int = 0) -> bool:
    """True when a JS/TS call expression hands a function literal to its callee.

    The framework-callback shape: Fresh 2's `define.middleware(async (ctx) =>
    …)` and `define.handlers({ GET() {…}, POST: handle(async (ctx) => …) })`,
    `define.page(function Home() {…})`, `createRoute(() => …)`, zustand's
    `create((set) => …)`. A binding initialised this way IS the function the
    framework calls, so it gets a symbol named after the binding — exactly as
    `const f = () => {}` does. A call whose arguments are only values
    (`compute(3)`, `new Hono()`, `express()`) is not this shape.

    Looks at direct arguments, nested wrapper calls and object literals that
    hold a method or a function-valued property, up to `_CALL_WRAP_MAX_DEPTH`.
    """
    if call_node is None or call_node.type != "call_expression" or depth > _CALL_WRAP_MAX_DEPTH:
        return False
    args = call_node.child_by_field_name("arguments")
    if args is None:
        return False
    for a in args.named_children:
        if a.type in _ANONYMOUS_FN_TYPES:
            return True
        if a.type == "call_expression" and _ts_call_wraps_function(a, depth + 1):
            return True
        if a.type == "object" and _ts_object_holds_function(a, depth + 1):
            return True
    return False


def _ts_object_holds_function(obj_node, depth: int) -> bool:
    """`{ GET() {…} }` / `{ POST: async () => … }` / `{ POST: handle(() => …) }`."""
    for m in obj_node.named_children:
        if m.type == "method_definition":
            return True
        if m.type == "pair":
            v = m.child_by_field_name("value")
            if v is None:
                continue
            if v.type in _ANONYMOUS_FN_TYPES:
                return True
            if v.type == "call_expression" and _ts_call_wraps_function(v, depth + 1):
                return True
    return False


def _ts_first_named_fn_arg(call_node, src_bytes: bytes) -> str | None:
    """Name of the first NAMED function-expression argument, if any.

    `define.page(function Register({ data }) {…})` -> 'Register'. Used to name
    the symbol for `export default <wrapper>(function Name() {…})`, which has
    no binding of its own.
    """
    args = call_node.child_by_field_name("arguments")
    if args is None:
        return None
    for a in args.named_children:
        if a.type == "function_expression":
            n = a.child_by_field_name("name")
            if n is not None:
                return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")
    return None


def _ts_is_module_level_declarator(decl) -> bool:
    """`const x = …` / `export const x = …` directly in the program body."""
    p = getattr(decl, "parent", None)
    if p is None or p.type not in ("lexical_declaration", "variable_declaration"):
        return False
    gp = getattr(p, "parent", None)
    if gp is not None and gp.type == "export_statement":
        gp = getattr(gp, "parent", None)
    return gp is not None and gp.type == "program"


def _ts_is_wrapped_fn_binding(decl) -> bool:
    """A module-level `const name = <call that wraps a function>`.

    The single predicate shared by `_ts_extract.walk` (which mints the symbol)
    and `_is_named_scope_boundary` (which keeps the module pass from also
    collecting its calls) — they must agree or calls are double-counted.
    Module level only: inside a body, `useMemo(() => x * 2, [x])` is a value,
    and minting a symbol for every hook result would bury real functions.
    """
    if decl is None or decl.type != "variable_declarator":
        return False
    name = decl.child_by_field_name("name")
    value = decl.child_by_field_name("value")
    return (
        name is not None
        and name.type == "identifier"
        and value is not None
        and _ts_is_module_level_declarator(decl)
        and _ts_call_wraps_function(value)
    )


def _ts_is_wrapped_default_export(export_node) -> bool:
    """`export default define.page(function Home() {…})`."""
    if export_node is None or export_node.type != "export_statement":
        return False
    if not any(c.type == "default" for c in export_node.children):
        return False
    return any(
        c.type == "call_expression" and _ts_call_wraps_function(c) for c in export_node.children
    )


def _ts_declaration_anchor(decl):
    """The node a `const` binding's leading comment and `export` attach to.

    `/** @spec:x */ export const foo = () => {}`: the comment is a sibling of
    the `export_statement`, which wraps the `lexical_declaration`, which holds
    the `variable_declarator`, which holds the arrow. Looking for it next to
    the arrow (or the declarator) finds nothing. Returns the declaration for
    the FIRST declarator only — in `const a = …, b = …` the comment above the
    statement documents the statement, not `b`.
    """
    p = getattr(decl, "parent", None)
    if p is None or p.type not in ("lexical_declaration", "variable_declaration"):
        return None
    first = next((c for c in p.named_children if c.type == "variable_declarator"), None)
    if first is None or first.start_byte != decl.start_byte:
        return None
    return p


# `x.get("/p", handler)` / `x.use(mw)` registered at module level. The verbs a
# route annotation can sit on; receivers are not checked because the anchor is
# only minted when the leading comment carries an annotation.
_TS_ROUTE_ANCHOR_VERBS = frozenset({"get", "post", "put", "patch", "delete", "use"})


def _ts_route_anchor_name(stmt, text) -> str | None:
    """`cmsFormRoutes GET /` for a module-level `cmsFormRoutes.get("/", …);`.

    The stable name an annotated call-registered handler gets as a symbol:
    receiver, upper-cased verb, and the path literal when the first argument
    is one (`use(mw)` has none). None for any other statement.
    """
    if stmt.parent is None or stmt.parent.type != "program":
        return None
    call = next((c for c in stmt.named_children if c.type == "call_expression"), None)
    fn = call.child_by_field_name("function") if call is not None else None
    if fn is None or fn.type != "member_expression":
        return None
    prop = fn.child_by_field_name("property")
    verb = text(prop).lower() if prop is not None else ""
    receiver = _ts_leftmost_ident(fn.child_by_field_name("object"), text)
    if verb not in _TS_ROUTE_ANCHOR_VERBS or not receiver:
        return None
    args = call.child_by_field_name("arguments")
    first = next((a for a in args.named_children if a.type != "comment"), None) if args else None
    path = text(first)[1:-1] if first is not None and first.type == "string" else ""
    return f"{receiver} {verb.upper()} {path}".strip()


_OBJ_LABEL_RE = _re_rs.compile(r"^[A-Za-z_$][\w$-]{0,79}$")


def _ts_object_method_label(method_node, src_bytes: bytes) -> str | None:
    """`{ name: "assign_ticket", run(args) {…} }` -> 'assign_ticket'.

    Object-literal methods in a registry array (`TOOLS = [{ name, run() }]`)
    all share one short name, so they all got the same qualified name
    (`mod.run`) and every `who_calls` / `get_symbol_source` on it was a coin
    flip. The object's own `name: "<string>"` property is the deterministic,
    edit-stable disambiguator — it is the key the registry dispatches on.
    No `name` string (or one that is not identifier-like) returns None and the
    method keeps the plain `mod.run` qname.
    """
    obj = getattr(method_node, "parent", None)
    if obj is None or obj.type != "object":
        return None
    for m in obj.named_children:
        if m.type != "pair":
            continue
        key = m.child_by_field_name("key")
        val = m.child_by_field_name("value")
        if key is None or val is None or val.type != "string":
            continue
        k = src_bytes[key.start_byte : key.end_byte].decode("utf-8", errors="replace").strip("\"'")
        if k != "name":
            continue
        label = (
            src_bytes[val.start_byte : val.end_byte]
            .decode("utf-8", errors="replace")
            .strip()
            .strip("\"'`")
        )
        return label if _OBJ_LABEL_RE.match(label) else None
    return None


_JAVA_MAPPING_VERB = {
    "GetMapping": "GET",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "PatchMapping": "PATCH",
    "DeleteMapping": "DELETE",
}


#: Marks a symbol the source never declares (a record component's accessor, a
#: Lombok getter/setter). Stored in `decorators`, so no migration is needed;
#: `find_dead_code` reads it, since such a member is reached by name, by
#: reflection or by a framework, never by a call it could be missing.
JAVA_GENERATED_MARK = "livespec:generated"

_LOMBOK_ACCESS_RE = _re_rs.compile(r"AccessLevel\.(\w+)")


def _java_declared_methods(body) -> set[str]:
    """Names of the methods a class/record/enum body declares itself."""
    names: set[str] = set()
    if body is None:
        return names
    members = list(body.children)
    for c in body.children:
        if c.type == "enum_body_declarations":
            members.extend(c.children)
    for m in members:
        if m.type == "method_declaration":
            n = m.child_by_field_name("name")
            if n is not None:
                names.add(n.text.decode("utf-8", errors="replace"))
    return names


def _java_lombok_annotations(node, src_bytes: bytes) -> dict[str, str | None]:
    """Lombok annotations on a declaration: simple name -> the access level its
    arguments name (`public`, `protected`, `private`, `none`; None = default)."""
    found: dict[str, str | None] = {}
    for c in node.children:
        if c.type != "modifiers":
            continue
        for m in c.children:
            if m.type not in ("annotation", "marker_annotation"):
                continue
            name_node = m.child_by_field_name("name")
            if name_node is None:
                continue
            name = src_bytes[name_node.start_byte : name_node.end_byte].decode("utf-8", "replace")
            name = name.rsplit(".", 1)[-1]
            if name not in ("Getter", "Setter", "Data", "Value"):
                continue
            access = _LOMBOK_ACCESS_RE.search(
                src_bytes[m.start_byte : m.end_byte].decode("utf-8", errors="replace")
            )
            level = access.group(1).lower() if access else None
            found[name] = None if level == "package" else level
    return found


def _java_implicit_members(node, src_bytes: bytes, class_qname: str) -> list[ExtractedSymbol]:
    """Members a Java type has without declaring them.

    * `record Car(String make, int year)`: an accessor method per component
      (`Car.year`, at the component's line) unless the body declares one.
    * Lombok `@Getter` / `@Setter` / `@Data` / `@Value` on the class, or
      `@Getter` / `@Setter` on a field: `getX` / `isX` (a primitive boolean) /
      `setX`. A name the class already declares is skipped, a final field gets
      no setter, `@Value` none at all, and `AccessLevel.NONE` suppresses one.
      `@ToString` / `equals` / `hashCode` / `@Builder` are NOT modelled.
    """

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    body = node.child_by_field_name("body")
    declared = _java_declared_methods(body)
    out: list[ExtractedSymbol] = []

    def add(name: str, signature: str, line: int, visibility: str | None, why: str) -> None:
        if name in declared:
            return
        declared.add(name)
        out.append(
            ExtractedSymbol(
                name=name,
                qualified_name=f"{class_qname}.{name}",
                kind="method",
                signature=signature,
                docstring=None,
                body_hash_seed=f"{JAVA_GENERATED_MARK}:{signature}",
                start_line=line,
                end_line=line,
                parent_qname=class_qname,
                decorators=[f"{JAVA_GENERATED_MARK}:{why}"],
                visibility=visibility,
            )
        )

    if node.type == "record_declaration":
        params = node.child_by_field_name("parameters")
        for p in params.children if params is not None else []:
            if p.type == "formal_parameter":
                n, t = p.child_by_field_name("name"), p.child_by_field_name("type")
            elif p.type == "spread_parameter":
                decl = next((c for c in p.children if c.type == "variable_declarator"), None)
                n = decl.child_by_field_name("name") if decl is not None else None
                t = next((c for c in p.children if c.is_named and c.type != "modifiers"), None)
            else:
                continue
            if n is not None and t is not None:
                suffix = "[]" if p.type == "spread_parameter" else ""
                add(
                    text(n),
                    f"{text(t)}{suffix} {text(n)}()",
                    p.start_point[0] + 1,
                    "public",
                    "record",
                )
        return out

    if body is None or b"lombok" not in src_bytes:
        return out
    class_level = _java_lombok_annotations(node, src_bytes)
    is_value = "Value" in class_level
    members = list(body.children)
    for c in body.children:
        if c.type == "enum_body_declarations":
            members.extend(c.children)
    for f in members:
        if f.type != "field_declaration":
            continue
        mods = next((c for c in f.children if c.type == "modifiers"), None)
        mod_words = {c.type for c in mods.children} if mods is not None else set()
        if "static" in mod_words:
            continue
        own = _java_lombok_annotations(f, src_bytes)
        final = "final" in mod_words or is_value
        type_node = f.child_by_field_name("type")
        primitive_bool = type_node is not None and type_node.type == "boolean_type"
        type_txt = text(type_node) if type_node is not None else "Object"

        def level(kind: str, own=own, final=final) -> tuple[bool, str | None]:
            """(wanted, visibility) of a getter/setter for this field."""
            if kind in own:
                lv = own[kind]
            else:
                owner = next((k for k in (kind, "Data", "Value") if k in class_level), None)
                if owner is None or (kind == "Setter" and (owner == "Value" or is_value)):
                    return False, None
                lv = class_level[owner] if owner == kind else None
            if lv == "none" or (kind == "Setter" and final):
                return False, None
            return True, lv or "public"

        for d in f.children:
            if d.type != "variable_declarator":
                continue
            ident = d.child_by_field_name("name")
            if ident is None or text(ident).startswith("$"):
                continue
            fname = text(ident)
            cap = fname[:1].upper() + fname[1:]
            line = d.start_point[0] + 1
            if primitive_bool:
                bare = fname[2:] if _re_rs.match(r"is[A-Z]", fname) else cap
                getter = fname if _re_rs.match(r"is[A-Z]", fname) else f"is{cap}"
                alts = {getter, f"get{bare[:1].upper()}{bare[1:]}"}
                setter = f"set{bare[:1].upper()}{bare[1:]}"
            else:
                getter, alts, setter = f"get{cap}", {f"get{cap}"}, f"set{cap}"
            want, vis = level("Getter")
            if want and not (alts & declared):
                add(getter, f"{type_txt} {getter}()", line, vis, "lombok")
            want, vis = level("Setter")
            if want:
                add(setter, f"void {setter}({type_txt} {fname})", line, vis, "lombok")
    return out


def _java_string_values(node, text) -> list[str] | None:
    """The literal strings a Java annotation value holds: ``"/x"`` or
    ``{"/x", "/y"}``. None when any part is not a plain literal (a constant,
    a concatenation): a path built from it would be a guess."""
    if node.type == "string_literal":
        raw = text(node)
        return (
            [raw[1:-1]] if len(raw) >= 2 and raw[0] == '"' and not raw.startswith('"""') else None
        )
    if node.type == "element_value_array_initializer":
        out: list[str] = []
        for c in node.children:
            if c.is_named:
                got = _java_string_values(c, text)
                if got is None:
                    return None
                out.extend(got)
        return out
    return None


def _java_request_methods(node, text) -> list[str]:
    """`RequestMethod.GET` / `{RequestMethod.GET, POST}` -> ["GET", ...]."""
    if node.type == "element_value_array_initializer":
        return [m for c in node.children if c.is_named for m in _java_request_methods(c, text)]
    name = text(node).rsplit(".", 1)[-1].strip().upper()
    return [name] if name.isalpha() else []


def _java_mapping_annotation(ann, text) -> tuple[list[str], list[str]] | None:
    """``(paths, request methods)`` of one Spring mapping annotation; paths is
    ``[""]`` when it names none. None when a path is not a plain literal."""
    args = ann.child_by_field_name("arguments")
    paths: list[str] = []
    methods: list[str] = []
    named_path = False
    for c in args.children if args is not None else ():
        if not c.is_named:
            continue
        key, value = "value", c
        if c.type == "element_value_pair":
            k, v = c.child_by_field_name("key"), c.child_by_field_name("value")
            if k is None or v is None:
                continue
            key, value = text(k).strip(), v
        if key in ("value", "path"):
            named_path = True
            got = _java_string_values(value, text)
            if got is None:
                return None
            paths.extend(got)
        elif key == "method":
            methods.extend(_java_request_methods(value, text))
    return (paths if named_path else [""]), methods


def _java_join_route(prefix: str, path: str) -> str:
    joined = "/" + "/".join(p for p in (prefix + "/" + path).split("/") if p)
    return joined


def _java_mapping_routes(node, src_bytes: bytes) -> list[tuple[str | None, str, int]]:
    """Spring mapping annotations on a Java method -> server route triples,
    one per path (``@GetMapping({"/a", "/b"})``) with the enclosing class's
    ``@RequestMapping`` prefix applied. ``@RequestMapping`` on a method names
    its verbs in ``method=`` (none: any, ``None``)."""

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def mappings(decl):
        for child in decl.children:
            if child.type != "modifiers":
                continue
            for mod in child.children:
                if mod.type not in ("annotation", "marker_annotation"):
                    continue
                name = mod.child_by_field_name("name")
                if name is not None:
                    yield text(name).rsplit(".", 1)[-1], mod

    prefixes = [""]
    cls = node.parent
    while cls is not None and cls.type not in _JAVA_CLASS_LIKE:
        cls = cls.parent
    if cls is not None:
        for name, ann in mappings(cls):
            parsed = _java_mapping_annotation(ann, text) if name == "RequestMapping" else None
            if parsed is not None and parsed[0]:
                prefixes = parsed[0]
    out: list[tuple[str | None, str, int]] = []
    for name, ann in mappings(node):
        if name != "RequestMapping" and name not in _JAVA_MAPPING_VERB:
            continue
        parsed = _java_mapping_annotation(ann, text)
        if parsed is None:
            continue
        paths, methods = parsed
        verbs: list[str | None] = (
            [_JAVA_MAPPING_VERB[name]] if name in _JAVA_MAPPING_VERB else (methods or [None])
        )
        for verb in verbs:
            for prefix in prefixes:
                for path in paths:
                    out.append((verb, _java_join_route(prefix, path), ann.start_point[0] + 1))
    return out


def _ts_node_decorators(node, src_bytes: bytes, language: str) -> list[str]:
    """Decorator / annotation names for a tree-sitter declaration node.

    v0.13 P1: fills `ExtractedSymbol.decorators` for non-Python languages
    so framework detection (Angular `@Component`, Spring `@RestController` /
    `@GetMapping`) works through the same `decorators` column the Python
    extractor populates.

    TS/JS/TSX: `decorator` children live on the declaration node itself or
    on a wrapping `export_statement` (`@Component() export class Foo`).
    Java: annotations live inside the `modifiers` child of the declaration
    (`marker_annotation` = `@Override`, `annotation` = `@GetMapping("/x")`).

    Returned in source order, dotted form without `@`, call arguments
    stripped: `@Component({...})` -> `Component`, `@app.get('/x')` ->
    `app.get`, `@org.junit.Test` -> `org.junit.Test`.
    """

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    out: list[str] = []
    if language in ("javascript", "typescript", "tsx"):
        dec_nodes = [c for c in node.children if c.type == "decorator"]
        # Method/field decorators are PRECEDING SIBLINGS of the member node
        # inside class_body, not children — walk the contiguous run.
        preceding = []
        prev = node.prev_sibling
        while prev is not None and prev.type == "decorator":
            preceding.append(prev)
            prev = prev.prev_sibling
        dec_nodes = list(reversed(preceding)) + dec_nodes
        parent = getattr(node, "parent", None)
        if parent is not None and parent.type == "export_statement":
            dec_nodes = [c for c in parent.children if c.type == "decorator"] + dec_nodes
        for d in dec_nodes:
            target = None
            for c in d.children:  # first non-'@' payload child
                if c.type in ("identifier", "member_expression", "call_expression"):
                    target = c
                    break
            if target is None:
                continue
            if target.type == "call_expression":
                fn = target.child_by_field_name("function")
                if fn is not None:
                    out.append(text(fn))
            else:
                out.append(text(target))
    elif language == "java":
        for c in node.children:
            if c.type != "modifiers":
                continue
            for m in c.children:
                if m.type in ("annotation", "marker_annotation"):
                    name = m.child_by_field_name("name")
                    if name is not None:
                        out.append(text(name))
    return out


def _ts_leading_doc_comment(node, src_bytes: bytes, language: str) -> str | None:
    """Return the JSDoc / leading doc-comment text immediately preceding `node`.

    Tree-sitter exposes comments as sibling nodes of declarations. For
    `export ...` and `export default ...`, we walk up so the comment is
    found relative to the wrapping export statement (where it actually
    sits). Supports JS/TS JSDoc (`/** ... */`), Rust outer-doc lines
    (`/// ...`), and runs of `//` line comments. The returned text is
    raw (delimiters stripped, leading `*` / `/` markers trimmed) so the
    `@spec:` annotation matcher can scan it as if it were a Python
    docstring.
    """
    # Walk up through wrapping export statements so we can see the
    # comment that sits above `export function foo()`.
    cur = node
    parent = getattr(cur, "parent", None)
    while parent is not None and parent.type in (
        "export_statement",
        "export_default_declaration",
    ):
        cur = parent
        parent = getattr(cur, "parent", None)
    if parent is None:
        return None

    # Find the immediate previous sibling by index.
    prev_idx = -1
    for i, c in enumerate(parent.children):
        if c.start_byte == cur.start_byte and c.end_byte == cur.end_byte:
            prev_idx = i - 1
            break
    if prev_idx < 0:
        return None

    # Collect a contiguous run of comment siblings (handles `//` blocks
    # and `///` Rust doc comments). Each comment is stripped according
    # to its own delimiter style BEFORE joining so a `/** ... */` block
    # adjacent to `// ...` line comments still has its `@spec:` tag at
    # column 0 of its joined line — otherwise the leading `/**` of the
    # block leaks into the joined text and defeats the matcher's
    # line-start anchor.
    cleaned: list[str] = []
    idx = prev_idx
    while idx >= 0:
        sib = parent.children[idx]
        if "comment" not in sib.type:
            break
        raw = src_bytes[sib.start_byte : sib.end_byte].decode("utf-8", errors="replace")
        piece = _strip_doc_comment(raw).strip()
        # Skip pure ASCII separator lines (`// ---`, `// ===`, `// ***`)
        # so they don't end up as `docstring_lead`. They carry no signal
        # and only crowd out the JSDoc block sitting underneath.
        if piece and not _is_separator_only(piece):
            cleaned.append(piece)
        idx -= 1
    if not cleaned:
        return None
    cleaned.reverse()
    return "\n".join(cleaned).strip() or None


_BANNER_RE = __import__("re").compile(r"^[-=*#_~]{2,}.+?[-=*#_~]{2,}$")


def _is_separator_only(text: str) -> bool:
    """True if every non-empty line is either:

    - pure ASCII separator punctuation (e.g. `---`, `===`, `***`,
      `###`), or
    - a banner with internal text wrapped in ≥2 separator chars on each
      side (e.g. `--- Token Management ---`,
      `============= Tool Execution Dispatcher =============`).

    These show up as section headers above declarations and must not be
    treated as the declaration's docstring — they would otherwise win
    `docstring_lead` over the meaningful JSDoc that follows.
    """
    sep_chars = set("-=*#_~ \t")
    saw_line = False
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        saw_line = True
        if all(ch in sep_chars for ch in s):
            continue
        if _BANNER_RE.match(s):
            continue
        return False
    return saw_line


def _strip_doc_comment(raw: str) -> str:
    """Strip JSDoc/`//`/`///` syntax to leave the inner text. Conservative:
    if the comment isn't a recognised doc form, return it unchanged so
    inline `@spec:` tags inside ordinary `//` comments still match."""
    s = raw.strip()
    # JSDoc / block comment
    if s.startswith("/*"):
        if s.endswith("*/"):
            s = s[:-2]
        s = s.lstrip("/*").rstrip()
        lines = []
        for line in s.splitlines():
            stripped = line.strip()
            if stripped.startswith("*"):
                stripped = stripped[1:].lstrip()
            lines.append(stripped)
        return "\n".join(lines).strip()
    # Run of `//` or `///` line comments
    out_lines = []
    for line in s.splitlines():
        stripped = line.strip()
        if stripped.startswith("///"):
            stripped = stripped[3:].lstrip()
        elif stripped.startswith("//"):
            stripped = stripped[2:].lstrip()
        out_lines.append(stripped)
    return "\n".join(out_lines).strip()


def _ts_extract(
    source: str,
    language: str,
    module_name: str,
    current_dir: tuple[str, ...] = (),
) -> ExtractResult:
    out = ExtractResult()
    try:
        parser = get_parser(language)
    except GrammarUnavailableError as e:
        # Never silently return zero symbols: the caller persists what we
        # return, and an empty result for an unread file is indistinguishable
        # from a genuinely empty one until the whole repo reads as dead code.
        out.grammar_missing = language
        out.grammar_error = getattr(e, "error", None) or str(e)
        out.parse_error = True
        return out
    src_bytes = source.encode("utf-8", errors="replace")
    tree = parser.parse(src_bytes)

    http_wrappers: frozenset[str] = frozenset()
    if language in ("javascript", "typescript", "tsx"):
        out.imports.update(
            _ts_collect_imports(tree.root_node, src_bytes, current_dir, out.import_aliases)
        )
        http_wrappers = _ts_find_http_wrappers(tree.root_node, src_bytes)
    elif language == "go":
        out.imports.update(_go_collect_imports(tree.root_node, src_bytes))
    elif language == "ruby":
        out.imports.update(_rb_collect_imports(tree.root_node, src_bytes, current_dir))
    elif language == "php":
        out.imports.update(_php_collect_imports(tree.root_node, src_bytes))
    elif language == "rust":
        out.imports.update(_rs_collect_imports(tree.root_node, src_bytes))

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    # Inheritance + type-position refs (TypeScript/TSX and Java only).
    type_refs: _TypeRefCollector | None = None
    if language in ("typescript", "tsx"):
        type_refs = _TypeRefCollector(src_bytes, out, language, out.imports)
    elif language == "java":
        type_refs = _TypeRefCollector(
            src_bytes, out, language, _java_collect_imports(tree.root_node, src_bytes)
        )

    # Schema declarations. TS interfaces and object type aliases are resolved
    # after the walk (an interface may extend one declared below it); Zod
    # schemas as they are met (`.extend` needs a const declared above it).
    is_ts = language in ("typescript", "tsx")
    zod_receivers: frozenset[str] = frozenset()
    if language in ("javascript", "typescript", "tsx"):
        zod_receivers = frozenset(
            {"z", *(k for k, v in out.imports.items() if v == "zod" or v.startswith("zod/"))}
        )
    ts_enum_names = _ts_enum_names(tree.root_node, text) if is_ts else frozenset()
    # (qname, name, declaration node, body node, flavor)
    ts_schema_decls: list[tuple[str, str, object, object, str]] = []
    zod_schemas: dict[str, list[ExtractedField]] = {}

    def zod_decl(declarator, value):
        name = declarator.child_by_field_name("name")
        if not zod_receivers or name is None or name.type != "identifier":
            return None
        if not _ts_is_module_level_declarator(declarator):
            return None
        return _zod_object_decl(value, text, zod_receivers, zod_schemas)

    def record_zod(name: str, qname: str, decl) -> None:
        base, obj = decl
        inherited = zod_schemas.get(base, []) if base else []
        fields = _zod_object_fields(obj, text, zod_receivers, inherited)
        zod_schemas[name] = fields
        out.schemas.append(ExtractedSchema(src_qname=qname, flavor="zod", fields=fields))

    def find_name(n) -> str | None:
        # Try common child field names
        for field_name in ("name", "identifier"):
            child = n.child_by_field_name(field_name) if hasattr(n, "child_by_field_name") else None
            if child is not None:
                return text(child)
        # Fallback: first identifier child
        for c in n.children:
            if c.type in ("identifier", "name", "field_identifier", "type_identifier"):
                return text(c)
        return None

    def emit_symbol(
        node,
        name: str,
        parent_qname: str | None,
        kind: str,
        qname_sep: str = ".",
        *,
        decl_node=None,
        doc_node=None,
        qname: str | None = None,
        wrapper_call: bool = False,
    ) -> str:
        """`decl_node`: the declaration a binding's `export` attaches to (for
        visibility); `doc_node`: where its leading comment sits (None = the
        node itself). Both only differ from `node` for `const x = <fn>`, whose
        span and body hash stay the function's own."""
        if qname is None:
            qname = f"{parent_qname}{qname_sep}{name}" if parent_qname else f"{module_name}.{name}"
        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        signature = text(node).splitlines()[0][:300] if node.start_byte != node.end_byte else None
        docstring = _ts_leading_doc_comment(doc_node or node, src_bytes, language)
        out.symbols.append(
            ExtractedSymbol(
                name=name,
                qualified_name=qname,
                kind=kind,
                signature=signature,
                docstring=docstring,
                body_hash_seed=_normalize_ts_body(
                    node, src_bytes, drop_trailing_commas=wrapper_call
                ),
                start_line=start_line,
                end_line=end_line,
                parent_qname=parent_qname,
                visibility=_extract_visibility(decl_node or node, src_bytes, language),
                decorators=_ts_node_decorators(node, src_bytes, language),
            )
        )
        if language == "java" and kind in ("method", "function"):
            for method, path, line in _java_mapping_routes(node, src_bytes):
                out.routes.append(
                    ExtractedRoute(
                        src_qname=qname,
                        role="server",
                        method=method,
                        path=path,
                        line=line,
                    )
                )
        return qname

    def impl_target_name(impl_node) -> str | None:
        """For Rust `impl Type` or `impl Trait for Type`, return Type."""
        # tree-sitter-rust exposes a `type` field for the implementee
        child = (
            impl_node.child_by_field_name("type")
            if hasattr(impl_node, "child_by_field_name")
            else None
        )
        if child is not None:
            return text(child).split("<")[0].strip()
        # Fallback: first type_identifier
        for c in impl_node.children:
            if c.type in ("type_identifier", "scoped_type_identifier", "generic_type"):
                return text(c).split("<")[0].strip()
        return None

    def is_annotated(doc_node) -> bool:
        doc = _ts_leading_doc_comment(doc_node, src_bytes, language)
        return doc is not None and ANNOTATION_HEAD_RE.search(doc) is not None

    def walk(node, parent_qname: str | None):
        # ----- Rust impl/trait: methods become Type::method -----
        if node.type == "impl_item":
            type_name = impl_target_name(node)
            if type_name:
                impl_qname = (
                    f"{parent_qname}.{type_name}" if parent_qname else f"{module_name}.{type_name}"
                )
                # Emit the impl as a class-like aggregator if not already present
                emit_symbol(node, type_name, parent_qname, "class")
                # Walk children with Type qname as parent and Rust :: separator
                for c in node.children:
                    walk_rust_method(c, impl_qname)
                return
        if node.type == "trait_item":
            name = find_name(node)
            if name:
                trait_qname = emit_symbol(node, name, parent_qname, "interface")
                for c in node.children:
                    walk_rust_method(c, trait_qname)
                return

        # ----- Anonymous functions assigned to a binding -----
        # `const foo = () => {}` -> variable_declarator { name: foo, value: arrow_function }
        if node.type == "variable_declarator":
            value = (
                node.child_by_field_name("value") if hasattr(node, "child_by_field_name") else None
            )
            if value is not None and value.type in _ANONYMOUS_FN_TYPES:
                name = find_name(node)
                if name:
                    decl = getattr(node, "parent", None)
                    qname = emit_symbol(
                        value,
                        name,
                        parent_qname,
                        "function",
                        decl_node=decl,
                        doc_node=_ts_declaration_anchor(node) or node,
                    )
                    _ts_collect_calls(value, qname, src_bytes, out, http_wrappers, type_refs)
                    return  # do not double-walk
            # `export const session = define.middleware(async (ctx) => {…})`
            # / `export const handler = define.handlers({ GET() {…} })`: the
            # binding is the function the framework calls, so it gets a
            # function symbol named after the binding, spanning the call.
            # Its children are walked at the SAME parent, so a `GET() {}`
            # method inside keeps the `mod.GET` qname it has in Fresh 1's
            # plain `handler = { GET() {} }` object; calls in the inline
            # callbacks (which get no symbol of their own) now belong to the
            # binding instead of the module pseudo-symbol.
            if language in ("javascript", "typescript", "tsx") and _ts_is_wrapped_fn_binding(node):
                name = find_name(node)
                if name:
                    qname = emit_symbol(
                        value,
                        name,
                        parent_qname,
                        "function",
                        decl_node=getattr(node, "parent", None),
                        doc_node=_ts_declaration_anchor(node) or node,
                        wrapper_call=True,
                    )
                    _ts_collect_calls(value, qname, src_bytes, out, http_wrappers, type_refs)
                    # A Zod object holding a callback (`.refine(v => …)`,
                    # `.transform(…)`) is already this function symbol, which
                    # owns its calls; its fields hang off it rather than off
                    # a second symbol with the same name.
                    decl = zod_decl(node, value)
                    if decl is not None:
                        record_zod(name, qname, decl)
                    for c in value.children:
                        walk(c, parent_qname)
                    return
            # `export const User = z.object({...})`: a `variable` symbol named
            # after the binding, carrying the schema. No _ts_collect_calls: the
            # module pass keeps the z.string()/… calls it always attributed.
            decl = zod_decl(node, value) if value is not None else None
            if decl is not None:
                name = text(node.child_by_field_name("name"))
                qname = emit_symbol(
                    node,
                    name,
                    parent_qname,
                    "variable",
                    decl_node=getattr(node, "parent", None),
                    doc_node=_ts_declaration_anchor(node) or node,
                )
                record_zod(name, qname, decl)
            elif is_annotated(_ts_declaration_anchor(node) or node) and (
                _ts_is_module_level_declarator(node)
                and (name_node := node.child_by_field_name("name")) is not None
                and name_node.type == "identifier"
            ):
                # `/** @spec:x */ export const routes = new Hono();`: a spec
                # needs a symbol to link to, and the const is the thing the
                # comment documents. Only annotated ones get it — a symbol per
                # const would bury the real functions (see the note below).
                emit_symbol(
                    node,
                    text(name_node),
                    parent_qname,
                    "variable",
                    decl_node=getattr(node, "parent", None),
                    doc_node=_ts_declaration_anchor(node) or node,
                )
            # otherwise let normal recursion continue

        # `/** @spec:x */ router.get("/", async (c) => {…});` — the handler is
        # an anonymous callback, so the statement itself is what a spec links
        # to. Calls inside stay with the module pass (no scope boundary).
        if (
            language in ("javascript", "typescript", "tsx")
            and node.type == "expression_statement"
            and is_annotated(node)
            and (route_name := _ts_route_anchor_name(node, text)) is not None
        ):
            emit_symbol(node, route_name, parent_qname, "variable")

        # Object-literal arrow properties (`{ handler: async (c) => {...} }`)
        # deliberately do NOT get their own symbol. Minting one per property
        # key is catastrophic on real code: test mock DBs are object literals
        # of Prisma-verb properties, so it minted 543 symbols named `create` /
        # `findFirst` / `findUnique`, and _resolve_refs then fanned every
        # unqualified `db.x.findFirst()` out to all of them at weight 0.5 —
        # 39,752 junk edges on a 321-file repo, 1.1% precision on the sampled
        # symbol, 114 colliding qnames, and `get_project_overview`'s top hub
        # inverted from getDb to a mock property. Their calls are still
        # collected: the enclosing named symbol owns them, or the module pass
        # below does. `{ async handler(c) {...} }` is a `method_definition`
        # and is caught by the standard def-node branch, which is correct —
        # that one is a real named method, not an anonymous literal.

        # ----- export default <fn> -----
        # `export default async (ctx) => {}` / `export default function() {}`
        # have no binding name. Mint one from the module basename so
        # `import liveness from './controllers/liveness'` can resolve.
        # Named `export default function foo()` keeps `foo`.
        if (
            language in ("javascript", "typescript", "tsx")
            and node.type == "export_statement"
            and any(c.type == "default" for c in node.children)
        ):
            value = next(
                (
                    c
                    for c in node.children
                    if c.type in _ANONYMOUS_FN_TYPES
                    or c.type
                    in ("function_declaration", "function_expression", "class_declaration")
                ),
                None,
            )
            if value is not None:
                name = find_name(value)
                if not name:
                    name = module_name.rsplit(".", 1)[-1] or "default"
                kind = "class" if "class" in value.type else "function"
                qname = emit_symbol(value, name, parent_qname, kind)
                _ts_collect_calls(value, qname, src_bytes, out, http_wrappers, type_refs)
                for c in value.children:
                    walk(c, qname)
                return
            # `export default define.page(function Register() {…})` (Fresh 2
            # pages): named after the inner function, else the module basename.
            if _ts_is_wrapped_default_export(node):
                call = next(
                    c
                    for c in node.children
                    if c.type == "call_expression" and _ts_call_wraps_function(c)
                )
                name = _ts_first_named_fn_arg(call, src_bytes) or (
                    module_name.rsplit(".", 1)[-1] or "default"
                )
                qname = emit_symbol(
                    call, name, parent_qname, "function", doc_node=node, wrapper_call=True
                )
                _ts_collect_calls(call, qname, src_bytes, out, http_wrappers, type_refs)
                for c in call.children:
                    walk(c, parent_qname)
                return

        # `type User = { id: number }`: a `type_alias` symbol with a schema.
        # Every other alias (`type Id = string | Foo`) is a `type_alias` symbol
        # too, without one, so an import or a type use has something to point at.
        if is_ts and node.type == "type_alias_declaration":
            value = node.child_by_field_name("value")
            name = find_name(node)
            if name and value is not None:
                qname = emit_symbol(node, name, parent_qname, "type_alias")
                if value.type == "object_type":
                    ts_schema_decls.append((qname, name, node, value, "ts_type"))
                # No calls live in a type, but the types it names do.
                _ts_collect_calls(node, qname, src_bytes, out, http_wrappers, type_refs)
                return

        # ----- Standard def nodes -----
        if node.type in _DEF_NODE_TYPES:
            name = find_name(node)
            if name:
                if (
                    "class" in node.type
                    or "interface" in node.type
                    or node.type
                    in (
                        "struct_item",
                        "enum_item",
                        "type_spec",
                        "enum_declaration",
                        "annotation_type_declaration",
                        "record_declaration",
                    )
                ):
                    kind = "class"
                elif "method" in node.type:
                    kind = "method"
                else:
                    kind = "function"
                override = None
                if node.type == "method_definition" and language in (
                    "javascript",
                    "typescript",
                    "tsx",
                ):
                    label = _ts_object_method_label(node, src_bytes)
                    if label:
                        base = parent_qname or module_name
                        override = f"{base}.{label}.{name}"
                qname = emit_symbol(node, name, parent_qname, kind, qname=override)
                if language == "java" and kind == "class":
                    out.symbols.extend(_java_implicit_members(node, src_bytes, qname))
                if is_ts and node.type == "interface_declaration":
                    body = node.child_by_field_name("body")
                    if body is not None:
                        ts_schema_decls.append((qname, name, node, body, "ts_interface"))
                _ts_collect_calls(node, qname, src_bytes, out, http_wrappers, type_refs)
                for c in node.children:
                    walk(c, qname)
                return
        for c in node.children:
            walk(c, parent_qname)

    def walk_rust_method(node, parent_qname: str):
        """Walk a Rust impl/trait body. function_item children become methods
        with `::` separator. Recurse so nested types are also captured."""
        if node.type == "function_item":
            name = find_name(node)
            if name:
                qname = emit_symbol(node, name, parent_qname, "method", qname_sep="::")
                _ts_collect_calls(node, qname, src_bytes, out, http_wrappers, type_refs)
                return
        for c in node.children:
            walk_rust_method(c, parent_qname)

    walk(tree.root_node, None)

    if ts_schema_decls:
        by_name = {name: (node, body) for _, name, node, body, _ in ts_schema_decls}
        resolved: dict[str, list[ExtractedField]] = {}

        def ts_fields(node, body, seen: frozenset[str]) -> list[ExtractedField]:
            inherited: list[ExtractedField] = []
            for base in _ts_extends_names(node, text):
                if base in by_name and base not in seen:
                    inherited.extend(resolve(base, seen | {base}))
            return _ts_object_fields(body, text, ts_enum_names, inherited)

        def resolve(name: str, seen: frozenset[str]) -> list[ExtractedField]:
            if name not in resolved:
                resolved[name] = ts_fields(*by_name[name], seen)
            return resolved[name]

        for qname, name, node, body, flavor in ts_schema_decls:
            fields = ts_fields(node, body, frozenset({name}))
            out.schemas.append(ExtractedSchema(src_qname=qname, flavor=flavor, fields=fields))

    # Bug #7/#8 fix: calls issued directly at module top level — never inside
    # any named function/class — have no enclosing symbol to attribute to.
    # The canonical case is a Hono/Express/Fastify route registered with an
    # inline anonymous handler: `app.post("/", async (c) => { await svc(...) })`.
    # `walk()` above only calls `_ts_collect_calls` when it finds a NAMED def
    # (or a name-bound anonymous function/property); nothing ever walked the
    # module-level statement list itself, so those call sites were silently
    # dropped rather than attributed anywhere. Emit a per-file pseudo-symbol
    # and run one more collection pass over the whole tree, reusing the same
    # "stop at a named scope boundary" logic so calls already attributed to a
    # real named symbol are never double-counted.
    if language in ("javascript", "typescript", "tsx"):
        module_qname = module_name
        out.symbols.append(
            ExtractedSymbol(
                name="__module__",
                qualified_name=module_qname,
                kind="module",
                signature=None,
                docstring=None,
                body_hash_seed="module",
                start_line=1,
                end_line=(source.count("\n") + 1),
                parent_qname=None,
            )
        )
        _ts_collect_calls(tree.root_node, module_qname, src_bytes, out, http_wrappers, type_refs)

    return out


# v0.13 P3: method names that take a callable and invoke it later (HTTP
# routers like Hono/Express, event emitters, plugin registries). Lowercase;
# compared against the call's last dotted segment. Kept tight — `add`/`set`/
# `push` are too generic.
_TS_CALLBACK_REG_VERBS = frozenset(
    {
        # HTTP verb routing (Hono, Express, Fastify, ...)
        "get",
        "post",
        "put",
        "delete",
        "patch",
        "options",
        "all",
        "route",
        # middleware / event registration
        "use",
        "on",
        "once",
        "subscribe",
        "register",
        "connect",
        "addeventlistener",
        "addlistener",
    }
)

# HTTP verbs that map a path string to a handler (subset of the above used
# for route extraction — `use`/`on` handled separately).
_HONO_ROUTE_VERBS = frozenset(
    {
        "get",
        "post",
        "put",
        "delete",
        "patch",
        "options",
        "all",
    }
)


def ts_registered_callback_names(source: str, language: str) -> frozenset[str]:
    """Identifier names passed as args to registration-style calls, at ANY
    nesting level including module top-level.

    v0.13 P3: the extract-time `callback_arg` refs only cover calls inside
    symbol bodies — the canonical Hono/Express pattern registers handlers at
    module level (`app.get('/users', listUsers)`), which no symbol owns.
    `find_dead_code` unions this set the same way the Python side uses
    `_runtime_registered_names`. Parse failures return empty.
    """
    try:
        parser = get_parser(language)
    except GrammarUnavailableError:
        # Best-effort enrichment over a file the main extractor already
        # handled; if the grammar is gone, `_ts_extract` already flagged it on
        # the index run and the payload said so. Returning empty here only
        # widens dead-code candidates, it never records anything.
        return frozenset()
    src_bytes = source.encode("utf-8", errors="replace")
    try:
        tree = parser.parse(src_bytes)
    except Exception:
        return frozenset()

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    out: set[str] = set()

    def walk(node) -> None:
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            prop = None
            if fn is not None and fn.type == "member_expression":
                prop = fn.child_by_field_name("property")
            if prop is not None and text(prop).lower() in _TS_CALLBACK_REG_VERBS:
                args_node = node.child_by_field_name("arguments")
                if args_node is not None:
                    for a in args_node.children:
                        if a.type == "identifier":
                            name = text(a)
                            if name:
                                out.add(name)
        for c in node.children:
            walk(c)

    walk(tree.root_node)
    return frozenset(out)


# Receivers that look like HTTP apps/routers — used to ignore axios/cache/headers
# `.get("…")` false positives when scanning call-style routes (Hono + Express).
_HTTP_ROUTE_RECEIVERS = frozenset(
    {
        "app",
        "router",
        "server",
        "api",
        "route",
        "routes",
        "web",
        "http",
    }
)


def _is_http_route_receiver(name: str | None) -> bool:
    """True for ``app`` / ``router`` / ``hotelRouter`` / ``apiApp``, not ``axios``."""
    if not name:
        return False
    n = name.lower()
    if n in _HTTP_ROUTE_RECEIVERS:
        return True
    return n.endswith(("router", "app", "server", "routes"))


def _route_handler_binding(node, text) -> tuple[str | None, str | None]:
    """Return ``(symbol_name, import_local)`` for a route-handler AST node.

    Patterns (Express / Hono):
    - ``listHotels`` → ``listHotels``
    - ``healthController.check`` → ``check`` (member property)
    - ``wrap(liveness)`` / ``asyncHandler(fn)`` → first identifiable arg
    - ``wrap(ctrl.check)`` → ``check``
    Anonymous arrows / bare objects → ``None``.

    ``import_local`` is the binding to look up in the file's import map
    (``healthController`` for ``healthController.check``, ``liveness`` for
    ``wrap(liveness)``). ``symbol_name`` is what to find inside that module
    (``check`` / ``liveness``).
    """
    if node is None:
        return None, None
    if node.type == "identifier":
        name = text(node).strip() or None
        return name, name
    if node.type == "member_expression":
        prop = node.child_by_field_name("property")
        obj = node.child_by_field_name("object")
        sym = text(prop).strip() if prop is not None else None
        # Prefer the leftmost identifier as the import binding
        # (``healthController.check`` → healthController).
        binding = None
        if obj is not None:
            if obj.type == "identifier":
                binding = text(obj).strip() or None
            else:
                binding = _ts_leftmost_ident(obj, text)
        return sym, binding or sym
    if node.type == "call_expression":
        args_node = node.child_by_field_name("arguments")
        args = [
            a
            for a in (args_node.children if args_node is not None else [])
            if a.type not in ("(", ")", ",", "comment")
        ]
        for a in args:
            sym, binding = _route_handler_binding(a, text)
            if sym:
                return sym, binding
        fn = node.child_by_field_name("function")
        if fn is not None and fn.type == "identifier":
            name = text(fn).strip() or None
            return name, name
        if fn is not None and fn.type == "member_expression":
            return _route_handler_binding(fn, text)
    return None, None


def scan_hono_routes(source: str, language: str) -> list[dict]:
    """Route registrations in a Hono/Express-style app file.

    v0.13 P3: returns ``[{method, path, handler_name, handler_import, line}]``
    for ``app.get('/users', handler)`` / ``app.on('PURGE', '/cache', h)`` /
    ``app.route('/api', subApp)`` call patterns. ``use`` is middleware, not
    a route — skipped. The caller pre-filters files (source must mention
    'hono' or 'express') and resolves handler names to symbols.

    Unreleased: only counts calls whose receiver looks like an HTTP app
    (``app`` / ``router`` / ``*Router`` / …). Drops ``axios.get`` /
    ``cache.get`` / ``headers.get`` false positives. Handler names also
    resolve ``obj.method`` and ``wrap(fn)`` (not only bare identifiers).
    ``handler_import`` is the local binding used to consult the file's
    import map (``healthController`` for ``healthController.check``).
    """
    try:
        parser = get_parser(language)
    except GrammarUnavailableError:
        return []
    src_bytes = source.encode("utf-8", errors="replace")
    try:
        tree = parser.parse(src_bytes)
    except Exception:
        return []

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def str_arg(n) -> str | None:
        if n.type in ("string", "template_string"):
            raw = text(n)
            return raw[1:-1] if len(raw) >= 2 else raw
        return None

    routes: list[dict] = []

    def walk(node) -> None:
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            prop = None
            obj = None
            if fn is not None and fn.type == "member_expression":
                prop = fn.child_by_field_name("property")
                obj = fn.child_by_field_name("object")
            if prop is not None:
                pname = text(prop).lower()
                receiver = _ts_leftmost_ident(obj, text) if obj is not None else None
                if not _is_http_route_receiver(receiver):
                    for c in node.children:
                        walk(c)
                    return
                args_node = node.child_by_field_name("arguments")
                args = [
                    a
                    for a in (args_node.children if args_node is not None else [])
                    if a.type not in ("(", ")", ",", "comment")
                ]
                handler = None
                handler_import = None
                for a in reversed(args):
                    sym, binding = _route_handler_binding(a, text)
                    if sym:
                        handler = sym
                        handler_import = binding
                        break
                line = node.start_point[0] + 1
                if pname in _HONO_ROUTE_VERBS and args and str_arg(args[0]) is not None:
                    routes.append(
                        {
                            "method": pname.upper(),
                            "path": str_arg(args[0]),
                            "handler_name": handler,
                            "handler_import": handler_import,
                            "line": line,
                        }
                    )
                elif pname == "on" and len(args) >= 2 and str_arg(args[1]) is not None:
                    routes.append(
                        {
                            "method": (str_arg(args[0]) or "ON").upper(),
                            "path": str_arg(args[1]),
                            "handler_name": handler,
                            "handler_import": handler_import,
                            "line": line,
                        }
                    )
                elif pname == "route" and args and str_arg(args[0]) is not None:
                    routes.append(
                        {
                            "method": "ROUTE",
                            "path": str_arg(args[0]),
                            "handler_name": handler,
                            "handler_import": handler_import,
                            "line": line,
                        }
                    )
        for c in node.children:
            walk(c)

    walk(tree.root_node)
    return routes


_GO_HTTP_ROUTE_VERBS = frozenset(
    {
        "get",
        "post",
        "put",
        "delete",
        "patch",
        "head",
        "options",
        "any",
        "handlefunc",
        "handle",
        "method",
    }
)

_GO_HTTP_RECEIVERS = frozenset(
    {
        "r",
        "router",
        "mux",
        "e",
        "engine",
        "app",
        "api",
        "http",
        "group",
        "g",
    }
)


def _is_go_http_route_receiver(name: str | None) -> bool:
    if not name:
        return False
    n = name.lower()
    if n in _GO_HTTP_RECEIVERS:
        return True
    return n.endswith(("router", "mux", "engine", "group", "server"))


def scan_go_routes(source: str) -> list[dict]:
    """Call-style HTTP routes in a Go file (gin / echo / chi / net/http).

    Returns ``[{method, path, handler_name, line, framework}]`` for patterns
    like ``r.GET("/x", Hello)``, ``http.HandleFunc("/x", Hello)``,
    ``mux.HandleFunc("/y", Hello)``, ``r.Method("PUT", "/z", h)``.

    Tree-sitter Go uses ``selector_expression`` + ``interpreted_string_literal``
    (not TS ``member_expression`` / ``string``). Pre-filter callers by import
    markers so non-HTTP ``.GET`` noise stays rare.
    """
    try:
        parser = get_parser("go")
    except GrammarUnavailableError:
        return []
    src_bytes = source.encode("utf-8", errors="replace")
    try:
        tree = parser.parse(src_bytes)
    except Exception:
        return []

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def str_arg(n) -> str | None:
        if n is None:
            return None
        if n.type == "interpreted_string_literal":
            raw = text(n)
            return raw[1:-1] if len(raw) >= 2 else raw
        if n.type == "raw_string_literal":
            raw = text(n)
            # `path` or ``path``
            if len(raw) >= 2 and raw[0] == "`":
                return raw[1:-1]
        return None

    def infer_fw(receiver: str | None, pname: str) -> str:
        recv = (receiver or "").lower()
        if pname in ("handlefunc", "handle") or recv in ("http", "mux"):
            return "nethttp"
        src_l = source.lower()
        if "gin-gonic/gin" in src_l or "github.com/gin-gonic" in src_l:
            return "gin"
        if "labstack/echo" in src_l:
            return "echo"
        if "go-chi/chi" in src_l:
            return "chi"
        return "nethttp"

    routes: list[dict] = []

    def walk(node) -> None:
        if node.type == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None and fn.type == "selector_expression":
                prop = fn.child_by_field_name("field")
                obj = fn.child_by_field_name("operand")
                if prop is not None:
                    pname = text(prop).lower()
                    receiver = None
                    if obj is not None and obj.type == "identifier":
                        receiver = text(obj).strip() or None
                    elif obj is not None and obj.type == "selector_expression":
                        # package.symbol — treat leftmost as receiver package
                        left = obj.child_by_field_name("operand")
                        if left is not None and left.type == "identifier":
                            receiver = text(left).strip() or None
                    if pname in _GO_HTTP_ROUTE_VERBS and _is_go_http_route_receiver(receiver):
                        args_node = node.child_by_field_name("arguments")
                        args = [
                            a
                            for a in (args_node.children if args_node is not None else [])
                            if a.type not in ("(", ")", ",", "comment")
                        ]
                        line = node.start_point[0] + 1
                        handler = None
                        for a in reversed(args):
                            if a.type == "identifier":
                                handler = text(a).strip() or None
                                break
                            if a.type == "selector_expression":
                                field = a.child_by_field_name("field")
                                if field is not None:
                                    handler = text(field).strip() or None
                                    break
                        method = None
                        path = None
                        if pname == "method" and len(args) >= 2:
                            method = (str_arg(args[0]) or "METHOD").upper()
                            path = str_arg(args[1])
                        elif pname in ("handlefunc", "handle") and args:
                            method = "*"
                            path = str_arg(args[0])
                        elif args:
                            method = "ANY" if pname == "any" else pname.upper()
                            path = str_arg(args[0])
                        if path is not None and method is not None:
                            routes.append(
                                {
                                    "method": method,
                                    "path": path,
                                    "handler_name": handler,
                                    "line": line,
                                    "framework": infer_fw(receiver, pname),
                                }
                            )
        for c in node.children:
            walk(c)

    walk(tree.root_node)
    return routes


def _ts_leftmost_ident(node, text) -> str | None:
    """Walk a member/call chain down to its base identifier for import scoping.

    `promise.then(h).catch` → object `promise.then(h)` (call) → function
    `promise.then` (member) → object `promise` (identifier) ⇒ 'promise'.
    """
    cur = node
    for _ in range(64):  # guard against pathological nesting
        if cur is None:
            return None
        if cur.type in ("identifier", "shorthand_property_identifier", "type_identifier"):
            return text(cur).strip() or None
        nxt = None
        if hasattr(cur, "child_by_field_name"):
            nxt = cur.child_by_field_name("object") or cur.child_by_field_name("function")
        if nxt is None:
            nxt = cur.children[0] if getattr(cur, "children", None) else None
        cur = nxt
    return None


# tree-sitter node types of a literal value across the grammars livespec reads.
# A call whose receiver is one of these (`"a".concat()`, `[1, 2].map()`,
# `"x".to_string()`, `"s".upcase`) is a method of a builtin type: no project
# symbol is its target, whatever its name.
_TS_LITERAL_RECEIVER_TYPES = frozenset(
    {
        "string",
        "template_string",
        "array",
        "object",
        "number",
        "regex",
        "true",
        "false",
        "null",
        "string_literal",
        "raw_string_literal",
        "interpreted_string_literal",
        "character_literal",
        "char_literal",
        "integer",
        "float",
        "integer_literal",
        "float_literal",
        "array_expression",
        "hash",
        "simple_symbol",
    }
)


def _ts_receiver_is_literal(call_node) -> bool:
    """True when the immediate receiver of a member call is a literal value."""
    if not hasattr(call_node, "child_by_field_name"):
        return False
    receiver = None
    fn = call_node.child_by_field_name("function")
    if fn is not None:
        receiver = fn.child_by_field_name("object") or fn.child_by_field_name("value")
    if receiver is None:
        receiver = call_node.child_by_field_name("receiver") or call_node.child_by_field_name(
            "object"
        )
    if receiver is None:
        return False
    while receiver.type == "parenthesized_expression" and receiver.named_child_count == 1:
        receiver = receiver.named_children[0]
    return receiver.type in _TS_LITERAL_RECEIVER_TYPES


def _js_receiver(call_node, text, imports: dict[str, str]) -> tuple[str | None, str | None]:
    """Classify the receiver of a JS/TS member call ``X.f()`` (RECEIVER_*).

    Only JS/TS grammars produce a ``member_expression`` callee, so every other
    tree-sitter language keeps ``None`` and resolves as before. ``this.f()`` /
    ``super.f()`` are methods; a receiver rooted in an imported name
    (``import * as m``, a default import, ``require``) is a module; anything
    else (``res.json()``, ``Object.keys()``, ``parts.join()``) is an object.
    Returns ``(receiver, base identifier of the receiver chain or None)``.
    """
    if not hasattr(call_node, "child_by_field_name"):
        return None, None
    fn = call_node.child_by_field_name("function")
    if fn is None:
        # Java `super.f()`: a method_invocation with an `object` field.
        jobj = call_node.child_by_field_name("object")
        if jobj is not None and jobj.type == "super":
            return RECEIVER_SUPER, None
        # Java `m()` and `this.m()` reach a method of the enclosing class (or
        # its ancestors); `x.m()` stays unclassified (receiver None).
        if call_node.type == "method_invocation" and (jobj is None or jobj.type == "this"):
            return RECEIVER_SELF, None
        return None, None
    if fn.type != "member_expression":
        return None, None
    obj = fn.child_by_field_name("object")
    if obj is not None and obj.type == "super":
        return RECEIVER_SUPER, None
    if obj is not None and obj.type == "this":
        return RECEIVER_SELF, None
    # Only a chain of plain member accesses keeps the module evidence:
    # `m.sub.f()` is still in module `m`, `m.make().f()` is a value.
    base = obj
    while base is not None and base.type == "member_expression":
        base = base.child_by_field_name("object")
    name = text(base).strip() if base is not None and base.type == "identifier" else None
    if name and name in imports:
        return RECEIVER_MODULE, name
    return RECEIVER_OBJECT, name


def _is_named_scope_boundary(node) -> bool:
    """True if `node` already has (or will get) its own collected symbol, so a
    surrounding `_ts_collect_calls` walk must not descend into it — that would
    attribute its call sites to the enclosing/module scope too (double count).

    Covers named def nodes (function/class/method/...) AND anonymous function
    literals bound to a name via `const foo = () => {}` (variable_declarator),
    which gets its own symbol + dedicated `_ts_collect_calls` call elsewhere
    in `_ts_extract.walk()`. A TRULY anonymous function (bare callback arg,
    IIFE, object-literal property value) is NOT a boundary — nothing else
    collects its calls, so they must be picked up here.

    `pair` is deliberately absent: object-literal properties get no symbol
    (see the comment in `_ts_extract.walk`), so treating them as a boundary
    would silently drop every call inside them — the exact bug the module
    pass exists to fix.
    """
    if node.type in _DEF_NODE_TYPES:
        return True
    if node.type == "call_expression":
        # `const session = define.middleware(async (ctx) => …)` and
        # `export default define.page(function Home() …)` get their own
        # symbol (see `_ts_extract.walk`) — same predicates, or calls double.
        parent = getattr(node, "parent", None)
        if parent is not None and parent.type == "variable_declarator":
            return _ts_is_wrapped_fn_binding(parent) and (
                parent.child_by_field_name("value") == node
            )
        if parent is not None and parent.type == "export_statement":
            return _ts_is_wrapped_default_export(parent) and _ts_call_wraps_function(node)
        return False
    if node.type in _ANONYMOUS_FN_TYPES:
        parent = getattr(node, "parent", None)
        if parent is not None and parent.type == "variable_declarator":
            return True
        # `export default async () => {}` — we mint a basename symbol for these
        if parent is not None and parent.type == "export_statement":
            if any(c.type == "default" for c in parent.children):
                return True
    return False


# Declarations whose `name` child is a `type_identifier` naming the thing being
# declared, not a use of it.
_TS_TYPE_DECL_NODES = frozenset(
    {
        "class_declaration",
        "abstract_class_declaration",
        "class",
        "interface_declaration",
        "type_alias_declaration",
        "enum_declaration",
        "record_declaration",
    }
)
# Nodes that bind a type variable: the name they introduce (`T`, `infer U`,
# `[K in keyof T]`) is not a project type, here or anywhere it is used.
_TYPE_PARAM_BINDERS = frozenset({"type_parameter", "infer_type", "mapped_type_clause"})
# Clauses naming what a class or interface inherits from. `extends_clause` (a
# TS class's `extends`) holds an expression and is handled on its own.
_HERITAGE_CLAUSES = frozenset(
    {
        "implements_clause",  # TS class implements
        "extends_type_clause",  # TS interface extends
        "superclass",  # Java class extends
        "super_interfaces",  # Java class/enum/record implements
        "extends_interfaces",  # Java interface extends
    }
)
_QUALIFIED_TYPE_NODES = frozenset({"nested_type_identifier", "scoped_type_identifier"})
_TYPE_NAME_WRAPPERS = frozenset(
    {"generic_type", "nested_type_identifier", "scoped_type_identifier", "type_list"}
)


class _TypeRefCollector:
    """Inheritance and type-position refs for TypeScript/TSX and Java.

    Rides the `_ts_collect_calls` walk (same node order, same "stop at a named
    scope" boundaries), so a type named in a method belongs to the method and
    a field's type to its class, exactly like their calls.

    Both grammars spell a name in a type position as a `type_identifier`
    node, which is what makes this exact rather than heuristic: an identifier
    in a value position is a different node type. Type variables are skipped
    by remembering every name a `type_parameter` binds in the file; a
    declaration always precedes its uses in walk order.
    """

    def __init__(
        self, src_bytes: bytes, out: ExtractResult, language: str, imports: dict[str, str]
    ) -> None:
        self._src = src_bytes
        self._out = out
        self._java = language == "java"
        self._imports = imports
        self._type_params: set[str] = set()
        self._src_qname = ""
        self._seen: set[tuple[str, str, str | None]] = set()

    def _text(self, n) -> str:
        return self._src[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def scope_of(self, raw: str) -> str | None:
        """The import path a (possibly dotted) name in a value position stands
        for: its leftmost name's import, else the dotted name itself when it
        is written fully qualified."""
        left = raw.split(".", 1)[0]
        found = self._imports.get(left)
        if found is not None and "." in raw:
            return f"{found}.{raw.split('.', 1)[1]}"
        if found is not None:
            return found
        return raw if "." in raw else None

    def begin(self, src_qname: str) -> None:
        self._src_qname = src_qname
        self._seen = set()

    def owns_symbol(self, node) -> bool:
        """A `type X = ...` alias has its own symbol and its own collection
        pass, so the module pass must not claim the types it names as well."""
        if node.type != "type_alias_declaration":
            return False
        return node.child_by_field_name("value") is not None

    def _emit(self, name: str, scope: str | None, line: int, ref_type: str) -> None:
        name = self._out.import_aliases.get(name, name)
        key = (ref_type, name, scope)
        if not name or key in self._seen:
            return
        self._seen.add(key)
        self._out.refs.append(
            ExtractedRef(
                src_qname=self._src_qname,
                target_name=name,
                line=line,
                ref_type=ref_type,
                scope_module=scope,
            )
        )

    def visit(self, node) -> None:
        kind = node.type
        if kind == "type_identifier":
            self._type_identifier(node)
        elif kind == "extends_clause":
            # TS `class A extends B` / `extends ns.B<T>`: B is an expression.
            for c in node.children:
                if c.type == "identifier":
                    name = self._text(c)
                    self._emit(name, self._imports.get(name), c.start_point[0] + 1, REF_INHERIT)
                elif c.type == "member_expression":
                    prop = c.child_by_field_name("property")
                    left = c
                    while left is not None and left.type == "member_expression":
                        left = left.child_by_field_name("object")
                    if prop is not None and left is not None and left.type == "identifier":
                        self._emit(
                            self._text(prop),
                            self._imports.get(self._text(left)),
                            c.start_point[0] + 1,
                            REF_INHERIT,
                        )
        elif kind == "binary_expression" and not self._java:
            # `x instanceof Foo`: Foo is a value-position identifier in TS.
            op = node.child_by_field_name("operator")
            right = node.child_by_field_name("right")
            if (
                op is not None
                and op.type == "instanceof"
                and right is not None
                and right.type == "identifier"
            ):
                name = self._text(right)
                self._emit(name, self._imports.get(name), right.start_point[0] + 1, REF_TYPE)

    def _type_identifier(self, node) -> None:
        parent = node.parent
        if parent is None:
            return
        name = self._text(node)
        ptype = parent.type
        if ptype in _TYPE_PARAM_BINDERS:
            # The variable being bound is the `name` field where the grammar
            # has one, else the first type name (`infer U extends X`; Java's
            # `T extends Base` keeps the bound under its own `type_bound`).
            bound = parent.child_by_field_name("name") or next(
                (c for c in parent.children if c.type == "type_identifier"), None
            )
            if bound == node:
                self._type_params.add(name)
                return
        if ptype in _TS_TYPE_DECL_NODES and parent.child_by_field_name("name") == node:
            return
        if name in self._type_params:
            return
        scope: str | None = self._imports.get(name)
        if ptype in _QUALIFIED_TYPE_NODES:
            # `ns.Foo` / `Outer.Inner` / `com.acme.Foo`: only the last name is
            # the type, scoped by what the leftmost name was imported as.
            grand = parent.parent
            if (parent.children and parent.children[-1] != node) or (
                grand is not None and grand.type in _QUALIFIED_TYPE_NODES
            ):
                return  # a qualifier, not the type
            left = parent
            while left is not None and left.type in _QUALIFIED_TYPE_NODES:
                left = left.children[0] if left.children else None
            scope = self._imports.get(self._text(left)) if left is not None else None
            if scope is None and self._java:
                # A fully qualified name is its own import.
                scope = self._text(parent)
        # Inheritance when the name sits directly in a heritage clause, i.e.
        # not inside the type arguments of something that does.
        ref_type = REF_TYPE
        cur, up = node, parent
        while up is not None and up.type in _TYPE_NAME_WRAPPERS:
            if up.type == "generic_type" and up.children and up.children[0] != cur:
                break
            cur, up = up, up.parent
        if up is not None and up.type in _HERITAGE_CLAUSES:
            ref_type = REF_INHERIT
        self._emit(name, scope, node.start_point[0] + 1, ref_type)


def _java_collect_imports(root_node, src_bytes: bytes) -> dict[str, str]:
    """`import com.acme.model.User;` -> {"User": "com.acme.model.User"}.

    Used only to scope type-position refs. A wildcard import names no single
    type and is skipped: the resolver falls back to the same package, then to
    a name that is unique in the project.
    """
    imports: dict[str, str] = {}
    for child in root_node.children:
        if child.type != "import_declaration":
            continue
        raw = src_bytes[child.start_byte : child.end_byte].decode("utf-8", errors="replace")
        dotted = raw.removeprefix("import").strip().rstrip(";").strip()
        dotted = dotted.removeprefix("static").strip()
        if not dotted or dotted.endswith("*"):
            continue
        imports[dotted.rsplit(".", 1)[-1]] = dotted
    return imports


_JAVA_CLASS_LIKE = frozenset(
    {"class_declaration", "enum_declaration", "record_declaration", "interface_declaration"}
)


def _java_type_name(node, text) -> str | None:
    """The class a Java type node names, generics dropped: `List<Pet>` -> `List`,
    `a.b.Owner` -> `a.b.Owner`. Arrays, primitives and `var` name no class."""
    if node is None:
        return None
    if node.type in ("type_identifier", "scoped_type_identifier"):
        name = text(node).strip()
        return name if name and name != "var" else None
    if node.type == "generic_type":
        first = next((c for c in node.children if c.is_named), None)
        return _java_type_name(first, text)
    return None


def _java_declared_types(def_node, text) -> tuple[dict, dict]:
    """Declared types visible to a Java member body: ``(locals, fields)``, each
    ``{name: class name | None}``. ``None`` marks a name that is declared but
    whose class cannot be told (`var`, or two declarations that disagree), so
    it shadows an outer name instead of falling through to it."""
    fields: dict[str, str | None] = {}
    locs: dict[str, str | None] = {}

    def put(target: dict, name_node, type_node) -> None:
        if name_node is None:
            return
        name = text(name_node).strip()
        typ = _java_type_name(type_node, text)
        if name in target and target[name] != typ:
            typ = None
        target[name] = typ

    def declarators(target: dict, decl) -> None:
        type_node = decl.child_by_field_name("type")
        for d in decl.children:
            if d.type == "variable_declarator":
                put(target, d.child_by_field_name("name"), type_node)

    # Enclosing classes, outermost first so an inner field shadows an outer one.
    chain = []
    cur = def_node
    while cur is not None:
        if cur.type in _JAVA_CLASS_LIKE:
            chain.append(cur)
        cur = cur.parent
    for cls in reversed(chain):
        body = cls.child_by_field_name("body")
        for c in body.children if body is not None else ():
            if c.type == "field_declaration":
                declarators(fields, c)
        params = cls.child_by_field_name("parameters")  # record components
        for c in params.children if params is not None else ():
            if c.type == "formal_parameter":
                put(fields, c.child_by_field_name("name"), c.child_by_field_name("type"))

    def walk(n) -> None:
        if n.type == "local_variable_declaration":
            declarators(locs, n)
        elif n.type in ("formal_parameter", "enhanced_for_statement", "resource"):
            put(locs, n.child_by_field_name("name"), n.child_by_field_name("type"))
        elif n.type in ("inferred_parameters", "catch_formal_parameter", "pattern"):
            for c in n.children:
                if c.type == "identifier":
                    put(locs, c, None)
        elif n.type == "lambda_expression":
            lam = n.child_by_field_name("parameters")
            if lam is not None and lam.type == "identifier":
                put(locs, lam, None)
        elif n.type == "spread_parameter":
            for c in n.children:
                if c.type == "variable_declarator":
                    put(locs, c.child_by_field_name("name"), None)
        for c in n.children:
            if c is not def_node and c.type in _JAVA_CLASS_LIKE:
                continue
            walk(c)

    if def_node.type not in _JAVA_CLASS_LIKE:
        walk(def_node)
    return locs, fields


def _ts_collect_calls(
    def_node,
    src_qname: str,
    src_bytes: bytes,
    out: ExtractResult,
    http_wrappers: frozenset[str] = frozenset(),
    type_refs: _TypeRefCollector | None = None,
) -> None:
    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    if type_refs is not None:
        type_refs.begin(src_qname)

    import re as _re_local

    _SEP = _re_local.compile(r"\.|::")

    def call_target_and_leftmost(call_node) -> tuple[str | None, str | None]:
        # Ruby/PHP receiver-bearing calls: method/name field is the bare target,
        # and the leftmost (for scope lookup) lives in `receiver` (Ruby) or
        # `scope` (PHP scoped_call_expression).
        receiver_text: str | None = None
        if hasattr(call_node, "child_by_field_name"):
            for fname in ("receiver", "scope", "object"):
                rn = call_node.child_by_field_name(fname)
                if rn is not None:
                    rt = text(rn).strip().lstrip("$").lstrip("\\")
                    if rt:
                        # Take the leftmost segment, treating both `.` and `::`
                        # as path separators (Rust uses ::, JS/Py use .).
                        receiver_text = _SEP.split(rt)[0].split("\\")[-1] or None
                        break
        for field_name in ("function", "name", "method"):
            child = (
                call_node.child_by_field_name(field_name)
                if hasattr(call_node, "child_by_field_name")
                else None
            )
            if child is not None:
                # Member/property callee: `a.b.c(...)`, and crucially chained
                # calls `promise.then(h).catch(e)`. The CALLED name is the
                # outermost `property`; the old `text(child).split("(")[0]`
                # returned an INNER segment ("then") for a chain, dropping the
                # real target ("catch") entirely.
                prop = (
                    child.child_by_field_name("property")
                    if hasattr(child, "child_by_field_name")
                    else None
                )
                if prop is not None:
                    target = text(prop).strip()
                    if target:
                        leftmost = _ts_leftmost_ident(child, text) or receiver_text or target
                        return target, leftmost
                t = text(child).split("(")[0].strip()
                if "." in t or "::" in t:
                    parts = [p for p in _SEP.split(t) if p]
                    if not parts:
                        return None, None
                    return parts[-1], parts[0]
                if receiver_text:
                    return t, receiver_text
                return t, t
        for c in call_node.children:
            if c.type in ("identifier", "field_identifier"):
                t = text(c)
                return t, receiver_text or t
        return None, None

    def _js_new_ref(new_node) -> None:
        """JS/TS `new X(...)` / `new ns.X(...)`: an instantiation is a call of
        the class, the edge `X(...)` already is in Python. Without it a class
        built only with `new` (an error type thrown at every call site) had no
        inbound edge and read as dead. Resolved by the same import scope as a
        call; `new this.K()` / `new obj.K()` / `new (f())()` name no class the
        file's imports can place, so they make no ref."""
        ctor = new_node.child_by_field_name("constructor")
        if ctor is None:
            return
        scope = None
        receiver = None
        if ctor.type == "identifier":
            tgt = text(ctor).strip()
            scope = out.imports.get(tgt)
        elif ctor.type == "member_expression":
            prop = ctor.child_by_field_name("property")
            base = ctor.child_by_field_name("object")
            while base is not None and base.type == "member_expression":
                base = base.child_by_field_name("object")
            if prop is None or base is None or base.type != "identifier":
                return
            tgt = text(prop).strip()
            root = text(base).strip()
            if root not in out.imports:
                return
            receiver = RECEIVER_MODULE
            scope = out.imports[root]
        else:
            return
        if not tgt:
            return
        out.refs.append(
            ExtractedRef(
                src_qname=src_qname,
                target_name=out.import_aliases.get(tgt, tgt) if receiver is None else tgt,
                line=new_node.start_point[0] + 1,
                scope_module=scope,
                receiver=receiver,
            )
        )

    def _callback_arg_refs(call_node, tgt: str) -> None:
        """v0.13 P3: named handlers passed to registration-style calls.

        `app.get('/users', listUsers)` / `emitter.on('x', handler)` hand a
        callable to a framework that invokes it later — without this the
        handler has zero inbound edges and looks dead. Emits a ref for each
        bare-identifier argument when the call's method name is a known
        registration verb. Non-identifier args (strings, arrows, member
        expressions) are ignored — conservative on purpose.
        """
        if tgt.lower() not in _TS_CALLBACK_REG_VERBS:
            return
        args_node = (
            call_node.child_by_field_name("arguments")
            if hasattr(call_node, "child_by_field_name")
            else None
        )
        if args_node is None:
            return
        for a in args_node.children:
            if a.type != "identifier":
                continue
            name = text(a)
            if not name:
                continue
            out.refs.append(
                ExtractedRef(
                    src_qname=src_qname,
                    target_name=out.import_aliases.get(name, name),
                    line=a.start_point[0] + 1,
                    ref_type="callback_arg",
                    scope_module=out.imports.get(name),
                )
            )

    def _java_method_reference(node) -> None:
        """`Type::method` / `this::method` (Java): a call of `method`, deferred.
        Only a receiver that can be pinned is emitted — a capitalised class
        name (resolved against the project's classes by the indexer, no ref
        effect when it is a library type) or `this`; `var::method` and
        `Type::new` carry no usable target."""
        named = [c for c in node.children if c.is_named]
        if len(named) < 2 or named[-1].type != "identifier":
            return
        left, method = named[0], text(named[-1])
        line = node.start_point[0] + 1
        if left.type == "this":
            out.refs.append(
                ExtractedRef(
                    src_qname=src_qname,
                    target_name=method,
                    line=line,
                    ref_type="callback_arg",
                    receiver=RECEIVER_SELF,
                )
            )
            return
        raw = text(left).strip()
        cls = raw.rsplit(".", 1)[-1]
        if (
            left.type not in ("identifier", "field_access", "scoped_identifier")
            or not cls[:1].isupper()
        ):
            return
        scope = type_refs.scope_of(raw) if type_refs is not None else None
        out.refs.append(
            ExtractedRef(
                src_qname=src_qname,
                target_name=method,
                line=line,
                ref_type="callback_arg",
                receiver=RECEIVER_TYPE,
                receiver_class=f"{scope}::{cls}" if scope else cls,
            )
        )

    # JSX node types that carry a component name (v0.11 P2, bug #20)
    _JSX_OPEN_TYPES = {"jsx_opening_element", "jsx_self_closing_element"}

    def _jsx_component_ref(jsx_node) -> None:
        """Emit a ref for a JSX element whose name is a React component (uppercase).

        Handles:
          <Counter />           -> identifier "Counter"  -> ref to "Counter"
          <Form.Field />        -> member_expression     -> ref to "Form" (leftmost)
          <div />, <span />     -> lowercase identifier  -> SKIP (HTML element)
        """
        # The element name is the first non-punctuation child of jsx_opening_element
        # or jsx_self_closing_element; tree-sitter puts it directly as a child.
        name_node = None
        for c in jsx_node.children:
            if c.type in ("identifier", "member_expression", "jsx_namespace_name"):
                name_node = c
                break
        if name_node is None:
            return

        if name_node.type == "identifier":
            raw = text(name_node)
            if not raw or not raw[0].isupper():
                return  # HTML element — skip
            tgt = raw
            leftmost = raw
        elif name_node.type == "member_expression":
            # e.g. Form.Field — leftmost object is the component namespace
            # member_expression children: object . property_identifier
            obj = (
                name_node.child_by_field_name("object")
                if hasattr(name_node, "child_by_field_name")
                else None
            )
            if obj is None:
                for c in name_node.children:
                    if c.type == "identifier":
                        obj = c
                        break
            if obj is None:
                return
            leftmost = text(obj)
            if not leftmost or not leftmost[0].isupper():
                return
            tgt = leftmost
        else:
            return  # jsx_namespace_name (e.g. <Foo:Bar>) — ignore for now

        scope = out.imports.get(tgt)
        if scope is None and leftmost != tgt:
            scope = out.imports.get(leftmost)
        out.refs.append(
            ExtractedRef(
                src_qname=src_qname,
                target_name=tgt,
                line=jsx_node.start_point[0] + 1,
                ref_type="jsx",
                scope_module=scope,
            )
        )

    def _url_path(node) -> str | None:
        """Extract a concrete route path from a string, template, or bound URL."""
        value = node
        if node.type == "identifier":
            value = url_bindings.get(text(node))
            if value is None:
                return None
        if value.type not in ("string", "template_string"):
            return None
        raw = text(value)
        raw = raw[1:-1] if len(raw) >= 2 else raw
        return _path_from_template_raw(raw)

    def _url_bindings() -> dict[str, object]:
        """Find same-scope URL literals so ``axios.post(url)`` stays linkable."""
        bindings: dict[str, object] = {}

        def walk_bindings(node) -> None:
            if node is not def_node and _is_named_scope_boundary(node):
                return
            if node.type == "variable_declarator":
                name = node.child_by_field_name("name")
                value = node.child_by_field_name("value")
                if name is not None and value is not None and name.type == "identifier":
                    bindings[text(name)] = value
            elif node.type == "assignment_expression":
                name = node.child_by_field_name("left")
                value = node.child_by_field_name("right")
                if name is not None and value is not None and name.type == "identifier":
                    bindings[text(name)] = value
            for child in node.children:
                walk_bindings(child)

        walk_bindings(def_node)
        return bindings

    url_bindings = _url_bindings()

    def _server_route(call_node) -> tuple[str, str] | None:
        """Return an Express/Hono server route registration, if present."""
        fn = call_node.child_by_field_name("function")
        if fn is None or fn.type != "member_expression":
            return None
        prop = fn.child_by_field_name("property")
        obj = fn.child_by_field_name("object")
        if prop is None or obj is None:
            return None
        verb = text(prop).lower()
        receiver = _ts_leftmost_ident(obj, text)
        if verb not in _HONO_ROUTE_VERBS or not _is_http_route_receiver(receiver):
            return None
        args_node = call_node.child_by_field_name("arguments")
        positional = [
            arg
            for arg in (args_node.children if args_node is not None else [])
            if arg.type not in ("(", ")", ",", "comment")
        ]
        if not positional:
            return None
        path = _url_path(positional[0])
        if path is None:
            return None
        has_handler = any(
            arg.type in _TS_HANDLER_ARG_TYPES or _route_handler_binding(arg, text)[0]
            for arg in positional[1:]
        )
        return (verb.upper(), path) if has_handler else None

    def _client_route(call_node):
        """v0.21 P2: (method, path) for a fetch/axios client call, else None.

        Conservative: bare ``fetch(...)`` / ``axios(...)`` / ``got(...)``, or ``<client>.verb(...)``
        where the object is a known HTTP-client identifier — so Hono's
        ``app.get('/x', handler)`` (server) never registers as a client call.

        Also covers same-file thin wrappers (``makeRequest(url)``) whose first
        param is forwarded to fetch/axios/got — see ``http_wrappers``.
        """
        fn = _ts_call_fn_node(call_node)
        if fn is None:
            return None
        method: str | None = None
        if fn.type == "identifier":
            name = text(fn)
            if name in ("fetch", "axios", "got"):
                pass  # method stays None (method-agnostic)
            elif name in http_wrappers:
                pass  # thin wrapper — method-agnostic like fetch
            else:
                return None
        elif fn.type == "member_expression":
            prop = fn.child_by_field_name("property")
            obj = fn.child_by_field_name("object")
            if prop is None or obj is None:
                return None
            verb = text(prop).lower()
            if verb not in _HTTP_CLIENT_VERBS:
                return None
            obj_name = (_ts_leftmost_ident(fn, text) or text(obj)).lower().lstrip("$")
            if obj_name not in _TS_HTTP_CLIENT_OBJS:
                return None
            method = verb.upper()
        else:
            return None
        args_node = call_node.child_by_field_name("arguments")
        if args_node is None:
            return None
        positional = [a for a in args_node.children if a.type not in ("(", ")", ",", "comment")]
        if not positional:
            return None
        path = _url_path(positional[0])
        if path is None or not path.startswith(("/", "http")):
            return None
        # A later FUNCTION/ARROW handler means SERVER registration
        # (`app.get('/x', handler)`). Do NOT treat bare identifiers as handlers
        # here — `axios.post(url, body)` / `axios.post(url, headers)` pass data
        # variables as identifiers and must stay client routes. Server
        # `router.post('/x', ctrl.fn)` is handled by `_server_route` using
        # `_is_http_route_receiver`.
        _FN_HANDLER_TYPES = _TS_HANDLER_ARG_TYPES - {"identifier"}
        if any(a.type in _FN_HANDLER_TYPES for a in positional[1:]):
            return None
        return method, path

    java_types: list = []

    def _java_receiver_class(call_node) -> str | None:
        """`x.m()` / `this.x.m()` where `x` is a local, parameter or field with
        a declared class: that class (`scope::Name` when its import is known).
        Java declares its types, so the receiver's class needs no inference;
        anything else (`a.b.m()`, `f().m()`, `var x`) stays unclassified."""
        obj = call_node.child_by_field_name("object")
        if obj is None:
            return None
        this_field = False
        if obj.type == "field_access":
            inner = obj.child_by_field_name("object")
            fld = obj.child_by_field_name("field")
            if inner is None or inner.type != "this" or fld is None:
                return None
            name, this_field = text(fld).strip(), True
        elif obj.type == "identifier":
            name = text(obj).strip()
        else:
            return None
        if not java_types:
            java_types.append(_java_declared_types(def_node, text))
        locs, fields = java_types[0]
        if this_field or name not in locs:
            raw = fields.get(name)
        else:
            raw = locs[name]
        if not raw:
            return None
        scope = type_refs.scope_of(raw) if type_refs is not None else None
        return f"{scope}::{raw.rsplit('.', 1)[-1]}" if scope else raw

    def walk(node):
        if type_refs is not None:
            type_refs.visit(node)
        if node.type in _CALL_NODE_TYPES:
            route = _server_route(node)
            if route is not None:
                method, path = route
                out.routes.append(
                    ExtractedRoute(
                        src_qname=src_qname,
                        role="server",
                        method=method,
                        path=path,
                        line=node.start_point[0] + 1,
                    )
                )
            else:
                route = _client_route(node)
                if route is not None:
                    method, path = route
                    out.routes.append(
                        ExtractedRoute(
                            src_qname=src_qname,
                            role="client",
                            method=method,
                            path=path,
                            line=node.start_point[0] + 1,
                        )
                    )
            tgt, leftmost = call_target_and_leftmost(node)
            fn_node = (
                node.child_by_field_name("function")
                if hasattr(node, "child_by_field_name")
                else None
            )
            if fn_node is not None and fn_node.type == "super":
                # `super(...)` in a constructor: the base's `constructor`, never
                # a project function that happens to be named `super`.
                out.refs.append(
                    ExtractedRef(
                        src_qname=src_qname,
                        target_name="constructor",
                        line=node.start_point[0] + 1,
                        receiver=RECEIVER_SUPER,
                    )
                )
                tgt = None
            # A method of a literal (`[a, b].join(",")`) reaches no project
            # symbol; only the call's own ref is skipped, a handler passed to
            # it still counts.
            if tgt and not _ts_receiver_is_literal(node):
                receiver, base = _js_receiver(node, text, out.imports)
                receiver_class: str | None = None
                if receiver is None and node.type == "method_invocation":
                    receiver_class = _java_receiver_class(node)
                    if receiver_class is not None:
                        receiver = RECEIVER_OBJECT
                if receiver is not None:
                    # JS/TS member call: scoped by its receiver only. A named
                    # import of `join` says nothing about `parts.join(",")`.
                    scope = out.imports.get(base) if receiver == RECEIVER_MODULE else None
                else:
                    # P1.A1: scope_module from imports map. Direct hit on target
                    # name (named import), else leftmost identifier
                    # (namespace/default import used as `mod.func()`).
                    scope = out.imports.get(tgt)
                    if scope is None and leftmost and leftmost != tgt:
                        scope = out.imports.get(leftmost)
                out.refs.append(
                    ExtractedRef(
                        src_qname=src_qname,
                        # `import { f as g }; g()` is a call of `f`.
                        target_name=out.import_aliases.get(tgt, tgt) if receiver is None else tgt,
                        line=node.start_point[0] + 1,
                        scope_module=scope,
                        receiver=receiver,
                        receiver_class=receiver_class,
                    )
                )
            if tgt:
                # v0.13 P3: named handlers passed to registration calls.
                _callback_arg_refs(node, tgt)
        elif node.type == "new_expression":
            _js_new_ref(node)
        # v0.11 P2: JSX element references as call-graph edges (bug #20).
        # Only jsx_opening_element (paired tags) and jsx_self_closing_element
        # are walked; jsx_closing_element is skipped (duplicate of opening tag).
        elif node.type in _JSX_OPEN_TYPES:
            _jsx_component_ref(node)
        elif node.type == "method_reference":
            _java_method_reference(node)
        for c in node.children:
            # Don't descend into a nested def/class/method — it is extracted and
            # collected as its OWN symbol, so recursing here would attribute its
            # call sites to this enclosing symbol too (a class absorbing every
            # method-body call, a function absorbing a nested function). Inline
            # anonymous arrows/callbacks (not def-typed) are still walked, so
            # their calls correctly belong to the enclosing symbol.
            if c is not def_node and _is_named_scope_boundary(c):
                continue
            if type_refs is not None and type_refs.owns_symbol(c):
                continue
            walk(c)

    walk(def_node)


# ---------- TS/JS import scanner (P1.A1) ----------


def _resolve_module_path(source: str, current_dir: tuple[str, ...]) -> str:
    """Map a TS/JS import source string to a dotted module path matching the
    indexer's qname format. Relative paths ('./x', '../y') are resolved against
    `current_dir`; bare specifiers ('lodash', '@scope/pkg') are returned as-is
    (they won't match any in-project symbol, so the resolver harmlessly falls
    through to the global fallback weight=0.5)."""
    if not source.startswith(("./", "../")):
        return source
    parts = list(current_dir)
    for seg in source.split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    if parts and parts[-1] in ("index", "index.ts", "index.tsx", "index.js", "index.jsx"):
        parts.pop()
    if parts:
        last = parts[-1]
        for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
            if last.endswith(ext):
                parts[-1] = last[: -len(ext)]
                break
    return ".".join(parts)


def _ts_collect_imports(
    root_node,
    src_bytes: bytes,
    current_dir: tuple[str, ...],
    aliases: dict[str, str] | None = None,
) -> dict[str, str]:
    """Scan top-level ES6 imports + CommonJS requires in a JS/TS module.

    Returns local_name -> source_module mapping, where source_module is the
    dotted path of an in-project file (relative imports) or the raw bare
    specifier (external packages — harmless, never resolves)."""
    imports: dict[str, str] = {}

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def unquote(s: str) -> str:
        if len(s) >= 2 and s[0] in ("'", '"', "`") and s[-1] == s[0]:
            return s[1:-1]
        return s

    def import_source(import_node) -> str | None:
        src = (
            import_node.child_by_field_name("source")
            if hasattr(import_node, "child_by_field_name")
            else None
        )
        if src is not None:
            return unquote(text(src))
        for c in import_node.children:
            if c.type == "string":
                return unquote(text(c))
        return None

    def collect_clause(clause_node, module: str) -> None:
        for c in clause_node.children:
            if c.type == "identifier":
                imports[text(c)] = module
            elif c.type == "namespace_import":
                for nc in c.children:
                    if nc.type == "identifier":
                        imports[text(nc)] = module
            elif c.type == "named_imports":
                for spec in c.children:
                    if spec.type != "import_specifier":
                        continue
                    name_n = (
                        spec.child_by_field_name("name")
                        if hasattr(spec, "child_by_field_name")
                        else None
                    )
                    alias_n = (
                        spec.child_by_field_name("alias")
                        if hasattr(spec, "child_by_field_name")
                        else None
                    )
                    if alias_n is not None:
                        imports[text(alias_n)] = module
                        if aliases is not None and name_n is not None:
                            aliases[text(alias_n)] = text(name_n)
                    elif name_n is not None:
                        imports[text(name_n)] = module
                    else:
                        for sc in spec.children:
                            if sc.type == "identifier":
                                imports[text(sc)] = module
                                break

    def collect_require(declarator_node) -> None:
        value = (
            declarator_node.child_by_field_name("value")
            if hasattr(declarator_node, "child_by_field_name")
            else None
        )
        if value is None or value.type not in ("call_expression", "call"):
            return
        fn = (
            value.child_by_field_name("function") if hasattr(value, "child_by_field_name") else None
        )
        if fn is None or text(fn) != "require":
            return
        args = (
            value.child_by_field_name("arguments")
            if hasattr(value, "child_by_field_name")
            else None
        )
        if args is None:
            return
        source: str | None = None
        for a in args.children:
            if a.type == "string":
                source = unquote(text(a))
                break
        if source is None:
            return
        module = _resolve_module_path(source, current_dir)
        name = (
            declarator_node.child_by_field_name("name")
            if hasattr(declarator_node, "child_by_field_name")
            else None
        )
        if name is None:
            return
        if name.type == "identifier":
            imports[text(name)] = module
        elif name.type == "object_pattern":
            for c in name.children:
                if c.type == "shorthand_property_identifier_pattern":
                    imports[text(c)] = module
                elif c.type == "pair_pattern":
                    val = (
                        c.child_by_field_name("value")
                        if hasattr(c, "child_by_field_name")
                        else None
                    )
                    if val is not None and val.type == "identifier":
                        imports[text(val)] = module

    # Walk only top-level statements (program → child).
    for child in root_node.children:
        if child.type == "import_statement":
            source = import_source(child)
            if source is None:
                continue
            module = _resolve_module_path(source, current_dir)
            clause = (
                child.child_by_field_name("import_clause")
                if hasattr(child, "child_by_field_name")
                else None
            )
            if clause is not None:
                collect_clause(clause, module)
            else:
                for c in child.children:
                    if c.type == "import_clause":
                        collect_clause(c, module)
        elif child.type in ("lexical_declaration", "variable_declaration"):
            for c in child.children:
                if c.type == "variable_declarator":
                    collect_require(c)
    return imports


# ---------- Go import scanner (P1.A2) ----------


def _go_collect_imports(root_node, src_bytes: bytes) -> dict[str, str]:
    """Scan top-level Go imports.

    Returns local_name -> scope_module mapping. The scope is the last segment
    of the import path (the package name as Go conventions assume), regardless
    of any alias — matches the indexer's qname format because every symbol in
    a package gets a qname containing that package segment.

    Skips `_` (blank) and `.` (dot) imports."""
    imports: dict[str, str] = {}

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def unquote(s: str) -> str:
        if len(s) >= 2 and s[0] in ("'", '"', "`") and s[-1] == s[0]:
            return s[1:-1]
        return s

    def add_spec(spec) -> None:
        path_n = spec.child_by_field_name("path") if hasattr(spec, "child_by_field_name") else None
        if path_n is None:
            for c in spec.children:
                if c.type in ("interpreted_string_literal", "raw_string_literal"):
                    path_n = c
                    break
        if path_n is None:
            return
        path = unquote(text(path_n)).strip()
        if not path:
            return
        scope = path.rsplit("/", 1)[-1]
        name_n = spec.child_by_field_name("name") if hasattr(spec, "child_by_field_name") else None
        if name_n is not None:
            local = text(name_n).strip()
            if local in (".", "_", ""):
                return
        else:
            local = scope
        imports[local] = scope

    for child in root_node.children:
        if child.type != "import_declaration":
            continue
        for c in child.children:
            if c.type == "import_spec_list":
                for spec in c.children:
                    if spec.type == "import_spec":
                        add_spec(spec)
            elif c.type == "import_spec":
                add_spec(c)
    return imports


# ---------- Ruby require_relative scanner (P1.A4 best-effort) ----------


def _rb_collect_imports(
    root_node, src_bytes: bytes, current_dir: tuple[str, ...]
) -> dict[str, str]:
    """Scan top-level `require_relative 'foo/bar'` calls in Ruby.

    Each relative require seeds an entry whose KEY is the basename (so a call
    like `Bar.thing` or `bar` from the requiring file matches it heuristically)
    and whose VALUE is the dotted module path under current_dir. Best-effort —
    Ruby has no static binding from require to constant names, so this only
    helps when the calling code uses the basename verbatim. `require 'foo'`
    (non-relative, library load) is ignored.
    """
    imports: dict[str, str] = {}

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def unquote(s: str) -> str:
        if len(s) >= 2 and s[0] in ("'", '"') and s[-1] == s[0]:
            return s[1:-1]
        return s

    for child in root_node.children:
        # tree-sitter-ruby parses `require_relative "x"` as a `call` node with
        # method=identifier "require_relative" and arguments=argument_list.
        if child.type not in ("call", "method_call", "command"):
            continue
        method_n = (
            child.child_by_field_name("method") if hasattr(child, "child_by_field_name") else None
        )
        if method_n is None:
            for c in child.children:
                if c.type == "identifier":
                    method_n = c
                    break
        if method_n is None or text(method_n) != "require_relative":
            continue
        # Find the string argument
        arg_text: str | None = None
        for c in child.children:
            if c.type in ("argument_list", "command_argument_list"):
                for ac in c.children:
                    if ac.type == "string":
                        arg_text = unquote(text(ac))
                        break
                if arg_text:
                    break
            elif c.type == "string":
                arg_text = unquote(text(c))
                break
        if not arg_text:
            continue
        path = arg_text
        if path.endswith(".rb"):
            path = path[:-3]
        parts = list(current_dir)
        for seg in path.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                if parts:
                    parts.pop()
                continue
            parts.append(seg)
        if not parts:
            continue
        basename = parts[-1]
        scope = ".".join(parts)
        # Map the basename (lowercase + capitalized + camel) to the scope.
        imports[basename] = scope
        cap = basename[:1].upper() + basename[1:]
        if cap != basename:
            imports[cap] = scope
    return imports


# ---------- PHP `use` namespace scanner (P1.A4 best-effort) ----------


def _php_collect_imports(root_node, src_bytes: bytes) -> dict[str, str]:
    """Scan top-level PHP `use Some\\Namespace\\X;` and `use Foo\\Bar as Baz;`.

    Returns local_name -> scope_module where scope_module is the dotted form
    of the fully-qualified name. Resolution is heuristic: PHP qnames in this
    project are file-derived (not namespace-derived), so the scope only helps
    when the imported class lives in a file path that mirrors its namespace.
    """
    imports: dict[str, str] = {}

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    def visit(node):
        if node.type in ("namespace_use_declaration", "use_declaration"):
            # Children include namespace_use_clause(s) and `use` keyword
            for c in node.children:
                if c.type in ("namespace_use_clause", "use_clause"):
                    handle_clause(c)
            return
        for c in node.children:
            visit(c)

    def handle_clause(clause):
        # Clause shape: qualified_name [ as alias ]
        qname_n = None
        alias_n = None
        for c in clause.children:
            if c.type in ("qualified_name", "name", "namespace_name"):
                qname_n = c
            elif c.type in ("namespace_aliasing_clause", "use_alias"):
                for ac in c.children:
                    if ac.type in ("name", "identifier"):
                        alias_n = ac
        if qname_n is None:
            return
        full = text(qname_n).strip().lstrip("\\")
        if not full:
            return
        parts = full.replace("/", "\\").split("\\")
        local = text(alias_n).strip() if alias_n is not None else parts[-1]
        scope = ".".join(parts)
        imports[local] = scope

    visit(root_node)
    return imports


# ---------- Rust use-declaration scanner (P4.A3 v0.5) ----------


def _rs_collect_imports(root_node, src_bytes: bytes) -> dict[str, str]:
    """Scan top-level `use` declarations in a Rust file.

    Returns local_name -> scope_module mapping where scope is the parent
    module of the imported item (the segment before it in the use path),
    matching the qname format the indexer assigns. Examples:
        use crate::util::Greeter        -> {Greeter: util}
        use crate::util::Greeter as G   -> {G: util}
        use crate::util::{a, b}         -> {a: util, b: util}
        use crate::a::b::Item           -> {Item: b}
        use crate::Item                 -> {Item: Item}   (root-level fallback)
    `use foo::*` (wildcard) is skipped — would need module-content knowledge.
    """
    imports: dict[str, str] = {}

    def text(n) -> str:
        return src_bytes[n.start_byte : n.end_byte].decode("utf-8", errors="replace")

    for child in root_node.children:
        if child.type != "use_declaration":
            continue
        full = text(child)
        m = _re_rs.match(r"^\s*use\s+(.+?)\s*;?\s*$", full, _re_rs.DOTALL)
        if not m:
            continue
        _rs_parse_use_string(m.group(1).strip(), imports)
    return imports


def _rs_parse_use_string(payload: str, imports: dict[str, str]) -> None:
    payload = payload.strip().lstrip(":")
    if not payload:
        return
    # Wildcard import — can't enumerate
    if payload.endswith("::*") or payload == "*":
        return
    # Brace group: prefix::{a, b as c, sub::nested}
    brace_open = payload.find("{")
    if brace_open != -1:
        prefix = payload[:brace_open].strip().rstrip(":")
        brace_close = payload.rfind("}")
        if brace_close <= brace_open:
            return
        inner = payload[brace_open + 1 : brace_close]
        for item in _rs_split_top_level(inner, ","):
            item = item.strip()
            if not item:
                continue
            joined = f"{prefix}::{item}" if prefix else item
            _rs_parse_use_string(joined, imports)
        return
    # Plain path, optional `as` alias
    if " as " in payload:
        path, _, alias = payload.partition(" as ")
        path = path.strip()
        local = alias.strip()
    else:
        path = payload.strip()
        local = path.rsplit("::", 1)[-1].strip()
    if local == "*":
        return
    segs = [s for s in path.split("::") if s and s != "crate"]
    if len(segs) >= 2:
        scope = segs[-2]
    elif segs:
        scope = segs[0]
    else:
        scope = local
    imports[local] = scope


def _rs_split_top_level(s: str, sep: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    cur: list[str] = []
    for ch in s:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return parts


# ---------- Dispatcher ----------


def extract(path: Path, source: str, project_root: Path) -> tuple[str, ExtractResult]:
    """@spec:extractors-symbol-extraction-9-languages

    Return (language, ExtractResult). Falls back to empty result for unknown langs.
    """
    lang = detect_language(path)
    if lang is None:
        return "unknown", ExtractResult()
    rel = (
        path.relative_to(project_root)
        if path.is_absolute() and path.is_relative_to(project_root)
        else path
    )
    module_name = ".".join(rel.with_suffix("").parts)
    if lang == "python":
        return lang, _with_data_access(source, lang, module_name, _py_extract(source, module_name))
    if lang in SCHEMA_ONLY_LANGUAGES:
        # Imported here: sql_schema builds this module's dataclasses, so a
        # top-level import would be circular.
        from livespec_mcp.domain.sql_schema import extract_sql_schemas

        return lang, extract_sql_schemas(source, module_name)
    current_dir = rel.parent.parts
    result = _ts_extract(source, lang, module_name, current_dir)
    return lang, _with_data_access(source, lang, module_name, result)


def _with_data_access(
    source: str, lang: str, module_name: str, result: ExtractResult
) -> ExtractResult:
    # Imported here: data_access builds this module's dataclasses, so a
    # top-level import would be circular.
    from livespec_mcp.domain.data_access import collect_data_access

    collect_data_access(source, lang, module_name, result)
    return result

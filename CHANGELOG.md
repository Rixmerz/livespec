# Changelog

All notable changes to this project are documented here. Format loosely
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versioning
follows [SemVer](https://semver.org/).

## [Unreleased]

## [0.39.0] - 2026-11-30

### Fixed — `@spec:` annotations the linker missed

- **Every `@spec:` token on a line links.** ` * @spec:a @spec:b` linked only
  `a`; each token now keeps its own verb, `:confidence` suffix and `@not_spec`
  negation, and `unknown_annotation_ids` reports every unknown token, not only
  the first.
- **An annotated top-level `const` (TS/JS) is a `variable` symbol**, so
  `/** @spec:x */ export const routes = new Hono();` links. Only annotated
  consts get one: a symbol per const would flood the graph.
- **An annotated call-registered handler is a symbol.** `/** @spec:x */
  router.get("/", async (c) => {...});` (verbs `get/post/put/patch/delete/use`,
  module level) mints a `variable` symbol named `<receiver> <VERB> <path>`
  (`router GET /`) that the spec links to. Calls inside it stay with the module.
- **`scan_annotation_verbs` no longer reports `token_shape` for a registered
  spec id** (or legacy alias): `@spec:mcp-www-api-redirect` is linkable through
  the store, whatever its shape.

## [0.38.0] - 2026-11-28

### Fixed — Django trial (scale)

- **A bare call in a class body sees only what the scope sees.** `x = set()` /
  `list(...)` in a class body no longer binds to a same-named method of another
  class (`Field -> DummyCache.set`): only a module-level def/class, an import or a
  name of that same class body resolves, and an unshadowed builtin resolves to
  nothing. Class-sourced `calls` edges onto another class's method on Django:
  511 -> 336, of which 14 are at weight >= 0.6 (attribute calls such as
  `Manager.from_queryset`); the rest are 0.5 fan-out below the default filter.
- **Migration 36 queues a re-extract** (no schema change) so an index built
  before the Python class-body / re-export / alias extraction and the Java
  receiver / route extraction picks them up on a plain `index_project`
  (`files_changed` was 0 and the old edges stayed).
- **Python calls through a re-export reach the defining symbol.** `from pkg.forms
  import f`, `forms.f()`, `formsets.f()` and `from m import f as g` now resolve
  through the re-export chain (`from .x import f`, `from .x import f as g`,
  `from .x import *` honouring a literal `__all__`; bounded hops, cycle-safe) to
  the ONE symbol that defines `f`, so `who_calls` on a moved function lists the
  callers that still import it from the old module. A call to an aliased import
  is stored under the original name. A star import of a module without
  `__all__` brings its public names (also for `inherits` / `references`, which
  used to ignore star imports). Fewer 0.9-weight fan-out edges for names a
  package re-exports from several submodules. **Existing indexed projects:** the
  next `index_project` re-extracts Python.
- **A class used from a class body, or passed to a call, is used.** The Python
  extractor never scanned class-body statements (`input_formats = Formats()`,
  `@register(Cls)`), so a class instantiated there had no incoming edge, and a
  class handed to a call as a value (`warnings.warn(msg, MyWarning)`) left no
  ref at all. Class bodies are now scanned like a function body (the calls are
  the class's, nested defs keep their own) and a bare or dotted name given as a
  call argument becomes a `references` ref when it names a project class.
  `find_dead_code(path=django/forms)` no longer lists `DateTimeFormatsIterator`
  and `MediaOrderConflictWarning`. Module-level code still has no caller symbol.
- **`find_data_access`: `summary_only` is a summary, and a capability can be
  listed alone.** `summary_only=True` on the inventory no longer carries
  `unresolved_models` (175 KB on Django); `counts.unresolved_models` stays.
  New `path` (directory prefix or one file): only the accesses made by symbols
  under it, so the tables one capability touches are listed without the rest.
  New `include_tests` (default False, as in `find_dead_code` and
  `find_clone_clusters`): accesses from test files are left out of the
  inventory, `table=` and model modes and counted in `tests_excluded` /
  `counts.filtered_out` (a table only tests touch is not listed, or flagged
  `test_only` when declared). `qname` mode is never filtered.
- **`find_dead_code(path=...)` reports the runtime coverage of that path.** With
  runtime evidence ingested, `runtime_coverage` (also in `summary_only`) has
  `symbols_non_test` and `symbols_with_hits_non_test`, defined as in
  `get_project_overview.runtime_evidence` but counted under `path`, so one
  capability's coverage (54.8% for `django/forms`) is no longer hidden by the
  repo-wide figure (20%).
- **Smaller `analyze_impact` and `get_project_overview` payloads.**
  `analyze_impact` on a symbol now lists its depth-1 callers and callees; what
  lies beyond is counted per depth (`counts.impacted_callers_by_depth`,
  `calls_into_by_depth`; the totals and `affected_specs` still cover the whole
  cone) and `include_transitive=True` lists it all, as before. A Django function
  with 226 transitive callers: 63 KB -> 19 KB. `get_project_overview` names the
  30 most widespread structural-pattern names (non-test) and counts the rest
  (`structural_patterns_filtered_total`, `_test_only`): 20.8 KB -> 5.6 KB on
  Django. Test symbols were already out of `top_symbols`.
- **A runtime-only caller says what it is.** `ingest_traces` attributes a call to
  the nearest TRACED ancestor, so a test runner frame showed up as a direct
  caller of `all_valid`. Rows were already labelled `via_external_edge:
  runtime:flowtrace`; `who_calls` / `analyze_impact` (and `who_does_this_call`)
  now add `external_edges.runtime_only_rows` and `runtime_only_hint` (a
  runtime-only caller is the nearest traced ancestor, not necessarily the direct
  caller). Nothing was guessed away: the edges stay, labelled.
### Fixed — Java trial on Spring PetClinic

- **Java calls on a typed receiver bind to the receiver's class.** `x.m()` where
  `x` is a local, a parameter, a field or `this.field` with a declared class
  (generics stripped, import-scoped) now resolves to `m` on that class or its
  nearest indexed ancestor, at weight 1.0, and no longer fans out at 0.5 to every
  same-named method (which `who_calls` / `analyze_impact` / `quick_orient` hid:
  `Owner.addVisit` showed 0 callers while 3 existed). `symbol_ref` now carries
  `receiver='object'` and `receiver_class` for these calls. `var`, lambda
  parameters, names declared twice with different types, chains (`a.b.m()`),
  and declared types that are not project classes (library types, type
  parameters) keep the previous resolution. **Existing indexed projects:** the
  next `index_project` re-extracts Java.
- **`find_endpoints` (Spring) applies the class-level `@RequestMapping` prefix**
  (`/owners/{ownerId}` + `/pets/new`), accepts the array and named forms
  (`@GetMapping({"/vets"})`, `value = {...}`, `path = {...}`, one endpoint per
  path) and method-level `@RequestMapping(method = ...)`. A bare `@GetMapping`
  is the prefix itself. A path that is not a plain literal is not guessed.
- **`find_dead_code` (Java):** `public static void main(String[])`, methods of an
  interface that extends a Spring Data repository type (also through project
  interfaces) and `@Override` methods of a class whose base lies outside the
  project (and that no indexed base declares) are never candidates, even with
  `include_infrastructure`; counted in `filtered_out.framework_implemented`.
- **`find_data_access` (JPA):** an access to an entity also reaches the tables of
  the entities its `@OneToMany` / `@ManyToOne` / `@OneToOne` / `@ManyToMany`
  fields point to (`ref_kind` relationship, `through: "Owner.pets:jpa"`): one hop
  for reads, cascade (`ALL`/`PERSIST`/`MERGE`/`REMOVE`) transitively for writes,
  and the `@JoinTable` with the access to its owning side. Tables only reachable
  that way (pets, visits, specialties, vet_specialties) are no longer
  `unaccessed`.
- Unchanged on purpose: `propose_specs_from_codebase` already caps its list with
  `max_proposals`; no `limit` alias was added.

### Fixed — third trial findings (JavaScript CLI)

- **`new X(...)` is a call of `X`** in JS/TS/TSX: a `calls` edge from the
  enclosing symbol to the class, resolved by the same import scope as a call
  (named import, `ns.X` through a module namespace). A class built only with
  `new` (an error type thrown at every site) is no longer `not_seen` dead code.
  `who_calls`, `analyze_impact` and `find_dead_code` all see it. Python `X()`
  already made a `calls` edge; Java `new X()` makes a `references` edge (dead
  code sees it, `who_calls` does not) and is unchanged.
- **`find_dead_code` never lists module symbols** (`lib.detect`) as candidates,
  so they no longer appear in the runtime tiers or `rescued`.
- **Generated / vendored code is skipped by default**: directories named
  `vendor`, `third_party`, `dist`, `build`, `out`, `coverage`, and JS bundles
  (`*.min.js`, `*.bundle.js`, `*.bundle.mjs`, or a JS file with a line over
  2000 chars in its first 2 KB). `index_project` reports `generated_skipped`
  `{files, paths (max 10), hint}`. Opt out with `index_project(
  include_generated=True)`, or re-include one path with `!vendor/` in
  `.livespec.toml` `[index].ignore` (a `.gitignore` that speaks about the
  directory's contents is honoured too). **Existing indexed projects:** the
  next `index_project` drops those files and their symbols, edges and runtime
  hits (the state db shrinks); runtime-coverage ratios change accordingly.
- **Middleware errors are the standard object.** The unknown-parameter and
  plugin-blocked errors were returned as a list of raw dicts that FastMCP
  serialised into one text block (`[{"type":"text","text":"{...}"}]`); the text
  is now the `{error, isError, hint}` object itself.
- Not reproduced: an exported JS function with no callers missing from
  `find_dead_code`. With the trial's exact steps it is listed (ESM `export`
  needs `include_public=True`; CommonJS exports carry no visibility mark and
  are listed by default). Locked by a test.

### Added — second trial findings: `find_dead_code(path=)`, coverage denominator, stale evidence

- **`find_dead_code(path=<file or directory>)`** — workspace-relative, POSIX,
  same prefix semantics as `find_clone_clusters(path=)`. Candidates, the runtime
  tiers, `filtered_out`, `by_kind` / `by_top_dir`, `count` and the `not_swept`
  hints cover only symbols defined under it; callers outside it still count. A
  path matching no indexed file is an `mcp_error` with a hint. The payload
  echoes `path`.
- **Coverage denominator.** `get_project_overview`'s `runtime_evidence` gains
  `symbols_non_test` (functions and methods outside test paths) and
  `symbols_with_hits_non_test`, so coverage is one number over the other.
- **Stale runtime evidence.** Migration 35 adds `runtime_source.index_run_id`
  (the latest index run that changed files when the trace was ingested;
  existing rows are backfilled from `ingested_at`). A `find_dead_code`
  `runtime.rescued` entry gets `stale_evidence: true` and `sources` when every
  source with a hit on it predates the latest run that changed any file, with a
  `stale_evidence_hint` ("re-trace or remove these sources: …");
  `quick_orient` adds `runtime_stale_evidence` / `runtime_stale_sources` on a
  symbol nothing calls. The rescue is kept, only marked. The rule is coarse by
  necessity: the finer one ("a former caller's file changed") cannot be asked
  once the caller's re-extract has dropped its runtime edges.

### Fixed — Java members the source never spells out

- **Records are classes with accessors.** `record Car(String make, int year)` is
  a `class` symbol and each component gets a method symbol (`Car.year`, on the
  component's line, `public`) unless the body declares one. A record's own
  methods used to hang off the file, and calls made in it had no caller.
  `Car::year` and `car.year()` now resolve.
- **Lombok accessors.** `@Getter` / `@Setter` / `@Data` / `@Value` on a class or
  `@Getter` / `@Setter` on a field (file imports `lombok`) yield `getX` / `isX`
  (primitive `boolean`) / `setX` at the field's line: no setter for a final field
  or under `@Value`, none for a name the class declares, `AccessLevel.NONE` and
  static fields skipped. `@ToString` / `equals` / `hashCode` / `@Builder` are NOT
  modelled. Generated members carry `livespec:generated:<record|lombok>` in
  `decorators` (no migration); `find_dead_code` skips them unless
  `include_infrastructure=true`, and a call on another object
  (`model.getList()`) is never drawn to the caller's own generated getter by the
  same-file/lexical preference.
- **`this::m`, `this.m()` and a bare `m()` in a constructor or initializer** (the
  source symbol is the class) resolve on the enclosing class, then its indexed
  ancestors (`domain/hierarchy.py`), then the class it is nested in (1.0 own,
  0.9 inherited), before any name fallback. Java `m()` / `this.m()` now carry
  receiver `self`, so they reach methods only.
- **`src/main/java/<pkg>` and `src/test/java/<pkg>` are one package.** Same-package
  type resolution compares the `package` declaration inside one build module
  (not the directory) and prefers the definition under the caller's own source
  root when both exist.

### Fixed — `super()`, overrides, same-name symbols, barrels (resolver and extractors)

- **`super().m()` / `super(Cls, self).m()` / `super.m()` / `super(...)`** (Python,
  TS/JS, Java `super.m()`) resolve to `m` on the nearest indexed base of the
  enclosing class, left-to-right depth-first over the `inherits` edges (not C3:
  it can differ from Python's MRO only for a diamond whose shared ancestor also
  defines `m`). No indexed base defining it, or `super(Other, self)` naming
  another class: no edge. The builtin `super()` call itself no longer resolves
  to a project symbol named `super` (Django's `BlockNode.super`); `x.super()`
  still resolves normally.
- **Overrides are reported.** `analyze_impact` on a method adds
  `overriding_methods` (bounded by `limit`; each `qualified_name`, `file_path`,
  `start_line`, `calls_super`, `depth`), exact `counts.overriding_methods` and
  `overrides` (the base method); `quick_orient` adds `overridden_by` (count) and
  `overrides`. Derived from `inherits` edges + class membership
  (`domain/hierarchy.py`); with no overrides the payloads are unchanged.
- **Instance dispatch.** `c = Child(); c.m()` (also `c: Child` parameters) resolves
  to the most-derived `m` on `Child`'s own MRO (weight 0.9) instead of every
  same-named method; a name bound twice, or a class that is not one project
  class, keeps the name-based path.
- **Edges bind by span.** A ref belongs to the symbol whose line span contains
  it, not to "the" symbol of its qualified name: overloads, anonymous classes,
  enum-constant bodies, same-named local classes and a function defined in both
  branches of an `if` no longer pile their edges on one row (gson: 19 of 565
  `references` edges sat on a symbol that never mentions the target; 55 type uses
  on the wrong overload). A reference to a name defined more than once gets ONE
  target: the first overload of a method, the definition in scope at the line for
  a class/function.
- **Java `enum` and `@interface`** are indexed (kind `class`, like Rust's enums;
  enum methods are `method`s) and `enum X implements Y` yields `inherits`. TS
  `enum` and non-object `type` aliases are symbols too (`class` / `type_alias`;
  they carry no schema).
- **TS imports.** Barrel chains (`export * from`, `export { X } from`,
  `export { X as Y } from`) are followed up to 5 hops with cycle protection to
  the single defining symbol (`domain/ts_modules.py`); `import { A as B }` binds
  `A` for type refs and calls. Java `Type::method` references and a nested type
  imported directly (`import a.Outer.Inner`) or through its outer class resolve.
- Migration 34 adds `symbol_ref.receiver_class` and queues a re-extract.

### Fixed — a rebound parameter is not an evident class

- `def f(tk=None): if tk is None: tk = NullTimeKeeper(); tk.timed()` no longer
  resolves only to `NullTimeKeeper.timed`: an unannotated parameter holds what the
  caller passed, so it is of evident class only once a direct statement of the body
  (not inside if/try/loop/with) rebinds it, before any other mention
  (`def f(t): t = Template(t); t.render()`). Otherwise the call falls back to
  name-based resolution (Django `setup_databases -> TimeKeeper.timed` is back).
  Annotated parameters and plain locals are unchanged.
- Java `Type::member` naming one project class that, with every ancestor indexed,
  defines no `member` (Lombok getter, record accessor) adds no edge; a class with
  an unindexed or library ancestor keeps the name-based fallback.

### Changed — `ingest_traces` ignores order-impossible spans

- A span whose `enter` is read before its parent's `enter` in the same trace
  file (`skipped.parent_not_yet_entered`), or that enters after its parent had
  exited on the same thread (`skipped.parent_already_exited`; not applied to
  Node, whose continuations outlive their parent), no longer creates a
  caller → callee edge and no longer counts as a hit, so it cannot rescue a
  symbol from `find_dead_code`. New payload keys `discarded_spans` (exact) and
  `discarded_note` (only when non-zero). Older FlowTrace versions wrote such
  spans for a `__repr__` they ran themselves and for generator frames. A parent
  in another file (`caller_not_in_traces`, multi-process) is unchanged; a missing
  `exit` never makes a parent "exited". Spans nested under a discarded span keep
  their evidence. Exit-time artifacts (`repr(result)`, `str(exc)`) are
  indistinguishable from a real call by order and are not filtered.

### Added — clone clusters (`find_clone_clusters`)

- `find_clone_clusters(min_size=2, threshold=0.80, path=None,
  include_tests=False, limit=50, cursor=0, summary_only=False)` — new core
  tool (42 → 43 core, 57 → 58 total). Clusters of functions/methods whose
  bodies are identical after identifier normalisation (level 0) or similar
  above `threshold` (level 1, winnowed fingerprints), built from the
  fingerprints `search_similar` already caches: bucket by structural hash,
  candidate pairs by shared winnowed hashes, then verify — never all pairs.
  Each cluster names a `representative` (most callers, then non-test /
  shortest path, then lexical) with span, and every other copy is `identical`
  or a bounded diff summary (counts + capped excerpt); no body is returned.
  Ordered by `lines_saved`; `totals` are exact across pages and
  `summary_only`. Trivial bodies, build/vendored/generated paths and tests are
  excluded (tests via `include_tests=True`), counted in `filtered_out`.
- `get_symbol_source` / `read_unit` add a `clones` note when the symbol has
  identical copies in the fingerprint cache.
- `quick_orient` accepts an indexed file path and returns that file's
  `outline`; classes carry an `outline` of their members.
### Added — data-access map: which code touches which table

- `find_data_access(table=None, qname=None, access=None, include_callees=False,
  include_callers=False, limit=200, cursor=0, summary_only=False,
  include_system=False, unresolved_cursor=0)` — new core tool (42 → 43 core,
  57 → 58 total), in its own module `tools/data_access.py`. Three modes:
  `table=` (any case, schema optional) lists who reads, writes or defines it,
  grouped by kind with `file:line` and mechanism; `qname=` lists the tables a
  symbol touches (every row with `file:line`), and `include_callees=True` also
  those reached through its callees (3 hops, call edges of weight >= 0.6), each
  row naming the callee in `via` (`include_callers` is the deprecated old
  spelling of the same thing, which never followed callers; it still works and
  the payload says `deprecated`); with neither, the table inventory with exact
  read / write / ddl counts, joined with tables declared in indexed `.sql`
  files **and in code** (`ok` / `undeclared` / `unaccessed`; `declared_in` +
  `declared_source`: `sql_file` | `code`). Unknown table or access kind:
  `did_you_mean`; a `table=` that is no table but an ORM model name is answered
  with that model's accesses (`mode: model`, `matched: model`).
- Read at index time, no annotation, for Python, TypeScript/JavaScript and
  Java. SQL and JPQL in string literals (multi-line, f-string / template holes,
  `+` concatenation, module / class SQL constants counted where used) through a
  purpose-built lexer (`domain/sql_access.py`, on the `sql_schema.py` tokenizer):
  SELECT / JOIN read, INSERT / UPDATE / DELETE / MERGE / REPLACE write,
  CREATE / ALTER / DROP TABLE ddl; CTE names are not tables, subqueries and
  `INSERT ... SELECT` are followed, and prose that merely contains "from" or
  "update" yields nothing (a statement shape is required). ORM shapes:
  SQLAlchemy (`session.query`, `select/insert/update/delete`, `session.add`,
  `__tablename__`, `Table(...)`), Django (`Model.objects`, `Meta.db_table`,
  `<app>_<model>` convention marked `convention`), Prisma, Knex, Supabase,
  TypeORM, Sequelize, JPA / Spring Data (`@Entity` / `@Table`,
  `EntityManager`, `@Query`, repository method prefixes). A table is never
  invented: an access whose model has no statable table is `confidence:
  unresolved` and listed under `unresolved_models`, each with the `file:line`
  of its accesses (up to 20 per model, `accesses_more` counts the rest; paged
  by `limit` / `unresolved_cursor`).
- Recall (validated on real repositories; precision kept): SQL held in a
  module / class constant is attributed to each function of the file that uses
  it (an execute-like call, an f-string, a `+`), at the line of the use, and
  a multi-statement script gives one access per statement; a constant imported
  with `from .schema import NAME` / `from pkg.schema import NAME` is followed
  one hop (Python; resolved after indexing from the defining file, so editing
  only that file updates the rows); a string variable assigned once in a
  function (`+=` appends) is read through in a later `execute(base + where)` or
  as a subquery in another variable — one assigned twice, in a loop, or from a
  parameter yields nothing. A `CREATE TABLE` in code (Python, TS/JS, Java, a
  Knex `createTable`) declares the table, at the line of the statement or
  constant, even when no code runs it. Flask-SQLAlchemy `db.Model` classes
  without `__tablename__` get the CamelCase → snake_case name
  (`confidence: convention`), only where `db = SQLAlchemy()` from
  `flask_sqlalchemy` is seen in the project; plain declarative models stay
  unresolved; a subclass without a key of its own shares its parent's table.
  SQLAlchemy 2.0: `select(...).select_from(Model)`, `db.get_or_404(Model, id)`,
  `session.get_one`, `session.add(self)` in a model, and write-only / dynamic
  collections (`self.tasks.select()`, `user.posts.select()`,
  `self.following.add(x)` → the association table) when the relationship
  declares its target class (`so.WriteOnlyMapped['Task']`,
  `relationship('Task', lazy='dynamic')`), on `self` inside the declaring
  class or on any receiver when exactly one class declares that attribute.
  Catalogue tables (`sqlite_master`, `information_schema.*`, `pg_catalog.*`)
  carry `system: true` and are left out of the inventory unless
  `include_system=True` (`counts.system_tables_hidden`). Not seen, counted where
  cheap: table names built at run time (`counts.skipped.dynamic_table`); never
  seen: SQL passed through a parameter, ORM calls on an untyped receiver,
  `select(cls)`, a constant re-exported through a package `__init__`.
- Storage: migration 31 adds `data_access`
  (symbol-bound, cascades on re-extract) and `data_model`; migration 33
  recreates both (derived data) with the wider shapes above (new `data_model`
  roles and columns; `data_access` rows derived after indexing for imported
  constants and collections); existing indexes re-extract on their next
  `index_project`. ORM rows are re-resolved against model declarations, and the
  derived rows rebuilt, on every run that changed a file.
### Added — native `inherits` / `references` edges (Python, TypeScript/TSX, Java)

- livespec's own extractors now emit `inherits` edges (class -> each base
  class / implemented or extended interface: Python bases incl. dotted names
  and `Generic[T]`-style subscripts, skipping `object` and keyword arguments;
  TS `extends` / `implements` / interface `extends`; Java `extends` /
  `implements`) and `references` edges (enclosing function, method or class ->
  a class / interface / object-type alias named in a parameter, return,
  variable or field annotation, a generic argument, an `isinstance` /
  `instanceof` target, an `except` / `catch` type, Java `throws`, TS `as` /
  `satisfies`). They ride the existing pipeline: refs go into `symbol_ref`
  (`ref_type` `inherit` / `type`), `_resolve_refs` resolves them and writes
  edges with the same upsert, so an `external:graphify` or `runtime:flowtrace`
  row for the same (src, dst, type) is reclaimed by `livespec`. Resolution is
  stricter than for calls: a type name the file neither imports nor declares
  produces no edge (a builtin or a library type that shares a project class's
  name must not keep that class alive). Only names that resolve to an indexed
  type-like symbol produce an edge; enums and non-object type aliases are not
  indexed symbols in TS, so they get none.
- Migration 30 (`inherit_reference_refs`, no schema change) queues the one-time
  re-extract so existing indexes pick the edges up on their next
  `index_project`. Downgrading: re-index with `force=True`.
- Python type refs and scoped calls resolve an import to the ONE indexed module
  it names (relative dots counted from the importing file, whole dotted
  segments, a re-export followed to the single symbol it binds), instead of
  matching the module's name anywhere in a qualified name. `import typing as t`
  no longer reaches a project `Tuple` because a directory is called `typing`;
  `from .blueprints import Blueprint` no longer reaches every `Blueprint`; and
  the typed edges no longer depend on indexing order. An ambiguous import emits
  no edge. Migration 32 (`python_import_scopes`, no schema change) queues a
  re-extract so `symbol_ref.scope_module` keeps relative imports' leading dots.
- `find_dead_code`: a symbol with an inbound `inherits` or `references` edge is
  no longer a candidate (as `corroborate_with` already did for ingested ones).
  The payload gains `kept_alive_by_edge_type` (+ `_hint`) counting what they
  kept alive; absent when none. Measured on livespec itself: 448 `references`
  edges, 0 `inherits` (every base class in the repo is external), and 219 -> 206
  candidates with every filter off.
- `analyze_impact` (symbol): depth-1 rows carry `edge_type`
  (`inherits` / `references` / `calls`), and `direct_dependents_by_edge_type`
  appears when any direct dependent is not a plain call. Subclasses,
  implementors and users-as-a-type are in `impacted_callers` as before. The
  existing keys are unchanged.
- `who_calls` / `who_does_this_call` keep counting invocation edges only; the
  new edges are reported under `excluded_by_edge_type`, and `edge_types=` widens
  them. `quick_orient`'s top callers/callees likewise count invocations only and
  report the rest under `excluded_by_edge_type`.
- Graph: when `symbol_edge` holds several rows for one (src, dst) pair (a
  function that calls a class and also names it in an annotation), the graph
  keeps the invocation edge instead of whichever row loaded last.
- PageRank and every other whole-graph metric now see these edges, so rankings
  shift on indexes that have them (no test pinned a ranking; `bench/` baselines
  are untouched and predate the edges).
- Graphify corroboration is no longer needed for these two gaps in Python,
  TS/TSX and Java; SKILL.md and both AGENT_PLAYBOOK copies say so.

### Added — runtime evidence from FlowTrace traces

- `ingest_traces(trace_path=None, dry_run=True, remove=False)` — new core tool
  (41 → 42 core, 56 → 57 total). Reads a FlowTrace schema v2 trace
  (`flowtrace.jsonl`; one file, a list, or a directory of `*.jsonl`), streamed
  line by line, and resolves each `enter` event to a symbol livespec already
  indexed: by `file` + `line` when the trace carries them (exact path, else a
  unique path-suffix match; the method name must agree with the symbol at
  that line), otherwise by method + class + module, only when that names
  exactly one symbol. Nothing is guessed and no symbol is created; everything
  else is counted under `unresolved` by reason, with samples.
- Observed caller → callee pairs are written to `symbol_edge` as `calls`
  edges with `origin='runtime:flowtrace'` (INSERT OR IGNORE — an edge the
  resolver derived is never re-tagged, and the resolver reclaims a runtime row
  it later derives). `who_calls` / `who_does_this_call` mark them with
  `via_external_edge: "runtime:flowtrace"`; the `external_edges` block names
  the origin and, after a re-extract dropped evidence, reports it under
  `stale` (`evidence_lost`). The payload separates `edges_to_add` (calls the
  static graph lacks: dynamic dispatch, DI, reflection) from `already_known`.
- `find_dead_code`: once traces are ingested, a candidate that was seen
  running is dropped and counted in `runtime.rescued_by_runtime`, and every
  remaining candidate carries `runtime: "not_seen"` (a traced run reached its
  file and never executed it) or `"no_evidence"` (no trace touched its file),
  with exact per-tier counts in `runtime` independent of pagination. With no
  traces ingested the payload is byte-for-byte what it was. Candidate order is
  unchanged.
- `quick_orient` gains `runtime_calls`, and `get_project_overview` and the
  `project://index/status` resource gain `runtime_evidence`
  (`trace_files`, `symbols_with_hits`, `last_ingested_at`) — all only on an
  index traces were ingested into.
- Migration 29 (`runtime_evidence`): `runtime_source` (one row per ingested
  trace file: path, content hash, what it contributed), `runtime_hit`
  (per-symbol call counts per source, first/last ingest time) and
  `runtime_edge` (observed pairs per source). Evidence is keyed by source
  file, so re-ingesting a file (same path, or same content under another
  path) replaces what it contributed instead of double-counting, an edge only
  that file supported is retracted, and `remove=True` deletes exactly this
  origin's edges, hits and provenance. Everything cascades from `symbol`:
  re-indexing a changed file drops the evidence for its symbols, by design.
  New empty tables; no re-extract.
- `ingest_external_graph(remove=True)` no longer takes an edge out of the
  graph when a trace also observed it: the pair is re-asserted under the
  runtime origin.
- `index_project`'s `external_edges_stale.hint` names `ingest_traces` when the
  run dropped runtime edges.
- `bench/ecosystem.py`, `bench/results-ecosystem.json`: reproducible benchmark of index + FlowTrace
  runtime evidence + payload proxy on pinned click and flask (see `bench/README.md`).

### Changed

- `resolve_location`'s query moved to `domain/location.py` (shared with the
  trace resolver). Payload unchanged.

### Fixed — first end-to-end trial on a Flask app

- `find_endpoints`: Flask routes list every method (`http_methods`; `http_method` stays the first), the blueprint prefix from a literal `url_prefix` (registration wins over the `Blueprint(...)` one; ambiguous or non-literal leaves the path as written; `http_path_prefix` when applied), and `http_framework` from the router's constructor or the imports, no longer a `fastapi` guess.
- `find_dead_code`: `@obj.something` registrations (e.g. `@login.user_loader`) count as infrastructure; with `include_infrastructure` they get runtime tier `registered_by_decorator`, never `not_seen`. `runtime.rescued` names the symbols the traces rescued.
- `find_data_access`: a `select()` / `.join(Owner.coll)` through a many-to-many collection reads its association table too.
- `ingest_traces(remove=True, trace_path=...)` removes only the named sources (no `trace_path`: all, as before).
- An unknown tool parameter is an `mcp_error` with `hint` (accepted/required names) and `did_you_mean`.
- `.mcp-docs/.gitignore` (`*`) is written when absent.

## [0.37.0] - 2026-11-26

### Added — spec verification and staleness

- `livespec verify` records, per requirement and implementing symbol, the commit, what checked it (`test`, `reviewer`, `verifier`), its evidence and the symbol's body and signature hashes, in `openspec/verifications.json` (committed with the code).
- `livespec stale` lists the requirements whose implementing code changed since they were checked, and exits 1 while any is: a CI job holds a merge to it (`docs/verification.md`). `--strict` counts the never verified, `--require-test PRIORITY` demands a test for a priority.

## [0.36.0] - 2026-11-01

### Fixed — a range that edits a spec's definition touches that spec; the PR comment sees the specs

- The "Livespec — Spec impact" PR comment said "No tracked specs are touched
  by these changes." on a PR that added scenarios to
  `openspec/specs/indexer/spec.md` and `openspec/specs/analysis/spec.md`, and
  again on one that changed `extractors.py`, `indexer.py` and `rag.py`. Two
  causes:
  - `scripts/pr_diff_impact.py` indexed the repository without importing its
    specs (this repo has no `.livespec.toml`, and the script never ran even
    the `[specs]` sync `index_project` runs), so the index it built held 0
    specs and 0 links: nothing could be touched. It now imports specs after
    indexing — `[specs]` in `.livespec.toml` when set, else the conventional
    `openspec/` tree — which also creates the `@spec:` annotation links. On
    the second PR's range the comment now lists 10 specs reached through the
    changed code.
  - Only code was traced to specs. `git_diff_impact` gains
    `spec_definitions_changed` (and `counts.spec_definitions_changed`): each
    requirement of `openspec/specs/**/spec.md` the range added, modified
    (title, prose or a scenario) or removed, read from git, so it counts even
    if the index never imported the spec. `affected_specs` keeps its meaning
    (reached through code). `compute_diff_spec_impact` (explorer, PR comment)
    marks each touched spec with `via` (`definition`, `code`), adds
    `definition_change` / `definition_path`, and reports `specs_indexed`.
- The comment says how each spec was touched (a `How` column), and when
  nothing is touched it says whether the index holds no specs at all instead
  of "No tracked specs are touched".

### Changed — faster indexing and a CLI that does not load the server

- `livespec --version`, `index`, `status` and `grammars` no longer import the
  MCP server. The FastMCP app (middleware, every tool module) moved to
  `livespec_mcp.app`; `livespec_mcp.server.mcp` is built on first access, so
  `livespec`, `livespec serve`, `from livespec_mcp.server import mcp` and
  `fastmcp.json`'s `server.py:mcp` work as before, and the console entry
  point is still `livespec_mcp.server:main`. `livespec --version`
  1.86 s → 0.11 s, `livespec status` 2.03 s → 0.21 s (median of 3).
- Python extraction walks less: the nested imports and the classes the enum
  scan needs come from one walk over statements only (it used to be two full
  `ast.walk`s per file), and call collection iterates child nodes without
  `ast.iter_child_nodes`' generators or the `ctx` leaves. Extracting the 236
  Python files of a mid-size repo: 3.76 s → 2.41 s.
- SQLite writes are batched with `executemany` inside the same transaction:
  a file's symbols, parent links, refs and routes; every resolved edge; and
  the chunk rebuild, which reads the project's chunks once instead of one
  SELECT per symbol and flushes queued inserts before each DELETE so rowids
  come out the same.
- Fresh `livespec index` of that repo (268 Python + JS/TS files):
  8.98-9.42 s → 5.90-6.42 s; of livespec itself 4.86 s → 2.64 s (median of 3,
  two series on a shared machine). The index is identical: every table,
  dumped row by row with ids and the FTS content, matches the one built
  before the change, on a fresh index of both repositories and on an
  incremental re-index after a file edit and a deletion.
- Not changed: a Python symbol's `body_hash` is still seeded from
  `ast.dump`. Under cProfile it looked like 3.7 s; unprofiled it is 0.82 s of
  that repo's index, and a memoised clone of `ast.dump` measured slower, so
  stored hashes (generated docs' drift check, the fingerprint cache) keep
  their values.

### Fixed — an attribute call links to a function only on evidence about its receiver

- The resolver linked `X.f()` to every project symbol named `f`, whatever `X`
  was. On a mixed Python + TypeScript repo (~4.6k symbols) its one
  module-level `join` collected 457 callers, two of them real: every
  `"\n".join(...)`, `os.path.join(...)`, `sep.join(...)` and TypeScript
  `parts.join(", ")`; it ranked first in `get_project_overview`. Now the
  extractors record what the receiver is (`symbol_ref.receiver`, migration
  28, which queues a re-extract): a literal (`"".join`, `[a].map`,
  `"x".to_string()`) emits no ref at all; a receiver rooted in an imported
  name (`import pkg.mod as m; m.f()`, `from pkg import mod; mod.f()`, an
  import inside the function, `import * as m`) is scoped to the module it
  names; `self.f()` / `cls.f()` / `super().f()` / `this.f()` and any other
  object reach **methods only**, and `self.f()` in a Python class with no
  declared base only that class's own. A method matched on an object of
  unknown type keeps weight 0.6 at most (still shown at the default
  `min_weight`; `min_weight=0.7` hides it): livespec infers no types.
  A call by bare name (`join()` after `from pkg.mod import join`) resolves as
  before. Receivers are classified for Python and JS/TS; other tree-sitter
  languages only drop literal receivers.
- A call never crosses language families: a JS/TS call site no longer links
  to a Python function of the same name (2,728 of 29,363 call edges on that
  repo did).
- Measured: that repo 29,363 → 16,195 call edges, `who_calls
  src.cauce.isolate.join` 457 → 2 (the two real callers), the top symbol of
  the overview is no longer `join`; livespec itself 4,265 → 3,863 call
  edges, 69 → 0 cross-language.

### Fixed — `find_orphan_tests` reports tests, not the helpers beside them

- Every function and method in a test file was a candidate, so fakes,
  helpers, fixtures and nested closures (which call no production code by
  design) came out as `no_outgoing_calls` orphans: 203 of 219 rows on the
  repo above. Only what the runner collects is a candidate now: pytest and
  unittest `test*` functions at module level and `test*` methods of a class
  (never a `@pytest.fixture`, never a nested function), Go
  `Test`/`Benchmark`/`Fuzz`/`Example`, a JUnit/TestNG `@Test`-style
  annotation or JUnit 3 `test*` method, PHPUnit/minitest `test*`, Rust
  `#[test]`, and a JS/TS function passed to `test(`/`it(` by name. New payload
  field `test_helper_symbols_skipped`; `test_function_symbols` counts tests
  only. A JS/TS test file whose named functions are all helpers (its tests
  are anonymous callbacks) is reported in `test_files_without_symbols`.
  Measured: 218 → 28 orphans on that repo, 46 → 18 on livespec. The rest are
  real tests that call no project function (they read files, run a
  subprocess or check constants); the call graph cannot say what they
  exercise.

## [0.35.0] - 2026-10-29

### Added — livespec tells cauce how to use it

- `plugin/.claude-plugin/plugin.json` carries a `cauce` block (format 1): what
  each tool is for and the line a cauce worker gets per kind of work
  (`implement`, `refactor`, `test`, …). cauce reads it from the installed
  plugin when it plans a task, so a livespec update changes what its workers
  are told with no cauce release. Words only: which servers a worker gets and
  every guard stay in cauce. Claude Code ignores the key (`claude plugin
  validate` warns about it).

## [0.34.0] - 2026-10-27

### Fixed — a `group_db` set after first use is honoured

- `get_state` now compares the cached workspace state's `db_path` with the one
  `.livespec.toml` resolves to on every call and, when they differ (a
  `[workspace] group_db` added, changed or removed since the state was
  cached), stops that workspace's watcher, closes the old connection and
  opens the new database. Before, a workspace used before `.livespec.toml`
  existed kept writing through the cached connection to `.mcp-docs/docs.db`
  while `index_project` reported the new `group_db`: the shared DB stayed
  empty and `find_legacy_flows` answered `grouped: false, group_db: null`.
  If the new database cannot be opened the old state is kept.

### Fixed — specs imported after indexing link their annotations

- `sync_openspec`, `import_specs_from_markdown` and the `[specs]`
  `sync_from` / `openspec_dir` re-import of `index_project` now re-scan the
  `@spec:` annotations once the specs are written, and report it as
  `spec_links_created` in the import result (`specs.spec_links_created` for
  `sync_openspec`). Before, an annotation indexed while its spec did not exist
  yet matched nothing, and an incremental `index_project` with no changed file
  skips the scan, so the order index, then sync left every new spec at 0
  symbols until `index_project(force=True)`. On livespec itself the ten
  `schemas-*` ids go from 0 to 27 links in that order.
- `git_diff_impact` now carries its `@spec:schemas-schema-impact-of-a-diff`
  annotation on a line of its own: written mid-sentence it linked nothing,
  because annotations are read only at the start of a line.
- `plan_schema_change(apply=True)` refusing a stale target names each file
  once: a TS interface and its Zod schema in one file listed it twice.

### Added — virtual schema-first, phase 3: coordinated cross-repo schema edits

- Phase 3 of 3 turns *what breaks if I change this field?* into *what exactly
  do I write in each repository?*. The OpenSpec change `virtual-schema-first`
  gains `Coordinated schema change plan` and `Applying a schema change plan`
  and is **archived**: `openspec/specs/schemas/spec.md` now holds all ten
  `schemas-*` requirements, so their ids are real specs after `sync_openspec`.
  No migration (27 is still the last): fields are placed by re-parsing each
  declaration's file, not by stored spans.
- New core tool **`plan_schema_change(entity, change, field, new_name=None,
  new_type=None, optional=None, nullable=None, apply=False,
  apply_workspaces=None, max_depth=3, limit, cursor, summary_only)`** (40 → 41
  core, 55 → 56 total). `change` is `add` (needs `new_type`), `remove`,
  `rename` (needs `new_name`), `retype` (needs `new_type`) or `optionality`
  (needs `optional`, `nullable` or both).
  - `declarations`: every declaration of the entity in the group (home
    project first; Pydantic, dataclass, TS interface and object type, Zod,
    SQL `CREATE TABLE`), never paged, each with its `action` and a `status`:
    `edit` with `edits` (`file`, 1-based inclusive `start_line` /
    `end_line`, the exact `old_text` and the proposed `new_text`), `none`,
    `manual` with a one-sentence `reason` (an inherited field, a field not at
    its indexed line, an optional non-nullable Python field, a rename whose
    side already holds both names, ...), or `stale` when the file changed
    since indexing, is missing or resolves outside its project root.
  - Each side keeps its spelling: one rename writes `contact_email` in
    Python and SQL and `contactEmail` in TypeScript and Zod. A Pydantic
    `Field(alias=...)` is renamed by rewriting the alias; a missing Python
    import (`from uuid import UUID`, ...) is added; a side whose type already
    carries the new one on the wire (a TS `string` for `uuid`) needs no edit.
  - A `CREATE TABLE` edit carries `migration_hint`, a PostgreSQL `ALTER
    TABLE ...` statement. It is text for a person and is never written.
  - `readers`, `by_project` and `counts` (`declarations`, `to_change`,
    `edits`, `manual`, `stale`, `files`, `readers`, `endpoints`, `tests`,
    `symbols`) are exact; the readers are `schema_impact`'s for the same
    change, paged by `limit` / `cursor` and dropped by `summary_only`.
  - Nine types can be written: `string`, `int`, `float`, `decimal`, `bool`,
    `datetime`, `date`, `uuid`, `json`. `list`, `ref`, `enum` and `unknown`
    are an `mcp_error` (a hand edit; `schema_impact` still gives the impact).
    So are an unknown entity, change kind or field, a missing argument,
    `optional` / `nullable` with `remove`, `rename` or `retype`, and
    `apply_workspaces` without `apply=True`.
- **Read-only by default; `apply=True` writes.** The edits of the projects
  in `apply_workspaces` (default: the calling workspace; each entry must be
  a project root in scope, else an `mcp_error` with `did_you_mean`) are
  written; everything else is listed under `apply.not_applied` with its
  reason (`outside apply_workspaces`, or the manual reason). The whole apply
  is refused, with nothing written, when any file it would write is stale,
  missing, outside its project root or no longer takes its edits. Each file
  is hashed again right before it is replaced through a temp file and
  `os.replace`; its mode and line endings are kept, no file is created, and
  nothing is re-indexed: `apply.reindex` lists the roots to index again. A
  write that fails after the first names the files already written.
- **A second sanctioned write into a project.** `CHANGESPEC.md` via
  `record_track` was the one file livespec writes into a repository;
  `plan_schema_change(apply=True)` is the second, and it only rewrites
  existing schema declaration files, inside `apply_workspaces`, when each
  still hashes as indexed.

### Added — virtual schema-first, phase 2: cross-repo schema impact

- Phase 2 of 3 answers the question after "do these declarations still
  agree?": *what breaks, here and in the other repositories, if I change this
  field?* Same OpenSpec change `virtual-schema-first`, now eight requirements
  (new: `Cross-repo schema impact`, `Schema impact of a diff`), still open
  until phase 3. No migration.
- New core tool **`schema_impact(entity, change, field, new_name=None,
  new_type=None, max_depth=3, limit, cursor, summary_only)`** (39 → 40 core,
  54 → 55 total). `change` is `add`, `remove`, `rename` (needs `new_name`) or
  `retype` (needs `new_type`, one of the 13 neutral types). `field` matches a
  declaration's field by its convention-free key or its name as written, so
  `avatar_url` = `avatarUrl` and a Pydantic attribute matches as well as its
  alias.
  - `declarations`: every schema bound to the entity in scope (every project
    of the `group_db`, home project first), each with project, file, line,
    flavor, the matched field (or `null`) and one action: `add` / `present`,
    `remove` / `absent`, `rename` / `both_present` / `renamed` / `absent`,
    `retype` / `compatible` / `absent`. `compatible` means the side already
    carries the new type on its own wire (a TypeScript `string` for `uuid`).
  - `readers`: one row per symbol, with project, file, line, `role`
    (`endpoint` with `http_method` / `http_path`, `test`, or `symbol`), `via`,
    `depth` and `reads` (the declarations it reaches). Three channels, tagged
    in `via`: `graph`, the backward call cone up to `max_depth` over the union
    of the group's graphs, so a frontend `fetch` reaches the backend handler
    through its HTTP route; `schema_binding`, symbols bound with `@schema:`
    that are not schemas; and `spec:<id>`, symbols linked to a Spec that one
    of the declarations is linked to, so mirrored `xrepo-*` ids join
    repositories. Readers are per declaration, not per field.
  - `by_project` and `counts` (`declarations`, `to_change`, `both_present`,
    `readers`, `endpoints`, `tests`, `symbols`) are exact; `limit` / `cursor`
    page the readers and `summary_only` drops them. A `hint` says when the
    workspace has no `group_db`, or when no call edge reaches the declarations
    (TypeScript, Zod and SQL schemas are used in type positions, which are not
    call edges; it points to `grep_in_indexed_files`).
  - Errors are `mcp_error`s: an unknown entity, an unknown change kind, a
    `new_type` outside the neutral types and a field no declaration holds
    carry `did_you_mean` when a close name exists; `rename` without `new_name`
    and `retype` without `new_type` are errors too.
- **`git_diff_impact` gains a `schema_impact` key and
  `counts.schema_entities`**, only when a changed symbol is a schema
  declaration bound with `@schema:`; any other diff returns the same payload as
  before, key for key. One entry per entity: the changed declarations with
  their `field_changes` read from git at base and head (`added`, `removed`,
  `retyped`, `modified`; a rename shows as `removed` + `added`), the actions
  the other declarations need, reader counts per project plus a sample of 5
  readers per project (dropped by `summary_only`), and `follow_up`
  `schema_impact(...)` calls.
- `analyze_impact` does not follow schema links (phase 1 left this open):
  `schema_impact` is the explicit path from a field change to its readers, and
  schema links still add no call-graph edges.

### Fixed — schema extraction (phase 2)

- SQL: a backslash-escaped quote inside a string literal (`'it\'s'`, the
  MySQL / MariaDB default and Postgres `E'...'`) no longer ends the literal, so
  the `CREATE TABLE` statements after it are no longer lost. A doubled `''`
  still escapes a quote, and a literal the escape reading never closes is read
  the standard way: a file is read as standard SQL (backslash is a plain
  character, so `'C:\'` is complete) and re-read with backslash escapes only
  when a literal never closes; Postgres `E'...'` always escapes.
- Pydantic: a field declared with `Field(..., alias='<literal>')`, as its
  value or inside `Annotated[...]`, is matched by its alias, the wire name, so
  `schema_drift` no longer reports a false `missing_field` against the
  frontend's or the table's spelling. `alias_generator`, `validation_alias`,
  `serialization_alias` and non-literal aliases are not followed. An index
  built before this fix picks it up on `index_project(force=True)`.
- `git_diff_impact`'s `schema_impact.follow_up` suggests the field's wire name
  (the Pydantic `Field(alias=...)`), not the Python attribute, so the call
  matches the TS / SQL declarations keyed by it. Each `field_changes` entry
  gains `wire_name` (the alias, else the name).

### Added — virtual schema-first, phase 1: field-level schema drift across repositories (migration 27)

- Shared data schemas stay where they live (Zod schemas and TypeScript types in
  a frontend, Pydantic models, dataclasses and TypeScript interfaces in a
  backend, `CREATE TABLE` in migrations). livespec now records their fields,
  knows which declarations describe the same entity, across the repositories
  of a `group_db`, and reports where they disagree, field by field. Phase 1 of
  3; OpenSpec change `virtual-schema-first` (new capability `schemas`, six
  requirements), kept open until phases 2-3.
- New core tool **`schema_drift(entity, limit, cursor, summary_only)`** (38 →
  39 core, 53 → 54 total). Per entity: its schemas (project, file, line,
  flavor, field count), the bound symbols that are not schemas, the link count,
  and findings of four kinds, each with project, file and line for every side:
  `missing_field`, `type_mismatch`, `nullability_mismatch`,
  `optional_mismatch`. `snake_case` and `camelCase` names are one field
  (`user_id` = `userId`). Wire-compatible types are not mismatches (one JSON
  number type; datetimes, dates, uuids and decimals sent as strings; nested
  objects and arrays in JSON columns; enums stored as text), optional is never
  judged against a SQL table, and a field whose type maps to `unknown` is
  counted as `uncomparable`, never judged. Scope: every project of the
  `group_db`, else the home project. Integer-offset cursor, exact counts; an
  unknown entity is an `mcp_error` with `did_you_mean`.
- New resources **`project://schemas`** (the `summary_only` payload for the most
  recently used workspace) and **`project://schemas/{entity}`** (every finding
  of one entity, unpaginated).
- New annotation verb **`@schema: <entity>`**: a line in a docstring, a JSDoc
  block or the `--` comment above a `CREATE TABLE` binds that symbol to an
  entity; entity names match through the same key as fields (`user_profile` =
  `UserProfile`). It is not a Spec annotation: it creates no Spec link, is never
  reported as an unknown Spec id, and `scan_annotation_verbs` skips it. A
  binding on a symbol that is not a schema is kept and listed under
  `not_schemas`.
- Field-level extraction for Pydantic models, dataclasses, TypeScript
  interfaces, TypeScript object type aliases, Zod `z.object(...)` consts (and
  `.extend({...})`) and SQL `CREATE TABLE`: each field's name, neutral type
  (`string`, `int`, `float`, `decimal`, `bool`, `datetime`, `date`, `uuid`,
  `json`, `enum`, `list`, `ref`, `unknown`), item type, reference target, raw
  type and line, with optional (may be absent) and nullable (may hold null)
  kept as two flags. Pydantic follows v2 semantics. Same-file bases are
  resolved.
- **`.sql` files are now indexed** (language `sql`; `[index].languages` accepts
  it): each `CREATE TABLE` becomes a `table` symbol named `<module>.<table>`,
  read in pure Python, with no grammar download. `CREATE VIRTUAL TABLE`,
  indexes, triggers, `ALTER TABLE` and `PRAGMA` are skipped.
- New symbol kinds: TypeScript object type aliases are `type_alias` symbols
  (the kind Python type aliases have carried since 0.32.0), Zod schema consts
  are `variable` symbols, SQL tables are `table` symbols.
- Linking: every index run links, database-wide and `INSERT OR IGNORE` only,
  every pair of symbols bound to the same entity, as HTTP routes are joined, so
  a shared `group_db` links schemas across repositories and a per-repo database
  links within the repository. Links live in their own table and add no
  call-graph edges, so they do not change `who_calls` or `who_does_this_call`.
  `index_project`'s payload is unchanged.
- Migration 27 `schema_symbols`: `schema_decl`, `schema_field`,
  `schema_binding`, `schema_link`. An index that already holds symbols is
  re-extracted once, automatically, on the next `index_project`.
- Known limits of phase 1: `ALTER TABLE` in later migrations is not folded into
  its table, a base class or interface from another file is not followed, and
  `ref` targets are not compared. The new `table` and Zod `variable` symbols
  have no callers; `find_dead_code` never lists the ones that are schema
  declarations, even with every opt-in filter lifted.

## [0.33.0] - 2026-10-18

### Changed — tracks separate the Specs a range changed from the ones it only touched (migration 26)

- A changed function linked to many Specs used to mark all of them as touched:
  on a Deno Fresh app, one range with 7 OpenSpec requirement deltas listed 37
  Specs in `CHANGESPEC.md`. Now each Spec of a track is **changed** — the
  range carries an OpenSpec delta for it, or it is the *primary explicit
  annotation* (first id of the first `@spec:` / `@implements:` line, head side
  for added / modified symbols, base side for removed ones) of a symbol the
  range changed — or **touched**: reached only through secondary ids,
  verb-anchored mentions, `@tests:` / `@see:` lines or link-table rows. That
  range now reads 7 changed + 30 touched.
- `CHANGESPEC.md`: changed Specs keep their `### <spec-id>` sections; touched
  Specs go on one line per entry,
  `Also touched: a, b <!-- livespec:touched -->`, with no section and no code
  of their own. Only a line carrying the marker is
  read as touched Specs, so a Why with a line starting `Also touched:` reads
  back unchanged; entries written before this change read back byte for byte
  (every section a changed Spec). A touched Spec written as a section carries
  the marker on its heading.
- `propose_track` returns `changed_specs` and `touched_specs` (each Spec with
  `tier`) instead of `specs`, paged by `limit` / `cursor`; `summary_only`
  returns `changed_spec_ids` / `touched_spec_ids`. `counts` keeps
  `specs_touched` (all the Specs the range reached, as before) and gains
  `specs_changed` and `specs_touched_only` (the two tiers).
- `record_track` returns `changed_specs` / `touched_specs` (ids, paged, new
  `limit` / `cursor` / `summary_only`), and takes
  `include_touched_sections=False` to write a section for every touched Spec.
  A touched Spec with a why — given, or kept from the entry being re-recorded —
  keeps its section, so re-recording never drops a why.
- `get_spec_history` marks each track `tier: changed | touched` (also in
  `summary_only`); the `livespec ui` Spec page shows it as a badge.
- Migration 26: `track_spec.tier` (TEXT, default `changed`). Additive, no
  re-extract; `index_project` rebuilds the rows from `CHANGESPEC.md`.
- OpenSpec: change `tracks-changed-and-touched-specs` archived; `tracks` gains
  "Changed and touched Specs" and "Touched Specs in CHANGESPEC.md".

### Added — tracks and `CHANGESPEC.md`: the history of code ↔ spec (migration 25)

- A **track** is a macro-commit: a named git range (`base..head` — a branch, a
  PR, a run of commits) plus why it exists. Four new core tools (34 → 38 core,
  49 → 53 total):
  - `propose_track(base_ref, head_ref, limit, cursor, summary_only)` — draft,
    writes nothing: Specs touched, per Spec the symbols added / modified /
    removed, OpenSpec requirement deltas, and `unlinked` code with no Spec.
  - `record_track(base_ref, head_ref, title, why, spec_reasons)` — writes the
    entry into `CHANGESPEC.md` at the workspace root (created if absent) and the
    index. Idempotent per range: the same base/head updates its entry and keeps
    per-Spec whys the call does not restate. Unknown refs and spec ids are
    `mcp_error`s with `did_you_mean`.
  - `get_spec_history(spec_id, …)` (aliases accepted) and
    `get_symbol_history(symbol, …)` (removed symbols too) — paginated
    timelines, newest first.
- Symbol-level diff: both sides read from git (`cat-file --batch`) and run
  through the regular extractors; `modified` means the normalised `body_hash`
  differs, so reformat-only edits never count. Renamed files (`-M`) pair their
  symbols by module-local name; a class whose only change is a reported method
  is not reported again.
- OpenSpec: `## ADDED|MODIFIED|REMOVED|RENAMED Requirements` in
  `openspec/changes/**/specs/**/spec.md` (archive included) the range adds,
  moves or edits become requirement deltas on their Spec ids. In an OpenSpec
  repo, a Spec that did not exist yet at the range's head is never credited
  through today's link table.
- `CHANGESPEC.md` is the source of truth: newest first, one `##` entry per
  track with a `<!-- livespec:track id=… base=<sha> head=<sha> -->` marker, one
  `###` section per Spec (`- Spec:`, `- Code: + new (path), ~ changed (path),
  - removed (path)`, `- Why:`) and `### (no spec)`. Migration 25 adds `track`,
  `track_spec`, `track_symbol`; `index_project` rebuilds them from the file on
  every run and reports `tracks: {present, tracks, symbols, problems?}` — a
  missing file is no tracks, a malformed block is reported, never fatal. It is
  the one file livespec writes into a project, and only on `record_track`.
- `livespec ui`: a Spec's page lists its tracks (read-only).

### Changed — `git_diff_impact` is symbol-precise

- `changed_symbols` lists only what the range added, modified or removed, not
  every symbol of a changed file; impacted callers, affected Specs and
  suggested tests follow. Same payload shape and pagination. Files that cannot
  be compared (parse error, missing grammar) keep the file-level answer.
  Measured: a Deno Fresh app's 39-file commit 274 → 25 changed symbols (Specs
  159 → 131); livespec's own last two feature commits 158 → 13 and 434 → 140.
- The git core moved to `domain/git_range.py` (refs still after
  `--end-of-options`; failures returned as data).

### Changed — accented requirement names get readable spec ids

- OpenSpec headings are transliterated before slugging (NFKD minus combining
  marks, plus ß→ss, æ→ae, ø→o, œ→oe, đ→d, ł→l…): "Validación de contraseñas" →
  `validacion-de-contrasenas` instead of `validaci-n-de-contrase-as`. All-ASCII
  names keep their ids. Applies to spec ids, change dirs and the capability
  folders `export_openspec` writes.

### Added — legacy spec ids keep working (migration 24, `spec_alias`)

- `sync_openspec` / `import_specs_from_markdown` / `apply_spec_change` rename a
  row stored under its pre-transliteration id in place (links, scenario links,
  dependencies, coverage history kept) and report it as
  `specs.renamed_legacy_ids: [{from, to}]`. The old id stays as an alias:
  `@spec:<old-id>` annotations still link, and `scan_spec_annotations` reports
  them as `deprecated_annotation_ids: [{id, use}]` (+
  `deprecated_annotation_sample`) instead of unknown.
  `get_spec_implementation`, `analyze_impact(target_type="spec")`,
  `link_spec_symbol`, `link_scenario_symbol`, `bulk_link_spec_symbols`,
  `link/unlink_spec_dependency` and `get_spec_dependency_graph` accept a legacy
  id and add `deprecated_spec_id: {id, use}` (`deprecated_spec_ids` on the
  two-spec tools). A live id always wins over an alias.

### Fixed — TypeScript/JavaScript `const` functions keep their JSDoc and `@spec:` tags

- `/** @spec:x */ const f = () => {}` and `export const f = …`: the leading
  comment is read from the declaration, so the docstring and its `@spec:`
  annotations are no longer dropped. `export const f = () => {}` now reports
  `visibility: "exported"` like `export function` (excluded from
  `find_dead_code` unless `include_public=True`).
- A module-level `const x = wrapper(<function>)` — Fresh 2
  `define.middleware(async (ctx) => …)`, `define.handlers({ GET() {}, POST:
  handle(async …) })`, `forwardRef(function X() {})` — is a `function` symbol
  named after the binding; calls inside its inline callbacks are attributed to
  it. `export default define.page(function Home() {})` is a function named after
  the inner function.
- Object-literal methods whose object has a `name: "<string>"` property are
  qualified by it (`mod.assign_ticket.run` instead of every entry sharing
  `mod.run`). Manual links to the old shared qname are not restored.

### Fixed — indexing no longer silently yields 0 symbols when grammars can't be downloaded

- `index_project` / `livespec index` add `parser_errors: [{language, files,
  error, hint}]` and a top-level `warning` when a tree-sitter language had files
  but 0 symbols. The hint is specific to the failure (proxy CA, no zstd decoder,
  offline) and explains how to pre-populate the cache.
- tree-sitter-language-pack's native downloader ignores `SSL_CERT_FILE` /
  `REQUESTS_CA_BUNDLE`, so behind a TLS-intercepting proxy it fails with
  `UnknownIssuer`. livespec retries once per index run with Python's TLS (CA
  from `LIVESPEC_CA_BUNDLE` / `SSL_CERT_FILE` / `REQUESTS_CA_BUNDLE` /
  `CURL_CA_BUNDLE`), verifies the bundle's sha256 and installs the grammars into
  the pack's cache. `livespec grammars` does the same. Disable with
  `LIVESPEC_GRAMMAR_FALLBACK=0`. New dependency: `zstandard` (Python < 3.14).

### Breaking — the in-repo Spec/Flow Explorer is removed (hard cut, no aliases)

The explorers generated HTML/JS bundles **inside the user's repository**
(`.mcp-docs/explorer/`, `flow-explorer/` next to a group DB), refreshed them on
every index, and the FastAPI onboarding went further: it patched `main.py` /
`app.py` with `mount_explorer(app)` and dropped `.cursor/` rules, a skill and a
session prompt into the project. Files that do not belong to the code, made it
heavier, and had to be maintained. All of it is gone; the same hard-cut policy
as `[0.20.0]` applies — calling a removed name is an error, there are no
aliases:

- **Tools removed (51 → 49):** `export_explorer`, `export_flow_explorer`. The
  `livespec-docs` plugin keeps `generate_docs`, `list_docs` and
  `export_documentation` (3) — Markdown docs, not a UI.
- **`index_project(explorer=...)` removed**, together with the automatic
  bundle refresh and the first-index FastAPI autodetect; the payload no longer
  has `explorer_regenerated`. Passing `explorer=` is now a validation error.
- **CLI removed:** `livespec explorer serve [--flow]` and `livespec fastapi
  init`. **Python API removed:** `livespec_mcp.explorer` (`mount_explorer`,
  `enable_explorer`, `LivespecExplorerMiddleware`, `explorer_lifespan`,
  `init_fastapi_project`). An app that ran `fastapi init` must delete the
  `mount_explorer(app)` line it appended; the `.mcp-docs/explorer/`,
  `.cursor/rules/livespec-fastapi.mdc`, `.cursor/skills/livespec-fastapi/` and
  `.livespec/SESSION_PROMPT.md` it wrote can simply be deleted.
- **`.livespec.toml [explorer]`** is no longer read; an old table is ignored
  like any other unknown top-level table, so existing configs keep indexing.
- **Plugin visibility:** a leftover `.mcp-docs/explorer/index.html` no longer
  unlocks the docs plugin — only `doc` rows or `LIVESPEC_PLUGINS` do.

### Added — `livespec ui`: one read-only UI over every indexed project

- **User-level registry.** Every `index_project` / `livespec index` records the
  workspace (absolute path, name, DB path, group, last indexed, languages,
  counts) in `$LIVESPEC_HOME/registry.json`, else
  `$XDG_DATA_HOME/livespec/registry.json`, else `~/.livespec/registry.json` —
  never inside a repository. Repos sharing a `[workspace] group_db` are one
  group. An entry whose index is gone is reported `missing_db` /
  `missing_workspace` and kept until the user forgets it; nothing is pruned
  silently. Recording is best-effort and can never fail an index run.
- **`livespec ui [--host] [--port] [--open] [--add PATH] [--list]`.** One
  stdlib HTTP server on `127.0.0.1` (random free port unless `--port`; opens a
  browser only with `--open`) serving plain HTML/CSS/JS from package data —
  no build step. Home: all projects grouped by group plus ungrouped (toggle to
  a flat list), with languages, symbols, Specs, Spec coverage (the
  `audit_coverage` computation, never recorded as a trend snapshot) and last
  indexed. Project: Specs by capability with coverage, symbol search, Spec
  detail (scenarios, implementing symbols at `file:line`, dependencies both
  ways, mirrors in sibling repos), endpoints, and a symbol's call-graph
  neighbourhood. Group: repos in the group DB, cross-repo Specs and resolved
  HTTP route hops. JSON under `/api/...`. Accessible (landmarks, labels,
  keyboard tabs, focus management, AA contrast) with light/dark themes.
  `--add` registers an index made before the registry existed without
  re-indexing; members of a group DB appear in their group even if never
  indexed on this machine.
- **Read-only by construction.** Each project's index is opened per request
  with a SQLite `mode=ro` URI plus `PRAGMA query_only` — and `immutable=1`
  when no writer has it open, so not even `-shm` / `-wal` side files are
  created. The only write the server can do is the **Forget** action, to the
  user-level registry. Requests with a foreign `Host` are refused (DNS
  rebinding) and the POST needs a custom header.
- **`/livespec-ui` slash command** (plugin): starts `livespec ui` in the
  background (installed `livespec`, else `uvx livespec@<pinned> ui`), reports
  the URL and how to stop it. The Skill, `AGENT_PLAYBOOK.md` and the plugin
  README list it.

### Fixed — two processes opening one index no longer fail with "database is locked"

`connect()` bootstrapped the schema with no coordination between processes.
Two of them opening the same index at once — a `livespec index` started by a
session hook beside one another tool started, two MCP servers on a shared
group index — raced: switching to WAL and creating the schema could be refused
at once with `database is locked` (the busy timeout does not cover that, and it
was set after the WAL switch), and both could run the same migration
(`UNIQUE constraint failed: schema_migrations.version`). Six processes opening a
fresh index at once failed in 9 of 10 rounds.

The busy timeout is now set first, and the bootstrap runs under an exclusive
lock on `<db>.lock` (`fcntl`; where there is none, the retries remain), with a
"locked" setup retried. And `livespec index` no longer answers a busy index
with "Delete <repo>/.mcp-docs/docs.db": a lock means another process is
writing a good index, and the message now says to run again, not to delete it.

### Fixed — a tree-sitter grammar that will not load is no longer an empty file

`tree-sitter-language-pack` 1.x stopped bundling grammars in the wheel and
downloads each one from GitHub on first use. On a machine with no network,
behind a proxy whose CA its native downloader does not trust, or in an
air-gapped build, `get_parser` fails for every language except Python (which
uses the stdlib `ast`).

`_ts_extract` swallowed that and returned an empty result, which the indexer
persisted: **zero symbols recorded AND the content hash advanced**, so the next
run treated the file as unchanged and never retried it. One offline index
turned a polyglot repo permanently Python-only, and `find_dead_code` then
reported every TypeScript symbol in it as dead — with nothing in any payload
saying why. Measured on this repo in a sandbox with no egress: 21 files across
7 languages entered the index with no symbols and no way to find out.

- New `GrammarUnavailableError` — a missing grammar and an unparseable file are
  different claims and are now distinguishable.
- The indexer **does not persist** such a file: it counts it under
  `languages_failed`, leaves no row, and so the next run retries it without
  `force=True`.
- `index_project` reports `languages_failed` plus a hint saying the counts
  exclude those files entirely. Silent when there are none.
- New CLI `livespec grammars [--check] [lang ...]` prefetches the 9 grammars
  livespec extracts (not the pack's several hundred). `--check` exits 1 when
  any is missing, so a Dockerfile or provisioning script fails loudly instead
  of shipping an image that will quietly index Python only.
- README's "100% local, zero external services" was false for the first index.
  It now says so and documents the prefetch.

### Changed — `who_calls` counts callers, not mentions

Ingestion put `references` and `inherits` rows into `symbol_edge` next to
livespec's own `calls`. Those are real dependencies and belong in
`analyze_impact` — a type annotation does break when you change the type — but
`who_calls` did not distinguish edge types, so all of them arrived as
"callers". Measured on this repo against a Graphify graph of its own tree:
`who_calls` for one class went from **2 to 40** after an ingest, and 38 of the
40 were methods taking it as a parameter type.

- `who_calls` / `who_does_this_call` walk invocation edges by default
  (`calls`, `invokes_route` — exactly what livespec's own extraction writes),
  so this is a no-op on any index nobody has ingested into. New `edge_types`
  argument widens it.
- Filtering happens **during** the traversal: a node reachable only through an
  excluded edge is not a caller either.
- What the filter left out is reported under `excluded_by_edge_type`, with the
  argument that reveals it. A filter that silently drops the reference would
  trade one lie for another.
- Depth-1 neighbours carry `edge_type`, plus `via_external_edge` when the edge
  was ingested.
- The `external_edges` disclosure now comes from **nine** tools instead of four
  (`find_orphan_tests`, `audit_coverage`, `git_diff_impact`, `quick_orient`,
  `get_project_overview`, `read_unit` and `find_legacy_flows` join it),
  including their `summary_only` paths.
- That disclosure got ~100x cheaper: `origin <> 'livespec'` cannot use
  `idx_edge_origin`, so it degraded to a full scan of `symbol_edge` — 465K
  edges on Django, per read tool, per call, on an index nobody had ingested
  into. Split into two range probes around the constant it is a b-tree seek:
  **0.59 ms → 0.0053 ms**, and logarithmic rather than linear.

### Added — `external_ingest` provenance (migration 23) + freshness

Ingestion was reversible and idempotent, and amnesiac: nothing recorded which
graph the rows came from. So the only moment anyone could learn that ingested
edges no longer matched the code was the `index_project` run that destroyed
some of them — and the rows it did *not* destroy are the dangerous half, still
answering `who_calls` from a graph built against code that has moved.

- One row per (project, origin) with the graph path, mtime, size, content hash,
  relations, edge count and timestamp. An ingest replaces its own provenance
  the way it replaces its own edges.
- Every graph-reading tool's `external_edges` block now carries `stale` when
  applicable, distinguishing `edges_lost` (a re-extract cascaded rows away),
  `graph_changed` (the file is not the one that was ingested) and
  `graph_missing`.
- Hashed by content, not trusted by mtime: `graphify update` / `graphify watch`
  rewrite `graph.json` every run, and crying stale on every watcher tick would
  train the reader to ignore the field.
- New `[graph] auto_ingest` (off by default) re-applies the recorded ingest
  after an index run that changed files. Off by default because an ingest
  writes rows, and a write that happens because someone saved a file is not
  something to opt anyone into silently. Never fatal.
- Parsed external graphs are cached by (path, mtime, size). `[graph] external`
  makes corroboration a repo's default, and then every `find_dead_code`
  re-parsed the file: **1091 ms → 672 ms** on this repo's 3.8 MB graph.
- `ingest_external_graph` apply/remove now run under the same `st.lock()` as
  `index_project`. A re-extract landing between the DELETE and the INSERT
  cascaded the symbols away and the INSERT failed on a foreign key.

### Added — cross-repo ingestion over a `group_db`

`graphify merge-graphs` fuses several `graph.json` files into one, and a group
DB is the only place livespec can hold both ends of a **non-HTTP** cross-repo
dependency. The ingest looked at `st.project_id` alone, so every such edge
landed in `skipped.endpoint_not_indexed` with its other end three rows away in
the same database.

- Node mapping and edge deletion span `group_project_ids()`. Identical
  behaviour on an ungrouped workspace, where that is `[project_id]`.
- `who_calls` / `who_does_this_call` gain `cross_repo_callers` /
  `cross_repo_callees`, a direct-SQL lane like the existing `route_callers` —
  the per-project NetworkX view cannot hold an edge whose ends are in two
  repos. Reported separately, never folded into a count that means "within
  this repo". Silent on every ungrouped workspace.
- New `ambiguous_cross_project` counter: two repos of a group both store
  `src/index.ts` relative to their own root, so one node key matches both.
  Still dropped — a wrong edge is worse than a missing one — but the payload
  now names the cause instead of leaving someone hunting for a bad graph.

### Changed — the external relation vocabulary, checked against the source

Classified by grepping Graphify 0.9.55's own emission sites rather than its
README.

- **Added as evidence and ingestible:** `implements`, `extends`, `specializes`,
  `embeds` (inheritance in Java/C# interfaces, CommonLisp, Go embedding),
  `instantiates` (a constructor call), `accesses`, `reads_from`, `requires`,
  `depends_on`, `uses_static_prop`, `uses_component`, `references_constant`,
  `binds_method`, `bound_to`, `includes`.
- **Added as structural:** `defines` and `exports` — both emitted
  `file_node -> symbol`, so every symbol in those languages has one.
  `evidence_for` looks only at the relation of an inbound edge, never at
  whether its source maps, so an unlisted containment relation makes every
  symbol in that language un-killable. Exactly what `method` did before the
  14-repo sweep caught it.
- `returns` was **not** added: it appears in Graphify's source as a tree-sitter
  field name and a query context, never as an emitted relation.
- `AMBIGUOUS` confidence is now a **ceiling**, not a default: it maps to 0.5,
  which `min_weight=0.6` filters, and a high `confidence_score` cannot lift it
  past the filter built to catch guesses.
- Vocabulary drift now reports itself. Unrecognised relations are counted and
  surfaced as `unknown_relations` in both the corroboration and ingest
  payloads, instead of being silently ignored by both consumers.
- `DEFAULT_RELATIONS` is derived (`RELATION_EDGE_TYPE - IMPORT_RELATIONS`)
  rather than maintained as a parallel list.

### Changed — internal layering, and the docs an agent actually reads

- The external-graph helpers moved to `domain/external_source.py`.
  `tools/indexing.py` imported them back out of `tools/analysis.py`, and by the
  time a third consumer arrived, `propose_specs_from_codebase` had a forty-line
  private copy of load-and-gate that had drifted. New `tests/test_layering.py`
  keeps `domain/` free of `tools/` imports and stops anyone bypassing the
  overlap gate.
- `read_unit`, `resolve_location`, `search_similar`, `debt_baseline_capture`,
  `debt_baseline_status` and `ingest_external_graph` were core tools that
  appeared nowhere in the Skill an agent loads or in the `agent_playbook`
  prompt. All six are documented now, along with the whole external-graph
  workflow, and `tests/test_agent_docs_sync.py` fails if a core tool is ever
  added without telling an agent when to call it.


### Added — ingest an external extractor's edges into the call graph

`ingest_external_graph(graph_path=None, dry_run=True, remove=False,
relations=None)` — new core tool (34 core / 51 total).

v0.32 could only *consume* a Graphify graph as corroborating evidence:
`find_dead_code` and `find_orphan_tests` dropped candidates, and nothing was
written. That was deliberately the weakest possible form of consumption, and it
left the half that matters undone. The questions an agent actually asks —
`who_calls`, `analyze_impact`, "what breaks if I change this?" — read
`symbol_edge`, which corroboration never touches. So a base class alive only
via `extends`, or a type used only in a parameter annotation, still reported
zero callers no matter how many external graphs sat on disk.

This ingests those edges. Measured on this repo against a code-only Graphify
run of its own tree (3564 nodes, 6089 edges, `input_tokens: 0`):

    1394 of 1593 livespec symbols matched an external node  (1 ambiguous)
    1250 external `calls` edges livespec already had         (95% agreement)
     165 edges livespec lacked   63 calls · 2 indirect_call · 83 uses · 17 references

`who_calls(ExternalNode)` went from **1 caller to 5** — the four methods taking
it as a type annotation, which livespec does not model at all.

- **The symbol table stays ours.** An edge is ingested only when *both*
  endpoints already resolve to livespec symbols. Everything else is counted
  under `skipped.endpoint_not_indexed` and dropped, never created.
- **Reversible and idempotent.** Every apply first deletes the rows it wrote
  last time, so the result depends on the current graph and the current index,
  never on ingest history. `remove=True` deletes them and writes nothing.
- **`dry_run=True` by default.** The first call reports counts by relation, a
  sample of concrete edges, and how often the two extractors already agree.
- **Import relations are off by default.** `imports` / `imports_from` /
  `re_exports` are available via `relations=`, but `who_calls` does not
  distinguish edge types, so ingesting them would make importers read as
  callers. On this repo they add **zero** edges anyway (165 either way) —
  Graphify hangs them off per-file nodes, which never map to a livespec
  symbol. Corroboration
  remains the right tool for import evidence: it asks the broader "does
  anything refer to this?" and writes nothing.
- **Ambiguity is dropped, not guessed.** An external node two livespec symbols
  both claim is skipped; a missing caller is a gap, an invented one is a lie
  that survives into `analyze_impact`.

Bug caught by testing the upgrade path on a real v0.32 database rather than a
fresh one: the first version of this work put `CREATE INDEX ... ON
symbol_edge(origin)` in `schema.sql`. That file runs *before* migrations on
every connect, and `CREATE TABLE IF NOT EXISTS` no-ops on a DB that already has
the table — so it raised `no such column: origin` on every existing database,
before the migration adding the column could run. The index now lives in the
migration. Two regression tests: the upgrade path itself, and a general guard
that `schema.sql` never indexes a column a migration adds.

### Added — `symbol_edge.origin` (migration 22)

Answers the provenance question that `docs/COMPETITIVE_GRAPHIFY.md` left open
in v0.32. `weight` could not carry it: it is a resolution-confidence ladder
that `min_weight` filters on, a livespec edge can hold any value on it, and
`UNIQUE(src, dst, edge_type)` means an ingested edge can land on a row we
already own. A separate column is the only thing that makes an ingest
*reversible* — `DELETE ... WHERE origin='external:graphify'` touches exactly
the rows ingest wrote.

This is not the parallel confidence system that note refused to build.
Confidence still lives in `weight`; `origin` says *whose claim* the row is.

- Additive with `DEFAULT 'livespec'` — every existing row is correctly
  labelled without a re-extract.
- `_resolve_refs` reclaims a row to `'livespec'` in its existing `ON CONFLICT`
  clause, so an ingested label never outlives our own extraction of the same
  edge (and `remove=True` cannot then delete an edge livespec earned).
- The `_resolve_refs` never-DELETE contract is unchanged; the delete lives in
  the ingest path, where "these rows exist only because a previous ingest of
  this origin put them there" is not in doubt.

### Changed — read tools say when part of an answer is borrowed

An ingested edge is an ordinary edge afterwards, which is the point and also
the risk: a caller from a `graph.json` someone generated last month is
indistinguishable from an extracted one unless the tool says so.

- `who_calls` / `who_does_this_call` label depth-1 neighbours reached through
  an ingested edge with `via_external_edge`. Only depth 1 — past one hop
  "which edge made this a caller" has no single answer, and a label that is
  sometimes about a different edge is worse than none.
- `who_calls`, `who_does_this_call`, `analyze_impact` (all three target types)
  and `find_dead_code` carry an `external_edges` block naming the origins in
  play. Silent on any index nobody has ingested into.
- `index_project` reports `external_edges_stale` when a run that changed files
  had ingested edges — with how many the re-extract destroyed via the FK
  cascade and how many survived. The count is sampled **before** the run: the
  rows most likely to be stale are the ones that no longer exist to be counted
  afterwards.

## [0.32.0] - 2026-08-17

### Added

- **`scripts/closure_bench.py` — la mitad medible de F1.** El plan pide
  "-30% de tokens por tarea sin caída en tasa de éxito". La tasa de éxito
  necesita a alguien corriendo tareas reales; los tokens se miden exacto.

  Medido sobre este repo, muestra **congelada** en
  `scripts/closure_bench_sample.json`:

      closure tokens   mediana 497   p90 1020   max 1546
      bajo el presupuesto de 2k:  20/20
      vs. leer los archivos que un agente abriría:
          mediana 86% menos tokens   (peor caso 42%)

  La muestra está congelada y ése es el punto: la primera versión de esta
  comparación elegía los 20 símbolos por fan-out de llamadas, así que cambiaba
  apenas cambiaba el resolver y dos corridas no eran comparables — la falla de
  método exacta que el §11 del plan advierte. Ahora va ordenada por nombre y
  fijada a un archivo; dos corridas dan idéntico.

  La línea base es lo que un agente **hace de verdad**, no un espantapájaros:
  el archivo del símbolo más los archivos donde viven sus callees, porque
  necesita sus firmas. Por eso los números son más chicos que lo que sugeriría
  una razón de cantidad de archivos.

- **Baseline de deuda (`debt_baseline_capture` / `debt_baseline_status`).**
  Prender la detección de duplicación en un repo existente lo ilumina entero:
  cientos de casi-duplicados legítimos, deliberados o simplemente no prioridad
  de esta semana. Todos ciertos, ninguno accionable — y ese ruido es lo que
  hace que la función se apague antes de atrapar el duplicado escrito hace
  cinco minutos.

  Lo que se congela es una **violación**, no un símbolo, y esa distinción es la
  función entera. Congelar símbolos fue el primer intento y dejaba muda
  justamente la situación principal: después de capturar, un agente que
  escribía una copia nueva de `format_currency` no oía nada, porque el símbolo
  que duplicaba estaba congelado. Ahora: dos o más cuerpos que YA compartían
  forma al capturar son deuda aceptada y callan; un `format_currency` único no
  es violación, así que una copia escrita después sí reporta.

  La única forma en que la deuda congelada vuelve a hablar es la regla del boy
  scout — la sesión ya abrió ese archivo, así que el desprolijo es problema de
  este cambio por elección y no por accidente. Apagada por defecto.

### Fixed

- **22 de 48 tools no tenían descripción en `tools/list`**, entre ellas
  `find_symbol`, `search`, `quick_orient`, `create_spec` y `list_specs` — casi
  la mitad de la superficie invisible para un agente que elige qué llamar.

  Un literal triple-comillas seguido de `+ WORKSPACE_DOCSTRING_NOTE` no es un
  docstring: Python solo trata un literal *pelado* como tal, así que la
  concatenación quedaba como expresión descartada y `__doc__` en `None`. El
  patrón se lee bien, que es por qué sobrevivió tanto. Ahora un decorador
  `_workspace_note` conserva la intención y la hace efectiva, y un test nuevo
  falla si alguna tool vuelve a quedarse sin descripción.

- **`search_similar` — ¿esto ya existe?** Un agente reescribe un helper que ya
  está porque no tiene forma barata de preguntar. Grep responde sobre nombres,
  y todo el asunto es que el duplicado tiene un nombre *distinto* — por eso se
  escribió.

  Dos niveles, los dos lo bastante rápidos para correr delante de un write:
  **nivel 0** hashea la estructura del cuerpo con los identificadores
  reemplazados por su posición de ligadura, así que una copia con todo
  renombrado sigue matcheando; **nivel 1** compara huellas winnowed de k-gramas
  y atrapa la copia que después se editó, reordenó o rellenó.

  Calibrado para ser callado a propósito. Un duplicado que se escapa cuesta algo
  de redundancia; un "esto ya existe" equivocado bloquea trabajo que estaba bien,
  y dos de esos enseñan a apagar el check — después de lo cual no atrapa nada.
  Los cuerpos cortos quedan fuera del nivel 1: toda guard clause de dos líneas
  se parece a las demás.

  La duplicación semántica (misma intención, código distinto) queda
  deliberadamente afuera: cuesta segundos, y segundos delante de un write es
  una función que se desactiva.

- **`symbol_fingerprint` (migración 21) — huellas cacheadas por hash de cuerpo.**
  Calcular las huellas on-demand significaba cortar de disco cada cuerpo del
  repo en cada llamada: medido en **764 ms sobre 1443 símbolos**, que no es una
  función lenta sino una que nadie deja prendida. Con cache: **19 ms**.

  Va indexada por `body_hash` y no por id de símbolo, así que la huella
  sobrevive a un rename, a un move entre archivos y a un reindex. Un cuerpo que
  cambió tiene hash nuevo y simplemente no acierta — esa es toda la lógica de
  invalidación, sin barridos.

- **`read_unit` — la clausura de contrato.** Leer código por archivo es una
  comodidad humana. Un agente al que le piden cambiar `charge_card` no
  necesita el archivo donde vive: necesita el cuerpo, las *firmas* de lo que
  llama, las *definiciones* de los tipos de esas firmas, lo que puede lanzar y
  qué tests lo cubren. `read_unit(qname, depth, token_budget)` devuelve
  exactamente ese conjunto.

  El punto no es comprimir. Un repo bien factorizado es *más* caro de leer
  para un agente que uno mal factorizado — más archivos, más saltos, más
  contexto quemado — así que estructura y navegabilidad tiran en contra. La
  clausura elimina esa tensión: el agente paga por la unidad, no por el
  layout.

  Medido sobre este repo, 20 símbolos reales elegidos por orden alfabético
  (muestra reproducible entre corridas, a diferencia del spike previo que
  ordenaba por fan-out): mediana **469 tokens**, p90 721, máximo 1559, **20/20
  bajo el presupuesto de 2k**, y **100% de los tipos del proyecto resueltos,
  cero gaps reales**.

  Dos propiedades que el payload sostiene explícitamente:

  - **Un tipo que falta se reporta, nunca se descarta.** `unresolved_types` es
    parte de la respuesta. Una clausura que omite `Money` sin decirlo es peor
    que no tener clausura: el agente escribe contra un tipo que nunca vio.
  - **"No es de este proyecto" ≠ "no lo pude resolver".** `DiGraph` (networkx),
    `Table` (reportlab) y `Response` (framework web) faltan del índice porque
    son de dependencias. Mezclados con los gaps reales, la métrica daba 23% de
    resolución cuando cada miss era un import de terceros — un número que
    habría condenado un diseño que funciona. Van separados en
    `external_types`.

  Sobre presupuesto se recortan los callees más lejanos primero (una llamada
  del mismo archivo importa más al cambio que una de otro paquete) y
  `budget.degraded` lo declara. El cuerpo, los tipos y la lista de no
  resueltos nunca se recortan: una clausura sin parte del cuerpo que pediste
  no es una respuesta más chica, es una equivocada.

- **`resolve_location(path, line)` — la inversa.** Stack traces, salida de
  linters, logs de CI y reportes de cobertura hablan archivo-y-línea. Sin
  esto, un agente que trabaja por símbolos vuelve a abrir el archivo apenas
  algo falla, que es justo el hábito que leer-por-símbolos viene a reemplazar.
  Devuelve el símbolo más interno que contiene la línea, los que lo encierran
  hacia afuera, y la llamada a `read_unit` ya formada.

- **Los alias de tipo a nivel de módulo son símbolos** (`kind='type_alias'`).
  Una firma está escrita en un vocabulario y ese vocabulario no existía en el
  índice: `get_symbol(qname: QName, limit: Limit)` no le dice nada a un
  consumidor que no puede buscar `QName`, y no podía — el extractor emitía solo
  function/class/method. Medido sobre este repo, de los tipos nombrados en las
  firmas de 20 clausuras reales **45 de 79 no resolvían**, y los más frecuentes
  eran `Workspace` x7, `Limit`, `QName`, `MaxDepth`, `SummaryOnly`,
  `SymbolQuery` — todos `Annotated[...]` en `tool_params.py` /
  `workspace_param.py`.

  La regla es deliberadamente angosta: solo nivel de módulo, solo nombres
  CapWords, y solo ligados a una expresión de tipo (subscript, unión, nombre o
  atributo). PEP 695 (`type X = ...`) entra sin más porque es inequívoco.
  `MAX_ENTRIES = 500`, `_CACHE = {}` y `Registry = dict()` quedan fuera — el
  radio de impacto que importa es dead code, y meter constantes ahí sería
  fabricar falsos positivos. En este repo entran 11 alias y ni un test cambia
  de resultado.


### Fixed

- **El resolver de llamadas dejó de abanicar sobre nombres homónimos.** Medido
  sobre este repo: **501 de 2523 aristas `calls` (20%) eran el mismo nombre
  corto resuelto contra cada definición homónima**. Tres reglas nuevas, en
  orden de precedencia, bajan eso a 95 de 2112 (4%):

  1. **Scope léxico** (peso 0.8). La regla de "mismo archivo" no puede ayudar
     cuando los duplicados están todos en UN archivo, que es la forma normal de
     un helper anidado: `extractors.py` define un closure `text` dentro de doce
     funciones distintas, así que una llamada a `text` desde cualquiera de ellas
     producía doce aristas. Ahora se recorre la cadena de ámbitos del llamador
     de adentro hacia afuera y gana el primero que define un candidato — lo
     mismo que hace el lenguaje. El sombreado funciona: un `helper` interno gana
     al del módulo.

  2. **Parámetro del llamador** (sin arista). `_ts_http_call_uses_param(call_node,
     param, text)` llamando `text(n)`: `text` es un ARGUMENTO, el callee es lo
     que le hayan pasado. Emitir una arista por cada definición homónima no es
     una respuesta imprecisa, es una equivocada.

  3. **Import que apunta fuera del proyecto** (sin arista). El extractor guarda
     solo el último nombre de la llamada, así que `os.walk` llega como `walk` y
     abanicaba contra las seis funciones `walk` del repo — pero el ref conserva
     `scope_module='os'`, y ese import es la evidencia de que ninguna es el
     destino. Solo aplica cuando el scope no corresponde a NINGÚN módulo del
     proyecto: un import propio que no logró casar sigue siendo ambigüedad
     marcada, no se borra.

  Efecto en una clausura real: los callees de `indexer._iter_files` pasan de 15
  a 4, y esos 4 son exactamente los que llama.

  La ambigüedad genuina entre archivos se conserva a peso 0.5 — `register`
  definido en nueve módulos de plugin sigue emitiendo las nueve, porque sin un
  import que lo discrimine elegir una sería inventar.


### Fixed

- **Python signatures keep their type annotations.** `_py_signature` built the
  signature from `arg.arg` alone and never read `node.returns`, so every Python
  symbol in the index stored an untyped signature — `_cmd_index(path, force)`
  instead of `_cmd_index(path: str, *, force: bool) -> dict[str, Any]`. The
  annotations were present in the AST and discarded.

  This is the most load-bearing part of a signature for any consumer that is
  **not** opening the file: `get_spec_implementation`, the Explorer symbol
  payload, and any agent reading a symbol without its source all showed
  parameter names with no types. Measured on this repo: 0/1332 Python
  signatures carried a type before, 812/1332 (61%) after — the remainder being
  genuinely unannotated source.

  Also fixed while here: defaults now mark the parameter optional (`x=...`
  rather than rendering an arbitrary default expression into every stored
  signature), positional-only `/` and keyword-only `*` separators are emitted,
  and `*args`/`**kwargs` carry their annotations. The default-offset is computed
  against `posonlyargs + args` combined — computing it against `args` alone puts
  every default on the wrong parameter in any function using `/`.

  Signature payload shape changes for Python symbols, hence Unreleased rather
  than a silent internal fix. `signature_hash` changes with it, so the first
  index after upgrading reports signature drift on annotated Python symbols
  once; it settles on the next run.

- **The Spec-diff PR job could never run.** `scripts/pr_diff_impact.py` called
  `get_state(workspace)` and then `run_index_pipeline(st)` — but `get_state`
  defaults to `create=False` and raises `WorkspaceNotIndexedError` ("run
  index_project first") when no DB exists yet. On a CI runner nothing has ever
  indexed, so the job died one line before the step that would have built the
  index it was demanding. Every PR run failed the same way, on a step named
  "Index workspace and render markdown" that never reached the indexing.
  Fixed with `create=True`, which gates first creation only and returns the
  same state the pipeline then populates.


### Fixed — a file node could answer a symbol lookup

Graphify emits one node per file, labelled with its basename and placed at
`L1` — exactly where livespec records a module symbol, and where a function
declared on the first line also lives. Since positional indexing keeps the
first node seen, the file node could claim that slot and lend its inbound
`imports_from` edges to whatever was being checked.

A positional match is now accepted only from a callable node, or one whose
label is the name being looked up; file nodes never qualify.

**Honest scope: this did not move the published figures.** livespec's own
filters keep module symbols out of dead-code candidates, so the collision was
masked on the measured corpus (28 of 44 *raw* rescues on one repo, 0 after the
tool's filters). It is a correctness fix in the matching layer, not a
recovered number.

### Fixed — `method` was counted as evidence, inflating corroboration by ~2x

Graphify emits `method` as `Class -> .method()`: always same-file, always from
the declaring class, and every method has one. It is containment, exactly like
`contains`. Counting it as evidence of use had quietly made every method of
every class un-killable.

A 14-repo sweep caught it — two hand-checked repos had not. `method` was the
single largest evidence relation (98 of 223 dead-code rescues), so nearly half
the measured benefit was an artifact. Corrected figures across 13 repos:
**382 → 264** (31%), not 382 → 167 (56%).

- `method` moved to `STRUCTURAL_RELATIONS`
- New `scripts/dogfood_corroboration.py` reproduces the sweep. Repo paths come
  from the environment and the report labels repos positionally, so private
  trees never land in this repo (same pattern as `dogfood_tool_value_audit.py`)
- Published figures in README / CHANGELOG / `docs/COMPETITIVE_GRAPHIFY.md`
  corrected to the measured 13-repo numbers

### Added — `[graph] external` config, and external graphs announce themselves

The corroboration work above was unreachable in practice: an agent will never
pass `corroborate_with` for a file it has no way to know exists. Same discovery
failure `get_cross_repo_guide` was added for in 0.31.3.

- New `.livespec.toml` table: `[graph] external = "graphify-out/graph.json"`.
  When set, `find_dead_code`, `find_orphan_tests` and
  `propose_specs_from_codebase` use it without being asked
- A graph sitting at Graphify's default output path is reported as
  `corroboration_available` / `grouping_available` — **announced, never
  consumed**. An index that quietly changed its answers because a file appeared
  on disk would be worse than one that has to be asked
- Precedence: explicit argument → `[graph] external` → hint only
- Unknown `[graph]` keys are rejected, like every other config table — a typoed
  key must fail rather than be silently ignored

### Added — corroborate orphan tests against an external graph

`find_orphan_tests(corroborate_with=<path to a Graphify graph.json>)` drops
tests a second extractor sees reaching production code. The mirror image of
dead-code corroboration: there the question is "does anything refer to this?",
here it is "does this reach anything outside the tests?".

The tool's own caveat already named this failure — a test that exercises
production through an indirection the static cone can't follow. Sometimes a
different extractor can.

**It does not always help, and the payload says so.** Measured on two repos:

| Repo | Orphans | After | Why |
|---|---:|---:|---|
| Java service (JUnit `setUp` doing `new RepositoryImpl()`) | 17 | **9** | direct instantiation livespec missed; verified by hand |
| livespec itself (in-process FastMCP `Client(mcp)` harness) | 26 | 26 | string-dispatched harness is a blind spot **both** extractors share |

Corroboration only helps where blind spots differ. Finding nothing is a real
answer, not a failure.

- Only landing on a **non-test** file counts — a test calling a test helper is
  still an orphan, which is the definition
- Depth 1 only, so each rescue stays individually checkable
- Shares the load + overlap guard with dead-code corroboration (one loader, one
  set of failure modes)

### Added — group Spec proposals by external communities

`propose_specs_from_codebase(community_graph=<path to a Graphify graph.json>)`
groups by the external graph's detected communities instead of by qname prefix.

Module prefix is a proxy for capability and a poor one: it follows the folder
layout, so a feature split across `services/` and `routes/` becomes two
proposals while a grab-bag `utils/` becomes one. Communities come from how the
code actually connects. On a real TypeScript service this consolidated **20
proposals into 12**, with 177 of 189 symbols grouped by community.

- Symbols the external graph doesn't cover fall back to module grouping, so
  this only ever adds signal
- Only community *membership* is used (Leiden, deterministic) — never
  Graphify's LLM-written community labels. Titles stay derived from the
  symbols themselves
- Spec ids are never seeded from a community number: Leiden ids depend on the
  clustering run, so `community-4-checkout` would silently become
  `community-7-checkout` on the next graph build
- Payload reports `grouping` (source, how many symbols came from each path)

### Added — corroborate dead code against an external graph

`find_dead_code(corroborate_with=<path to a Graphify graph.json>)` drops
candidates that a second, independent extractor still sees referenced.

livespec's dead-code errors are systematic, not random: they track what the
extractor cannot see. Measured across **13 repos: 382 candidates → 264**
(helped in 11, median 50% reduction where it helped). Spot-checked drops were
genuine misses — a cross-file call the resolver lost, a base class kept alive
only by `extends`, and an interface used purely as a type annotation. Graphify's
code pass is tree-sitter with no LLM and no API key (`_origin: "ast"`,
`input_tokens: 0`), so this costs nothing in determinism.

- New `domain/external_graph.py` — tolerant reader for NetworkX node-link JSON.
  Unknown keys ignored, malformed rows skipped; an external file can never
  break an index
- Corroboration **never adds symbols or edges** — the call graph stays
  livespec's own; the external graph only removes candidates
- `contains` / `rationale_for` are structural and never count as evidence of use
- Fails loudly: missing file, unparseable JSON, or a graph whose paths don't
  overlap this index return a shaped `mcp_error` rather than a misleading
  "0 dropped"
- Any edge not marked `_origin: ast` raises a `warning`, so a graph carrying
  LLM-derived semantic edges cannot quietly erode the zero-LLM claim
- Strategy note rewritten: `docs/COMPETITIVE_GRAPHIFY.md`

## [0.31.4] - 2026-08-11

Payload ergonomics + doc-truth batch, from using livespec as an agent on a real
13-repo polyrepo group. Nothing in the engine changed: every finding lived in
what the tools *report*, or in what the docs *claim*.

### Added — `find_dead_code` says which filters produced the count

Two legitimate runs on the same repo could differ several-fold purely by
flags, with nothing in the payload saying which run you were looking at. The
existing `not_swept` explanation only fired on an exact zero, so a
non-zero-but-surprising count stayed unexplained.

- New `filtered_out` — candidates excluded per default filter, keyed by the
  flag that would include them (`tests`, `non_python`, `public`,
  `infrastructure`, `fs_routing`), plus `filtered_out_hint`
- Counts only (never name lists), so it is returned in `summary_only` mode
  too — the cheap mode is where the question usually gets asked
- Absent entirely when no default filter fired, so the field signals
  something rather than decorating every payload

### Changed — automatic `links_seed` replay reports only what changed

`index_project` emitted one result row per mapping on every run, so a
steady-state repo produced a large payload whose every row said "no-op".

- The automatic replay now elides no-op rows and reports `results_omitted`
- Errors and newly-created links are still itemised; counts are unchanged
- The explicit `bulk_link_spec_symbols` tool keeps reporting every row — the
  caller chose those mappings and wants each outcome

### Fixed — advertised tool counts were stale, and now a test enforces them

`get_cross_repo_guide` landed in 0.31.3 as a 28th core tool, but every doc that
leads with a count kept saying 27 core / 44 total — including a beta-checklist
item titled "everywhere that counts tools". `scan_annotation_verbs` was
registered but absent from the README tool list entirely.

- Counts corrected to **45 total (28 core + 12 Spec + 5 docs)** in README,
  `CLAUDE.md`, `docs/BETA_CHECKLIST.md` and `docs/AGENT_QUICKSTART.md`
- `get_cross_repo_guide` and `scan_annotation_verbs` documented in the README
  tool list; `get_cross_repo_guide` added to the core tier list in `CLAUDE.md`
- New `tests/test_tool_count_sync.py` asserts the advertised counts against the
  live registry and that every core tool appears in the README, so the next
  added tool fails the suite instead of drifting. Historical changelog/roadmap
  rows are exempt — they record a past release, not today's surface

### Fixed — Flow Explorer host skipped repos whose bundle post-dated the export

`local_explorer` in `data.json` records disk state at export time, and the
host treated it as the only source of truth. A repo whose Spec Explorer was
generated after the last flow export stayed unmountable — its
`/repos/<name>/explorer/` returned 404 — until the flow bundle was
re-exported.

- The bundle on disk is now the authority; `local_explorer` is a hint, with a
  fallback derived from the project root
- A repo with genuinely no bundle is still skipped (no invented mounts)

### Fixed — CI had been red since 0.31.2

The `ruff + package build` job failed on every push to `main` since 2026-08-07,
so nothing between 0.31.2 and this release was landing on a green pipeline.

- Two `RUF001` ambiguous-character errors introduced in 0.31.2 (an en dash in a
  CSS comment and a typographic apostrophe in Flow Explorer HTML copy) — both
  generated display text, now ASCII
- Dead `noqa` directives and an unused import under `scripts/` (outside the CI
  gate, which runs `ruff check src tests`, but noise for anyone linting the repo)

## [0.31.3] - 2026-08-07

### Fixed — Cross-repo discovery when hosts cache resources/list

Some clients (Claude Code) advertise server instructions from 0.31.2 but still
list only the pre-0.31.2 resources, and refuse reads for URIs not in that
cache. Agents then see "guide://cross-repo / project://group do not exist".

- New always-on tool `get_cross_repo_guide` (guide markdown + live `group` snapshot)
- Canonical resource `project://cross-repo` (same scheme as overview/specs);
  `guide://cross-repo` remains an alias
- Skill / instructions / playbook prefer the **tool** first

## [0.31.2] - 2026-08-07

### Added — Cross-repo Spec discovery for agents

Agents often missed that Specs can span sibling repos. New surfaces:

- Prompt `cross_repo_workflow` + doc `docs/CROSS_REPO.md` (group_db, mirrored
  `xrepo-*` Specs, Flow Explorer, traps)
- Resources `guide://cross-repo` (static how-to) and `project://group` (live
  membership + `xrepo-*` rollup for the MRU workspace)
- Server instructions, Skill, and agent playbook point at the same loop

### Fixed — Flow Explorer Mermaid diagram

`export_flow_explorer` diagrams failed to render when node ids contained
`:` (`proj:…`) or route labels contained `{}` path params
(`GET /list/{}/{}/{}`). IDs and labels now use the same sanitizers as Spec
Explorer (quoted edge text; `{param}` → `:param`). Nodes/edges are coloured
(project vs Spec vs HTTP hop) with a legend.

### Changed — Flow Explorer embeds Spec Explorer

`livespec explorer serve --flow` serves the Flow bundle at `/` and each
repo's Spec Explorer at `/repos/<name>/explorer/` (iframe from Repos /
Implementation — no `file://` copy-path dead ends). Cross-repo Specs use a
master–detail layout.

### Fixed — wheel build duplicate templates

`docs/*.md` force-include into `livespec_mcp/templates/` collided with the
same files already shipped under `src/livespec_mcp/templates/`. Dropped the
force-include; templates in the package tree are the wheel source of truth.

## [0.31.1] - 2026-08-04

### Fixed — sdist no longer bundles internal docs

The published sdist (`.tar.gz`) included `HANDOFF.md`, `CLAUDE.md`, and
`docs/livespec-presentation.html` — session-resume notes and a conference
deck, not user-facing docs. `[tool.hatch.build.targets.sdist].exclude` now
lists them by name. The wheel was never affected (it only force-includes
`docs/AGENT_PLAYBOOK.md`). **v0.31.0 is yanked** — reinstall from 0.31.1.

### Changed — history rewritten (generic repo names in docs)

Documentation examples now use generic repo names (`api-composer-a`…
`sm-composer-m`); the reported metrics are unchanged. Normalizing them
required rewriting history, so **all commit SHAs changed and tags were
re-pointed** — existing clones must re-clone or `git fetch --all &&
git reset --hard origin/main` (a plain `git pull` will conflict).

### Changed — Claude Code marketplace namespace is the owner

- Marketplace `name` in `.claude-plugin/marketplace.json` is **`rixmerz`**
  (owner kebab-case), not `livespec`. The product stays the plugin
  `livespec`, so the install id is **`livespec@rixmerz`**. Claude Code
  requires marketplace names in kebab-case (no capitals), so this is not
  `Rixmerz@livespec`. Existing installs on `livespec@livespec` need a
  one-time re-register:

  ```text
  claude plugin uninstall livespec@livespec
  claude plugin marketplace remove livespec
  claude plugin marketplace add Rixmerz/livespec
  claude plugin install livespec@rixmerz
  ```

### Docs — presentation: install / demo / plugin bundle

- Talk slides 02–04: what the plugin installs (MCP + Skill + subagent +
  `/livespec-onboard`), marketplace install (`livespec@rixmerz`), and a
  three-step live demo script. Main arc is now 21 slides before the annex.

### Docs — presentation: visual / CTA / Q&A

- Slides 21–23: Spec + Flow Explorer screenshots, team CTA (install →
  ligar Specs → group_db), expected Q&A one-liners + 20′ timing map.
  Main arc ends at slide 24 (Cierre). Assets under `docs/assets/`.

## [0.31.0] - 2026-08-03 (yanked — see 0.31.1)

### Changed — Spring endpoints and dead-code honesty

- **`find_endpoints` no longer lists Spring DI stereotypes as routes.**
  Default sweep and `framework='spring'` keep `@RestController` /
  `@*Mapping` / `@ExceptionHandler`; `@Bean`, `@Configuration`,
  `@Service`, `@Repository`, `@SpringBootApplication`, Java `@Component`,
  `@EventListener`, and `@Scheduled` are omitted from the endpoint *list*
  (they remain protected in `find_dead_code` — zero callers is expected
  under DI).
- **`find_dead_code` excludes test paths by default** using the shared
  `_is_test_file_path` heuristic (`src/test/`, `*.test.ts`, `*Test.java`,
  …). Pass `include_tests=True` to surface them. Fixes Java/TS repos where
  “dead” was mostly the test tree.

### Changed — Angular / Python / Go endpoint honesty

- **Angular UI is opt-in:** `@Component` / `@Injectable` / … no longer
  appear in the default `find_endpoints` sweep; use `framework='angular'`.
- **Click / FastMCP / Celery are opt-in:** default sweep is HTTP-ish
  (Flask/FastAPI/Spring/Express/Hono/Go). Use `framework='click'|'fastmcp'|
  'celery'`. FastMCP preset also matches `mutation_tool` / `agentic_tool`
  aliases.
- **Go HTTP routes:** `scan_go_routes` + `framework='gin'|'echo'|'chi'|
  'nethttp'` (and default) detect `r.GET("/x", h)` / `http.HandleFunc`.
- **Next.js `pages/` heuristic:** do not treat Angular `src/app/pages/`
  feature folders as Next.js pages-router entry points. Magic app-router
  files must be exactly ``page.tsx`` (not ``error.component.ts``).

### Breaking — native `SPEC-NNN` dialect removed (OpenSpec slugs only)

Hard cut, same spirit as the v0.20 RF→Spec rename: no import alias, no
shape-match discovery, no mint.

- **`## SPEC-NNN:` markdown import is gone.** `import_specs_from_markdown` /
  config sync accept OpenSpec (`### Requirement:`) only; a native catalog
  returns a shaped error asking to migrate under `openspec/`. `fmt="livespec"`
  is removed.
- **`@spec:SPEC-001` no longer matches by form.** The matcher derives
  PREFIX-NNN prefixes only from ids already in the store (unmigrated rows);
  an empty / slug-only store resolves annotations exclusively via `known_ids`.
- **`create_spec` rejects `PREFIX-NNN` ids** (`SPEC-001`, `AUTH-12`, …). Omit
  `spec_id` or pass an OpenSpec slug; collisions number the slug
  (`ui-theme-selection-2`). `_next_spec_id` is deleted.
- **`validate_openspec` treats tree-sourced legacy numeric ids as errors**
  (not warnings). Drop the `<!-- livespec:id=SPEC-… -->` marker and
  `sync_openspec` to adopt the slug in place (links kept). Markers with the
  **slug** remain the rename pin — not a numeric dialect.
- Teaching surface (playbook, Skill, README, presentation, prompts) no longer
  documents the native catalog. Dogfood catalog pointer:
  `docs/requirements/livespec-specs.md` → `openspec/specs/`.

### Changed — the docs teach OpenSpec ids, and this repo annotates with them

The store migration was only half the job: every example an agent reads still
said `@spec:SPEC-003`, and agents copy what they read.

- Annotation examples across the agent playbook, quickstart, README, tool
  docstrings and `spec_id` parameter description use OpenSpec slugs
  (`@spec:auth-user-login`). A prompt test fails if a `@spec:SPEC-` example
  creeps back into the playbook.
- livespec's own source is annotated with its own slugs — six anchor symbols
  (`index_project`, `extract`, `graph_pagerank`, `sync_openspec_tree`,
  `scan_annotations`, `connect`), which the indexer links automatically.
- A slug is matchable because it is a spec id in the store — the spec exists
  before the annotation. Both confidence levels accept slugs (1.0 and 0.7).

### Changed — OpenSpec ids are the dialect, and migrating to them is free

Dogfooding livespec on itself surfaced that its own OpenSpec tree still pinned
`SPEC-001…013` through `<!-- livespec:id=… -->` markers, because dropping a
marker cost every link the spec had.

- **Dropping a legacy id marker re-ids the spec in place.** Same capability
  and same requirement heading with a different id is the same requirement, so
  the row keeps its primary key — and its links, scenarios and history — and
  answers to the slug. `sync_openspec` reports them under `adopted`. Migrating
  livespec's own tree moved 13 specs from `SPEC-NNN` to slugs and kept all
  **191** links; before, the same edit forked every spec and retired the
  originals. A changed heading is still a new requirement, retiring the old.
- **A colliding slug stays a slug.** `create_spec` and
  `propose_specs_from_codebase` fell back to `SPEC-NNN` when two titles
  produced the same slug, so a single clash switched dialects mid-project.
  They now number the slug: `ui-theme-selection-2`.
- **`validate_openspec` names specs still pinned to a legacy id** (now an
  **error** under the hard cut above), only for specs that came from the tree.

### Fixed — two dead ends the self-audit walked into

- Deleted `_route_handler_name`, a wrapper with no callers that `find_dead_code`
  caught on livespec itself.
- `find_orphan_tests` no longer reports `tests/__init__.py` as a test file the
  extractor couldn't read. A package marker holds no tests by design, so the
  diagnostic sent the reader after nothing.

### Changed — one vocabulary across payloads (`count`, `grouped`/`group_db`)

Four surfaces answered the same question in different words, which costs an
agent a retry each time it guesses wrong:

- **`count` is the exact total everywhere.** `list_specs` called it `total`;
  six other tools call it `count`. It now returns both — `total` stays for
  existing callers.
- **`find_symbol` follows the pagination contract.** It took a `limit` but
  returned neither a count nor a cursor, so a truncated answer was
  indistinguishable from a complete one: on a real repo, `limit=5` returned 5
  of **1812** matches with nothing saying so. Now returns `count` (exact) and
  `next_cursor`, and accepts `cursor`.
- **`grouped` / `group_db` are always reported together, by every group-aware
  tool.** Some emitted the pair only when a group existed, so an absent
  `grouped` couldn't be told apart from a tool that ignores groups.
  `get_project_overview` now reports them too — in a shared group DB its
  numbers cover the home project only, which was silent before.
- **`include_infra` → `include_infra_routes`** on `find_legacy_flows`. It read
  as an abbreviation of `include_infrastructure` but means something else:
  routes (`/health`, swagger) versus symbols (generated, migrations). Hard
  rename, no alias; both parameter descriptions now point at each other.

### Fixed — renaming an OpenSpec requirement no longer leaves a ghost spec

An OpenSpec requirement has no id of its own, so livespec derives one from the
`### Requirement:` heading. Renaming the heading created a *second* spec and
left the first one in the store — same status, links intact, indistinguishable
in `list_specs` from a live one. On a real service: 10 specs before the rename,
11 live after, with no way to tell which one the tree still declares.

`sync_openspec` now sets any spec it used to own but the tree no longer
declares to `status='deprecated'` and reports them as `specs.retired`.
Deprecated rather than deleted: the traceability the old spec carries is
exactly the evidence of what needs re-pointing. Re-adding the requirement
flips it back on the next sync.

The sweep is scoped by provenance (**migration v20**, additive `spec.source`,
no re-extract): only specs written by an OpenSpec tree sync are eligible.
Hand-made `create_spec` rows and rows written before the column existed have
no provenance to sweep on and are never touched. Measured across 14 real repos
with existing databases: **0 specs retired**, idempotent on a second pass.

### Improved — `scan_spec_annotations` names the ids nothing answers to

An OpenSpec requirement has no id of its own: livespec derives one from the
`### Requirement:` heading (`_ospec_spec_id`). Rename the heading and the slug
changes, so every `@spec:` in the code that used the old one matches nothing —
`parse_annotations` produced no hit, `scan_annotations` had nothing to skip, and
the payload said `links_created: 0` with no indication that three annotations
had just gone dead. Same silence for a typo'd or deleted `SPEC-NNN`.

The payload now carries `unknown_annotation_ids` (complete), a capped
`unknown_annotation_sample` with the symbol and file for each, and a hint
pointing at `export_openspec`, whose `<!-- livespec:id= -->` marker pins the id
across renames. Only the first token of an `@verb:` payload is considered, and
only when it is id-shaped, so `@see the README` nominates nothing. Measured on a
real Node service whose OpenSpec tree had no markers: payload went from
`{links_created: 0}` to three named ids with their files. Across 14 real repos
in their normal state: **0 false positives**.

`scan_annotations` now returns a `ScanResult` instead of an int — internal
callers only (`index_project` reads `.created`).

### Fixed — call-style route ids are navigable

An Express/Hono route registered with an inline arrow
(`router.get('/ui', (req, res) => …)`) was reported as `swagger.js:459`, and
every symbol-taking tool answered that id with `Symbol not found` — the
endpoint was a dead end for the agent that had just discovered it (beta sweep:
6 of 23 repos). The arrow has no symbol of its own, but `_ts_collect_calls`
already attributes its call sites to the innermost enclosing scope, falling
back to the file's `__module__` pseudo-symbol. `compute_endpoints` now resolves
the route to that scope, whose outgoing edges *are* the handler's, so
`who_calls` / `analyze_impact` / `get_symbol_source` all work. `start_line`
keeps pointing at the registration line.

Call-style endpoints also carry `handler_resolution`: `handler` (the registered
handler resolved to its own symbol), `enclosing_scope` (the fallback above), or
`unresolved` (the legacy `file:line` id — only when the file has no indexed
symbol at all). No migration, no re-extract. Measured across 13 real repos:
**93 call-style endpoints, dead-end ids 14 → 0**, endpoint count unchanged.

### Fixed — grouped `find_symbol` says which DB and where the repo lives

`find_symbol` answered `grouped: true` with no `group_db`, and a cross-repo
match carried a `file_path` relative to the repo that owns it — not to the
workspace the agent passed — with nothing to resolve it against. The payload
now includes `group_db` and, per match, `project_root`. Ungrouped workspaces
keep the leaner shape (neither field). On a real 13-repo group: 20 of 20
matches across 5 projects are now openable.

### Fixed — Spring endpoints carry `http_method` / `http_path`

`find_endpoints(framework="spring")` listed Java handlers with no route, so an
agent could see `getHotelDetail` but not that it serves
`GET /details/{arrival}/{departure}/{hotel}`. The route was already extracted —
`_java_mapping_routes` writes it to `route_ref` (role `server`), which is why
`find_legacy_flows` could show it — but `compute_endpoints` only read the
`decorators` column, and the Java annotation extractor keeps annotation *names*
without their arguments. `compute_endpoints` now joins `route_ref` and emits the
same `http_method` / `http_path` / `http_framework` contract as express, hono
and python. **No migration and no re-extract**: already-indexed repos gain the
fields on the next call. Measured on a real Spring service: endpoints carrying a
route 0 → 4 of 8.

Still missing (extractor work, needs a re-extract): the class-level
`@RequestMapping("/api/v1")` prefix, so paths are relative to the controller;
`@RequestMapping(method = RequestMethod.X)`; and a bare `@GetMapping` whose path
comes entirely from the class. Those handlers report no route rather than a
guessed one.

### Fixed — Flow Explorer no longer invents Spring routes

`_spring_route_from_source` re-read the `.java` file and took the *first*
`@*Mapping` in a 25-line window above the handler. Controller methods sit closer
than that, so every handler inherited the first one's route: a 4-handler
controller reported the same `GET` path four times. Deleted — `compute_endpoints`
now supplies the values from the index, and a handler with no `route_ref` row
reports no route instead of a wrong one.

### Improved — `find_orphan_tests` reports blind test files per file

The Jest/vitest diagnostic added in 0.29 was gated on the project having **no**
test symbols at all, so a single named test in another language silenced it
while every anonymous `it()` file stayed unscanned. The payload now carries
`test_files_without_symbols` and a capped
`test_files_without_symbols_sample`, and the hint fires whenever any indexed
test file contributed no function or method symbol.

### Fixed — CI lint

New ruff releases enabled rules the tree did not satisfy (`I001`, `RUF100`,
`B007`, `RUF001`), turning the `ruff + package build` job red on `main` while
tests stayed green.

### Investigated and rejected — Express middleware misattribution

`scan_hono_routes` picks the rightmost argument that yields a name, which in
theory attributes `router.get('/x', requireAuth, (req, res) => {...})` to the
middleware. Stopping at a trailing inline arrow was implemented, validated
against a real Express service, and **reverted**: real routes close with an
error handler `(err, req, res, next)` or a small logging arrow, so the change
turned a correct answer (`/health` → `healthController.check`) into an
unresolved one and fixed nothing measurable. Arity does not separate the two
cases either — the logging tail is 2-arity. Recorded here so the idea is not
re-attempted without new evidence.

## [0.30.1] - 2026-07-31

### Changed — no private paths or third-party repo names in the distribution

Dogfood scripts (`scripts/dogfood_tool_value_audit.py`,
`scripts/validate_mcp.py`) read their workspaces from the environment
(`LIVESPEC_AUDIT_SOLO_WS`, `LIVESPEC_AUDIT_CROSS_WS`, `LIVESPEC_AUDIT_OUT`,
`LIVESPEC_VALIDATE_WS2`) and default to this repo, instead of hardcoding
absolute local paths. Docs, comments and tests describe the codebases used
for battle-testing generically. No behaviour change in any tool.

Users on `0.30.0` should move to `0.30.1`; the two are functionally identical.

## [0.30.0] - 2026-07-31

Explorer playground + Cursor schema honesty + dogfood Spec map cleanup.
Maturity remains **public beta** (not 1.0); package pin `uvx livespec@0.30.0`.

### Fixed — Explorer false “declared status not updated” on ``active`` Specs

``statusLooksStale`` treated only ``approved``/``verified``/… as caught-up,
but livespec Spec lifecycle is ``draft|active|deprecated``. Verified Specs
with declared ``active`` no longer show the stale warning.

### Added — Spec Explorer MCP playground (executable Try it)

``livespec explorer serve`` exposes ``GET /explorer/api/playground`` and
``POST /explorer/api/call_tool`` so the API tab can Execute read-only MCP
tools in-process (Swagger-style form + JSON response). Default mode is
``readonly`` (``readOnlyHint`` only); ``[explorer] playground_mode = "all"``
or ``LIVESPEC_EXPLORER_PLAYGROUND=all`` unlocks mutations. FastAPI
``mount_explorer`` keeps the bridge **off** unless
``[explorer] playground = true``.

### Fixed — Coverage gaps inflated by tests/scripts/bench

``audit_coverage`` / Explorer orphan KPIs excluded package markers but still
counted every unlinked ``tests/``, ``scripts/``, and ``bench/`` file as a
Spec-map gap. Those paths (plus empty symbol-less files) now land in
``modules_non_product``; ``modules_truly_orphan`` is product code only.

### Fixed — Changes tab hid which files changed

The chip ``N files changed`` was not expandable. Explorer now lists every
path under a ``Changed files`` disclosure (open by default for ≤24 files)
with a Copy button per path. ``files_changed`` includes **all** git paths
in the range (not only indexed ones with symbols).

### Fixed — Spec Explorer coverage bars looked gray (Changes + Spec detail)

``.ratio-bar .fill`` / ``.cov .fill`` were inline ``<span>``s; browsers ignore
``width``/``height`` on inline elements, so only the gray track showed even at
100%. Fills are ``display: block``. Trend snapshot bars also use
``high``/``mid``/``low`` color classes (green/amber/red).

### Fixed — Spec Explorer Parameters table showed ``any`` / ``—`` for MCP tools

AST signatures store names only (``who_calls(qname, max_depth, …)``), and the
Explorer UI hardcoded Description to ``—``. Endpoints now carry a
``parameters`` array from the live MCP tool schema (same flatten +
``param_descriptions`` path as ``tools/list``), so Type is
``string``/``integer``/… and Description is filled. Regenerate with
``index_project(explorer=True)`` or ``export_explorer``.

### Docs — OpenSpec dogfood tree is strict-valid (self-repo)

Rewrote ``openspec/specs/*/spec.md`` with normative SHALL + ≥1 Scenario per
requirement; added ``openspec/openspec.json``; removed temporary
``audit-audit-probe-only`` Spec from the local DB. ``sync_openspec`` +
``validate_openspec(strict=True)`` pass on this repo; SPEC-013 link seed
applies (38 links). SPEC-006 titled FTS (not Hybrid/RAG).

Expanded ``livespec-spec-links.json`` (+47) so MCP host plumbing, orphan
tools/prompts/resources, legacy_flows, and explorer mounts are attributed —
Coverage-gaps ``src/`` orphans drop; remaining gaps are mostly ``tests/``.

### Fixed — MCP Client / harness Specs stay ``implemented`` not ``verified``

``compute_spec_test_coverage`` only credited an ``implements`` symbol when
that *same* symbol id also had ``relation='tests'``. Specs that link real
test functions (MCP ``Client.call_tool`` suites with no static call edges)
therefore stayed at ``test_coverage_ratio=0`` / Explorer ``implemented``.
If any ``tests`` link points at a symbol in a test file, every ``implements``
symbol on that Spec is now credited (``coverage_source=explicit``).

### Fixed — MCP tool schemas show typed params (Cursor `any` / empty Description)

``Workspace`` was ``Annotated[str | None, …]`` plus ``Workspace | None = None``,
which emitted **nested** ``anyOf`` and made Cursor’s tools UI render every
parameter as ``Type: any`` with no description. ``Workspace`` is now plain
``str``; ``SchemaCompatMiddleware`` flattens remaining ``anyOf[T, null]`` on
``tools/list`` (advertises ``workspace`` as required ``string``); shared
``tool_params`` (``QName``, ``Limit``, …) add Field descriptions on core
analysis tools. Runtime still accepts omitted ``workspace`` in tests via the
existing resolve monkeypatch / middleware.

``param_descriptions`` catalog + SchemaCompat fill **every** ``tools/list``
property with a non-empty ``description`` (44 tools / all plugins), so Cursor
no longer shows blank Description columns for ``force``, ``limit``, ``spec_id``,
etc.

### Changed — license MIT → GNU AGPL v3.0 (`AGPL-3.0-only`)

Project is now licensed under the **GNU Affero General Public License v3.0**
only. Adds `LICENSE` (official AGPLv3 text), updates `pyproject.toml`
classifiers, and documents the network-copyleft obligation in the README.
Prior PyPI artifacts tagged under MIT remain as published; **new builds**
from this tree are AGPL-3.0-only.

### Docs — README badges, Spec Explorer screenshot, for/not-for

README hero: PyPI / Python / AGPL / tests badges; real Spec Explorer
screenshot (`docs/assets/spec-explorer.png`); short “Who this is for /
not for” table for human adopters.

### Docs — public beta surface alignment (post-0.29.0)

Honest product posture across README, CLAUDE, HANDOFF, ROADMAP, AGENT_* ,
presentation deck, Skill framework list, and self-dogfood:
`docs/BETA_CHECKLIST.md` + `docs/BETA_DOGFOOD.md`. Package story =
`uvx livespec@0.30.0`; maturity = public beta (not 1.0); graph ≠ traffic;
FTS-only; polyrepo/`find_legacy_flows` documented as shipped.
AGPL first-contact templates: `docs/AGPL_COMPLIANCE_CONTACT.md`.
Competitive deferral vs Graphify: `docs/COMPETITIVE_GRAPHIFY.md` (no Leiden /
multimodal / provenance-column clone).

## [0.29.0] - 2026-07-31

### Improved — plugin Skill + subagent (polyrepo / legacy safety)

`plugin/skills/livespec/SKILL.md` and `plugin/agents/livespec.md`: document
`group_db` cross-repo tools, `find_legacy_flows` traps (graph ≠ traffic;
orphan_client often = missing SA), honest Jest orphan zeros, docs-plugin
Explorer tools, and agent rules that forbid delete recommendations without
APM caveats.

### Improved — tool-value audit follow-ups (propose / orphan / git_diff / JSDoc)

- **`propose_specs_from_codebase`**: `skip_already_covered` now skips a module
  group when **any** symbol is already Spec-linked (was ≥50%). Payload adds
  ``skipped_covered_count``. Cuts duplicate proposals on brownfield hubs that
  already have Specs but sparse links.
- **`find_orphan_tests`**: always reports ``test_files_count`` /
  ``test_function_symbols``; when Jest/vitest leave only anonymous ``test()``
  callbacks (no function symbols), ``count: 0`` carries an honest ``hint``.
- **`git_diff_impact`**: when the diff is only unindexed/non-code paths and
  ``changed_symbols=0``, returns a ``hint`` (run ``index_project`` / expect no
  symbols from ``.dockerignore`` etc.).
- **`scan_docstrings_for_spec_hints`**: no longer soft-skips TS/JS-only repos —
  JSDoc already lives on ``symbol.docstring``. Dogfood grep seed uses the
  ``find_symbol`` query (was hardcoded ``route_ref``).

### Improved — `find_dead_code` auto-enables non-Python on TS/JS-only repos

When the workspace has zero indexed Python files, ``include_non_python``
turns on automatically (``auto_enabled`` in the payload). Avoids the
silent ``count: 0`` + ``not_swept: ["non-python"]`` trap on Express hubs.

### Improved — Spring `find_endpoints` hint under ``group_db``

``framework='spring'`` with ``count: 0`` on a hub workspace that shares a
group DB now lists sibling projects that have Java files and tells the
agent to call with ``workspace=<sibling>``.

### Fixed — group_db symbol lookup spans the whole shared DB

``find_symbol``, ``who_calls``, ``who_does_this_call``, ``quick_orient``,
``get_symbol_source``, and ``analyze_impact(target_type=symbol)`` resolve
qualified names across every project in a ``[workspace] group_db`` (home
project preferred). NetworkX still loads the **owning** project's graph;
``route_callers`` / ``invokes_endpoints`` remain DB-wide. Fixes the audit
failure where Composer could not resolve a HotelSvc controller qname.

### Improved — `find_legacy_flows` / Flow Explorer infra filter

Also exclude docs/UI operator paths: ``/api-docs``, ``/v3/api-docs``,
``/openapi.yaml``, ``/ui``, ``/playground``, ``/info``, plus prefixes
``/metrics/…``, ``/actuator/…``. Shared helper ``is_infra_route_path``.

### Improved — Express/Hono in default `find_endpoints` sweep

``framework=None`` now includes call-style Express/Hono routes (no more
``count: 0`` + ``not_swept: ["express"]`` trap). Explicit
``framework='express'|'hono'`` still filters.

### Changed — `scan_docstrings_for_spec_hints` uses JSDoc too

~~Earlier Unreleased note soft-skipped non-Python.~~ Superseded: the tool
now scans all languages; JSDoc on TS/JS symbols is included (see audit
follow-ups above).

### Removed — `agent_scratch*` + demoted Explorer from always-visible core

- Dropped MCP tools ``agent_scratch``, ``agent_scratch_get``,
  ``agent_scratch_clear`` (and ``scratch_note`` on ``quick_orient``).
  Table ``agent_scratch`` remains (migrations append-only).
- ``export_explorer`` / ``export_flow_explorer`` move into the
  ``livespec-docs`` plugin (5 tools with generate/list/export docs).
  Unlock via ``LIVESPEC_PLUGINS=docs|all``, Spec/docs rows, or an
  on-disk ``.mcp-docs/explorer/`` bundle (`index_project(explorer=True)`).
- Surface: **27** always-visible core + **12** Spec + **5** docs = **44**
  registered (tools/list still grows with plugins).

### Added — `find_legacy_flows` (likely-unused HTTP flows)

New aggregator over ``route_ref`` + ``invokes_route`` (works best with
``[workspace] group_db``). Reports **server** routes with no indexed client
hop (`legacy_server`) and **client** calls with no matched server
(`orphan_client`). Graph evidence only — not production traffic; payload
carries an explicit hint. Paginated (`limit`/`cursor`/`summary_only`).

### Improved — Tier-B noise reductions (dead_code / orphan / audit / grep / search)

- **`find_dead_code`**: protect Hono/Express handlers with the same
  import-map resolution as `find_endpoints`; new
  `include_ts_framework_routes` (FS-routing skip no longer tied to
  `include_infrastructure`); `skipped_fs_routing_count`; optional
  `min_weight` on inbound edges.
- **Framework DI / entry points**: Spring stereotype classes
  (`@Service`/`@Repository`/`@RestController`/…) protect all methods;
  Angular `@Injectable` protects service methods (not only lifecycle);
  FastAPI `include_router` / `add_api_route` / `FastAPI(lifespan=…)`
  registration + `@on_event` entry-point lastseg.
- **`find_orphan_tests`**: skip harness files (FastMCP Client / TestClient /
  supertest) and fixture/conftest paths by default; per-row `confidence` +
  `reasons`; optional `min_weight`.
- **`audit_coverage`**: per-list `cursors` input; content-aware empty
  `index.ts` markers; `modules_truly_orphan_sample` on `summary_only`;
  surface snapshot write failures as `warning`.
- **`grep_in_indexed_files`**: `match_mode`; ReDoS-prone / overlong patterns
  fall back to literal; `per_file_limit`; optional `fts_prefilter`.
- **`search`**: `keyword_search` (+ `hybrid_search` alias); quoted phrase
  mode; `index_fresh` / `query_mode` in payload.

### Fixed — mig v19 DROP of ``vec0`` tables without sqlite-vec

Opening a DB that still has ``chunk_vec_*`` virtual tables (e.g. the
flow-group ``group_db``) failed with ``no such module: vec0`` when the
extension is not loaded. DROP is now best-effort; orphan vec tables are
left in place (FTS path ignores them).

Vector embeddings and Reciprocal Rank Fusion are gone. ``search`` is
**FTS5-only** (AST-aware chunks unchanged). Dropped: MCP tool
``embed_chunks``, ``index_project(embed=…)`` / CLI ``--embed``, optional
extra ``[embeddings]`` (fastembed + sqlite-vec), CI embeddings job.
Migration **v19** drops ``chunk_vec_*`` tables and ``chunk.embedded_at``.
Plugin ``.mcp.json`` launches bare ``livespec@…`` (no extras).

### Added — thin HTTP wrapper client routes (`makeRequest(url)`)

Same-file helpers whose first param is forwarded to `fetch`/`axios`/`got`
are treated as HTTP wrappers. Callers like
`makeRequest(\`${baseUrl}/search\`, body)` emit a client `route_ref` on the
caller (not the wrapper). Non-forwarding helpers are ignored.

### Fixed — `await axios.get<T>(url)` dropped as client route

tree-sitter-typescript puts an `await_expression` in the call's function
field when generics combine with `await`. Client route detection now unwraps
that so `await axios.get<Item[]>(requestUrl)` emits `route_ref`.

### Fixed — JS ternary `?` truncated multi-segment template URLs

`_path_from_template_raw` stripped on the first `?`, which broke
`${cond ? `x/` : ""}` builders (composer-service→HotelSvc `/list/{}/{}/{}`).
Query/fragment are stripped only after `${...}` collapse (or on plain
literals). Nested-ternary paths collapse to match Spring
`/list/{arrival}/{departure}/{hotels}`.

### Fixed — axios client routes discarded when 2nd arg is an identifier

`_TS_HANDLER_ARG_TYPES` included `identifier`, so
`axios.post(url, body)` was treated as an Express server registration and
emitted no client `route_ref`. Client detection now only treats function/
arrow args as handlers; `router.post('/x', ctrl.fn)` stays on `_server_route`.

### Added — Express/Hono server `route_ref` + template/ident URL clients

Indexing persists Express/Hono `router.verb('/path', handler)` as server
routes. Client axios/fetch/got resolve `` `${base}/path` `` templates and
same-function `const url = …` bindings. Java `@GetMapping("/x")` emits
server routes too.

### Added — Flow Explorer HTTP filter + `route_edges`

`export_flow_explorer` keeps only concrete HTTP routes (drops Angular
`@Component` noise), exports resolved `route_ref` / `invokes_route` hops as
`route_edges` + Mermaid edges, and reports an accurate `route_ref` count.
Infra paths (`/health`, `/liveness`, …) are omitted so cross-service noise
does not drown product hops.

### Added — `got` client routes

TS/JS extractor treats `got("/path")` and `got.get/post/...` like axios/fetch
for `route_ref` client rows.

### Added — Java Javadoc `@spec:` linking

`java` is in `ANNOTATION_SUPPORTED_LANGUAGES`. Leading `/** @spec:ID */` on
methods links Specs on index (same pipeline as JSDoc).

### Added — Jest/Vitest coverage report ingestion

`coverage/coverage-final.json` and `coverage/lcov.info` feed Spec test-coverage
as an OR with graph-derived / explicit `tests` links (`coverage_source` may
include `report`).

### Added — `export_flow_explorer` (cross-repo Flow Explorer)

New docs-plugin tool writes `.livespec-group/flow-explorer/{data.json,index.html}`
(or `.mcp-docs/flow-explorer/` when ungrouped). Aggregates every project in the
shared `group_db`: repo cards, mirrored `xrepo-*` specs with per-repo symbols,
Mermaid flow (project→spec / spec→spec), and per-repo API endpoints. Spec edges
plus resolved HTTP `route_edges` when the indexer matched client→server routes.

### Fixed — Spec Explorer blank Overview (broken template literals)

Two viewer template literals ended with `';` instead of `` `; `` (`call-shape`
MCP try-it block and trend “Verified Specs” meta). The SyntaxError aborted the
whole script so only the header painted. Regenerated explorers need a hard
refresh. Regression: `node --check` on the inlined viewer JS in
`test_export_explorer_writes_both_files`.

## [0.28.1] - 2026-07-28

### Fixed — Express/Hono handlers resolve via import bindings

`wrap(details)` no longer links to a colliding `services.suppliers.details`.
Route files' import map prefers the imported module; anonymous
`export default async () => {}` mints a basename symbol (`liveness`) so
default-export controllers link. Member handlers keep
`handler_import=healthController` for the same scoping.

### Docs — reload MCP after local checkout edits

`mcp_auth` alone may not restart a long-lived `uv run livespec-mcp` process.
Kill the local process (or toggle the server off/on) so the host respawns
from the checkout.

## [0.28.0] - 2026-07-28

### Added — stable `spec_id` round-trip for OpenSpec export/sync

`export_openspec` writes `<!-- livespec:id=SPEC-001 -->` under each
`### Requirement:`. `parse_openspec_markdown` / `sync_openspec` prefer that
marker over title-slug ids, so create → export → sync no longer duplicates
`SPEC-001` as `indexing-indexing-workspace-walk`.

### Added — `@spec:` OpenSpec slug allowlist

`parse_annotations(..., known_ids=...)` / `scan_annotations` match kebab
ids already in the store (`@spec:auth-user-login`, `implements auth-user-login`)
without an open kebab regex over prose.

### Added — Express member / wrap handler resolution

`scan_hono_routes` resolves `healthController.check` → `check` and
`wrap(liveness)` → `liveness`, so `find_endpoints(framework="express")`
links those routes to symbols.

### Changed — `create_spec` / `propose_specs_from_codebase` OpenSpec-first ids

Default auto-ids are OpenSpec-shaped slugs (`auth-user-login`). `SPEC-NNN`
remains the collision fallback (MAX numeric, not last-inserted). Dogfood
specs live under `openspec/specs/` with stable `<!-- livespec:id=SPEC-NNN -->`
markers; `docs/requirements/livespec-specs.md` is legacy import-compat.

### Added — `find_endpoints(framework="express")`

Call-style Express routes (`router.get/post/...`) were invisible: the Hono
scanner required the string `hono` in source. Express APIs
(`composer-flight-service`, `composer-service`) therefore reported
`count: 0`. `framework="express"` reuses the same AST scanner for files that
mention `express`, and the default-sweep zero-hint now suggests
`framework='express'` when those files are indexed.

Receiver allowlist (`app` / `router` / `*Router` / …) drops false positives
from `axios.get` / `cache.get` / `headers.get`.

### Changed — OpenSpec is the preferred authoring nomenclature

Guidance and defaults now treat **OpenSpec markdown** (`### Requirement:` /
`#### Scenario:` under `openspec/`) as the authoring source of truth. Livespec
remains the code-graph / Spec↔code engine beneath it. The native
`## SPEC-NNN:` catalog is documented as **legacy import-compat** only.

- Skill + AGENT_PLAYBOOK + README: OpenSpec-first loops; stop forcing
  `fmt="livespec"` on OpenSpec files (`fmt="auto"` / `openspec`).
- `detect_spec_format`: if `### Requirement:` is present, prefer `"openspec"`
  even when `## SPEC-NNN:` headers also appear.
- Config example / tool docstring: `openspec_dir` first; `sync_from` native
  catalogs demoted.

## [0.27.0] - 2026-07-27

### Fixed — `SPEC` was hardcoded as the only valid spec-ID prefix

Any project using its own ID scheme (`BE-RF-102`, `FE-RF-119`, `ADR-007`) could
never use `@spec:` annotations. Two regexes and the normalizer all assumed
`SPEC-NNN`:

- `_SPEC_TOKEN_RE` and `_VERB_RE` (level-2, verb-anchored) each hardcoded
  `SPEC[-_]?\d{1,6}`, so `@spec:BE-RF-102` parsed the verb and then dropped the
  token — the annotation linked to nothing, silently.
- `_normalize_spec` extracted digits from the *whole* string and re-emitted
  `SPEC-NNN`, so even a matching token collapsed namespaces: `BE-RF-56` and
  `FE-RF-56` both became `SPEC-056`.

Measured on a real TS backend + frontend: **1022 annotations, 0 linkable.**

The accepted prefix set is now **derived from the spec IDs already in the
store** (`derive_spec_prefixes`, always unioning `SPEC`) rather than configured.
Deriving it means zero config surface, no drift from reality, and no false
positives — a generic `[A-Z]+-[A-Z]+-\d+` shape was rejected precisely because
it would eat `RFC-2119` and `ISO-8601` out of prose. `scan_annotation_verbs`
builds its token shape from the same derived set, so the diagnostic and the
linker can no longer disagree about what counts as a valid token.

Prefix-preserving normalization keeps the store's existing padding:
`BE-RF-56` → `BE-RF-056`, `SPEC-1` → `SPEC-001`, `SPEC-901` unchanged.
`parse_annotations` defaults to `prefixes=("SPEC",)`, so every existing caller
is byte-identical.

## [0.26.0] - 2026-07-27

### Fixed — the test-file detector was blind to JavaScript/TypeScript

`_is_test_file_path` matched only Python/Go/Rust conventions (`tests/` segment,
`test_` prefix, `*_test.py`, `*_test.go`). Measured on a real TS backend +
frontend: **93 test files, 0 detected.** Two tools were silently wrong as a
result — `find_orphan_tests` returned `count: 0`, which reads as "no orphan
tests" but actually meant "no tests found at all", and `compute_spec_test_coverage`
BFSes forward from the test-symbol set, so an empty seed gave every Spec a 0.0
ratio on a repo with a real suite.

The detector now also matches `__tests__/` and `test` / `spec` path segments,
the `.test.` / `.spec.` / `_spec.` basename suffixes for `.ts .tsx .js .jsx
.mjs .cjs`, and Ruby's `_spec.rb`. Matching is segment- and suffix-anchored, so
`src/contest/index.ts`, `src/latest.ts`, `src/protest.ts` and
`src/attestation.ts` do not match. The duplicate copy of the heuristic nested
inside `find_orphan_tests` was deleted in favour of the shared helper.

Note for trend history: `spec_coverage_snapshot` rows keep the same shape, but
`avg` / `verified_count` will now be non-zero on JS/TS repos where they were 0.0,
so pre-fix snapshots are not comparable with post-fix ones.

### Changed — `audit_coverage` test-coverage counts renamed (response shape)

`specs_with_test_coverage: 17` next to `specs_with_any_test_coverage: 0` read as
corrupt data. They are not contradictory — they measure different mechanisms.
Renamed so the distinction is legible:

| old | new | measures |
|---|---|---|
| `specs_with_test_coverage` | `specs_with_linked_tests` | Specs with ≥1 explicit `relation='tests'` link |
| `specs_with_any_test_coverage` | `specs_with_derived_test_coverage` | Specs whose auto-derived call-graph ratio is > 0 |

No back-compat aliases. The Spec Explorer bundle and README were updated to match.

### Changed — `get_project_overview` no longer ranks test scaffolding as the core

On a real TS backend, 5 of the top 10 PageRank symbols were test infrastructure
(`createMockDb`, `makeModel`, `signTestToken`, `bearerToken`,
`fakeAuthMiddleware`), which defeats the tool's purpose. Symbols in test files
are now excluded from `top_symbols`, in the same spirit as the existing
bundler-output and structural-pattern filters. Nothing is silently dropped: the
new `test_symbols_filtered` field lists them by qualified name. Unlike
`structural_patterns_filtered` (a full DB query) it is collected inside the
ranking loop, so it holds the test symbols that outranked the last returned
entry — the actionable set, not a census.

### Fixed — the same blindness in two sibling detectors

`_is_test_scaffold_path` (endpoint filtering) and the nested `_is_test_path` in
`specs.py` each kept their own narrower copy of the heuristic, so widening the
main one left them Python-only. Verified live on a Hono backend before fixing:
`find_endpoints` listed `POST /register`, `/login`, `/refresh` and `/logout`
from `src/routes/v1/auth.test.ts` **beside the genuine routes of the same name**
in `auth.ts`, with nothing to distinguish them. Both now delegate; the extras
that are scaffolding-but-not-a-test-file (`conftest.py`, `fixtures/`,
`bin/`, `scripts/`) stay where they were.

## [0.25.0] - 2026-07-27

### Fixed — `grep_in_indexed_files` no longer hides an incomplete answer

The tool greps the bodies of files **in the index**. A file present on disk but
never indexed contributes no matches, so the caller saw a clean empty result and
concluded the pattern does not occur. Same failure shape as `find_endpoints`
returning `count: 0` without saying it never swept Hono.

Every response now carries **`scope_fresh`**. When false it is accompanied by
`unindexed_files` / `unindexed_files_count` (files on disk the index has never
seen — these genuinely hide matches) and `stale_files` / `stale_files_count`
(indexed files whose content changed — their *matches are still returned*, since
grep reads current bytes off disk, but their symbols and edges are outdated), plus
a `hint` naming `index_project(workspace=..., force=false)`. The two are reported
separately so `stale_files` is never misread as "matches were hidden".

The verdict is bound to the `path_glob`/`kind` scope actually searched — hence
`scope_fresh`, not `index_fresh`. Claiming more would repeat the overclaim being
fixed. Existing response fields and all parameters are unchanged.

Cost: the change-detection half is free (re-hashes bytes the grep loop already
read). Detecting never-indexed files needs one workspace walk — measured at 18 ms
on this repo's 155 files, no file reads and no parsing.

## [0.24.0] - 2026-07-26

### Changed — the distribution is now `livespec`

**`pip install livespec-mcp` / `uvx livespec-mcp` no longer resolve.** Use
`livespec`. The `livespec-mcp` console command still exists as an alias inside
the package, so a local checkout or an MCP config that invokes it keeps
working; only the *distribution* name changed.

The package, the console command and the GitHub repo now agree — they had
drifted (`livespec-mcp` on PyPI, `livespec` on GitHub), and since PyPI Trusted
Publishing matches on the repository name, every release silently failed with
`invalid-publisher`. That is why 0.23.0's publish workflow failed and why
0.24.0 could not ship until this landed. `livespec-mcp` cannot be reclaimed —
PyPI permanently blocks a deleted project name.

The import package stays `livespec_mcp`; renaming it would churn every module
path and `@spec` link for no user-visible gain.

### The audit

Audit pass against a production Hono/Deno TypeScript backend. The theme: the
tools returned a plausible result instead of admitting they had not looked.

### Fixed

- **Call edges were discarded when the call site sat inside an anonymous scope.**
  `app.post("/", async (c) => { await svc(...) })` — the dominant shape in any
  Hono/Express/Fastify app — produced no symbol for the arrow, so the edge was
  thrown away rather than attributed. `who_calls` returned
  `{"callers": [], "count": 0}` for a function a plain grep finds instantly.
  Edges are now attributed to the nearest named enclosing symbol, falling back
  to a per-file module symbol, so an edge is never dropped for want of a name.
- **`find_dead_code` inherited it**: 807 "dead" symbols, of which 5 of 5 sampled
  were verified alive by grep. An agent trusting that list deletes the service
  layer.
- Pre-existing double count: a nested `const inner = () => {}` had its calls
  attributed to both itself and its enclosing function.
- **`find_dead_code` returned 0 on a TypeScript repo** and `find_endpoints`
  returned 0 on one with 777 routes — a default filter excluded the entire
  corpus and neither said so. Both now report `not_swept` plus a hint grounded
  in real index counts.
- **Read-only tools created a SQLite DB in whatever directory they were pointed
  at.** A typo in `workspace` left an orphan `.mcp-docs/` anywhere, and
  `{"specs":[]}` was indistinguishable from "indexed but empty". Creation is now
  exclusive to `index_project`; reads fail with a structured hint instead.
- **Build output was indexed**: 250 of 466 files were `_fresh/` bundles, and
  `find_symbol("ErrorBanner")` resolved to minified code instead of the
  component. `deno.json` already declared the exclusion; only `.gitignore` was
  being read. `deno.json`/`deno.jsonc`/`tsconfig.json` `exclude` are now honored.
- `list_specs` and `validate_openspec` could exceed the token limit with no
  argument combination that returned. Both are bounded now; `validate_openspec`
  went 56,238 → 2,531 chars and reports a check firing on 185/185 specs once as
  a project-level gap instead of 185 times. `git_diff_impact` honors
  `summary_only`.
- `export_explorer` had no `framework` parameter, so no correct Explorer could
  be generated for a Hono repo. `agent_scratch` validated nothing and had no
  read counterpart.

### Added

- `scan_annotation_verbs` — 763 `@rf:` annotations linked nothing and no tool
  said so. The matcher accepts only `@spec`/`@implements`/`@tests`/`@see`/
  `@references` with a `SPEC-NNN` token, so every one of them was decoration.
  Reports them with `file:line` and `did_you_mean`, suggesting `@spec` when the
  payload looks like a spec id rather than trusting edit distance (which ranks
  `rf`→`see` above `rf`→`spec`).
- `agent_scratch_get`, plus `cursor`/`summary_only` pagination on `list_specs`.

## [0.23.0] - 2026-07-24

> Follows `0.22.0` (published to PyPI from the `v0.22.0` tag). This section
> covers everything since 0.20.0; 0.21.0 was skipped.

### Fixed
- **OpenSpec sync now matches real repo layout (battle-tested against
  Fission-AI/OpenSpec).** Two ingestion bugs surfaced by running `sync_openspec`
  against the real OpenSpec dogfood tree:
  - Archives are read from `openspec/changes/archive/` (the layout the current
    OpenSpec CLI writes) as well as `openspec/archive/`. Previously the
    `archive/` subdir under `changes/` was mistaken for a change named
    "archive" and the real archived changes were skipped.
  - A change-only tree (no `openspec/specs/`) no longer imports in-flight change
    *deltas* as canonical source-of-truth specs — canonical specs come only from
    `specs/` (or from applying changes). The real OpenSpec content parsed and
    `validate --strict`-passed cleanly; a legacy pre-structured archived spec
    (no `### Requirement:` anchors) degrades to zero requirements without error.

### Added
- **PyPI publish via Trusted Publishing** — new `.github/workflows/publish.yml`
  builds + publishes on every `v*` tag using OIDC (no token/secret in the repo);
  guards that the tag matches the package version. One-time trusted-publisher
  config on pypi.org required.
- **`livespec` console command** — an additive alias of `livespec-mcp` so the
  command matches the product name. After a local install both invoke the same
  entry point. The distribution name and `uvx livespec-mcp` are unchanged (no
  break to existing installs/MCP configs).
- **Self-spec `SPEC-013` (OpenSpec interoperability)** — the OpenSpec interop
  modules/tools are now dogfooded on livespec itself (added to
  `docs/requirements/livespec-specs.md` + the `livespec-spec-links.json` seed;
  38 verified links, all resolving).

- **OpenSpec interop — Tier 2 depth.** Three functional gaps from the v0.22
  compatibility pass are now closed:
  - **`RENAMED` deltas** (`## RENAMED Requirements` FROM/TO). The parser reads
    the `- FROM:`/`- TO:` pairs; `apply_spec_change` performs a real *move* —
    it upserts the new requirement and migrates the old spec's traceability
    (`spec_symbol` + `spec_scenario` links) onto it, then drops the old spec
    (schema migration v18 adds `spec_change_delta.rename_from`).
  - **`## Purpose` round-trip.** A capability's Purpose prose is now stored on
    the module (`module.description`) at import and re-emitted verbatim by
    `export_openspec`, instead of being synthesized.
  - **`apply_spec_change` applicability validation + `dry_run`.** Apply now
    returns `warnings` (MODIFIED/REMOVED/RENAMED targeting a spec that doesn't
    exist, ADDED that would overwrite an existing one); `dry_run=True` returns
    the `plan` + `warnings` without mutating.
  - Note: OpenSpec's `openspec/config.yaml` (schema/context/rules) is
    deliberately not generated on export — it is tool-managed config, not
    derivable from the spec set.

### Changed
- Self-spec dogfood files rebranded to `livespec` (headers, SPEC-013 count).

### Fixed (v0.22 compatibility pass)
- **`audit_coverage` now records coverage-trend snapshots on Python 3.10.**
  `from datetime import UTC` (used to timestamp the snapshot) is 3.11+, so on
  3.10 it raised `ImportError` inside a best-effort `try/except` and the
  snapshot was silently never written — the explorer coverage trend stayed
  empty on 3.10 (the project supports `>=3.10`). Switched to
  `datetime.now(timezone.utc)`, which works on every supported version.
- **Python callback arguments now create real caller edges — kills a
  false-positive dead-code class.** Found by dogfooding livespec on itself: a
  function passed as an argument (`Watcher(on_reindex=cb)`,
  `atexit.register(cleanup)`, `sorted(xs, key=fn)`) was never recorded as a
  reference, so it had zero callers and `find_dead_code` flagged it dead (and
  `who_calls`/`analyze_impact` missed the edge). The extractor now emits a
  `callback_arg` ref — mirroring the TS side — conservatively scoped to known
  registration/scheduling callees (`register`/`connect`/`submit`/…) or
  callback-signalling keyword names (`target=`/`key=`/`on_*`), so plain data
  arguments don't inflate the graph. Improves the accuracy of every call-graph
  tool, not just dead-code.

### Added
- **OpenSpec (Fission-AI) full compatibility — round-trip + change lifecycle
  (v0.22).** livespec could *read* OpenSpec markdown since v0.21; it is now a
  first-class citizen of an `openspec/` repo. Three layers landed:
  - **Scenarios are first-class** (schema migration v15, `spec_scenario`).
    OpenSpec's atomic testable unit — the `#### Scenario:` WHEN/THEN block —
    was previously flattened into `spec.description`; it is now modelled as
    rows, surfaced by `get_spec_implementation` (`scenarios[]`,
    `coverage.scenario_count`) and counted in `list_specs` (`scenario_count`).
  - **Export closes the round-trip.** New `export_openspec(out_dir="openspec",
    include_changes=True)` writes the canonical OpenSpec tree
    (`specs/<capability>/spec.md` with `## Purpose` / `### Requirement:` /
    `#### Scenario:`) plus `changes/` + `archive/`. Capability == the spec's
    `module`; only non-deprecated specs are emitted as canonical requirements.
  - **Structural validation.** New `validate_openspec(strict=False)` mirrors
    `openspec validate [--strict]` — the load-bearing check is OpenSpec's
    invariant (every requirement MUST have ≥1 scenario), plus missing
    titles/bodies and (strict) missing RFC-2119 normative keywords.
  - **Change lifecycle** (schema migration v16, `spec_change` +
    `spec_change_delta`). The `openspec/changes/<name>/` package (proposal/
    design/tasks + ADD/MODIFY/REMOVE/RENAME delta requirements) is modelled and
    driven by new tools: `sync_openspec(openspec_dir=None)` imports an entire
    tree (specs + changes) in one call and reads `openspec.json`;
    `list_spec_changes` / `get_spec_change` inspect proposals;
    `apply_spec_change` folds deltas into the canonical spec set (ADDED/
    MODIFIED/RENAMED upsert+activate, REMOVED deprecate); `archive_spec_change`
    marks a change done.
  - **Scenario-level traceability** (schema migration v17, `scenario_symbol`).
    New `link_scenario_symbol(spec_id, scenario_name, symbol_qname, ...)` links
    code/tests to an individual `#### Scenario:` (not just the whole
    requirement) — OpenSpec reasons per scenario. `get_spec_implementation` now
    returns each scenario's linked `symbols` + a `verified` flag, and
    `coverage.scenarios_verified`. Scenario reconciliation on re-import is an
    upsert (matched by `(spec, name)`) so these links survive a re-sync.
  - **Config:** new `[specs].openspec_dir` re-syncs an OpenSpec tree after every
    `index_project`. **Ergonomics:** `capability` accepted as an alias for
    `module` in `list_specs` and returned by `get_spec_implementation`.
  - **Agent discoverability.** The compatibility is now advertised where an
    agent will find it: a new `openspec_workflow` MCP prompt (sync → trace →
    validate → export loop), an OpenSpec section (§5.8) + tool-tier rows in the
    `agent_playbook`, and a line in the MCP server `instructions`. So a
    consuming agent learns livespec speaks OpenSpec without reading every tool
    docstring.
  - Tool count 36 → 44 (29 core + 12 Spec plugin + 3 docs). New agentic core
    tools: `export_openspec`, `validate_openspec`, `list_spec_changes`,
    `get_spec_change`; new always-visible bootstrap tool `sync_openspec`; new
    Spec-plugin tools `apply_spec_change`, `archive_spec_change`,
    `link_scenario_symbol`. New MCP prompt: `openspec_workflow`.
- **Cross-repo route edges (P2) — the call graph crosses the front↔back
  boundary.** The extractor now records HTTP route "sites" into a new
  `route_ref` table (schema migration v14): `role='server'` for backend
  handlers (`@app.get('/x')`, `@app.route('/x', methods=[...])`) and
  `role='client'` for call sites that hit a route (`fetch('/x')`,
  `axios.get('/x')`, `requests.get('/x')`, `httpx.post('/x')`).
  `_resolve_routes` matches them by a normalized path (every framework's
  param syntax — `<int:id>` / `{id}` / `:id` — and bare numeric segments
  collapse to `{}`) and writes `symbol_edge` rows with
  `edge_type='invokes_route'` (weight 0.9 on an exact method match, 0.8 when
  one side's method is unknown; no edge on a method mismatch). Matching is
  **DB-wide**, so it is cross-repo under a shared `group_db` (P1) and
  intra-repo in a monorepo. Surfaced by `who_calls` (new `route_callers`:
  frontend callers of a backend endpoint) and `who_does_this_call` (new
  `invokes_endpoints`). Answers *"I changed this endpoint — what frontend
  breaks?"* across repos, which neither LSP nor spec-authoring tools can. HTTP
  only for now; the TS/Hono server side and gRPC/queues follow. INSERT OR
  IGNORE / weight-MAX resolver invariant preserved.
- **Cross-project Spec membership via a shared group DB (P1).** A new
  `.livespec.toml` `[workspace] group_db = "..."` key routes several repo
  roots into one database (each keeps its own `project_id`), so a Spec in one
  repo can `link_spec_symbol` / `bulk_link_spec_symbols` a symbol that lives
  in another repo of the group, and `get_spec_implementation` surfaces code
  from every repo. Symbol resolution is home-project-first, then the rest of
  the group. Fully backward-compatible: absent `group_db` → byte-identical
  single-repo behaviour (the DB stays at `<repo>/.mcp-docs/docs.db`, resolution
  stays home-only). Docs/Explorer remain per-repo. First half of the
  polyrepo/microservices pillar; the cross-repo *call graph* (route edges)
  follows.
- **OpenSpec (Fission-AI) interop in `import_specs_from_markdown`.** The tool
  now auto-detects and ingests the OpenSpec markdown dialect
  (`### Requirement: <name>` anchors with SHALL prose + `#### Scenario:`
  WHEN/THEN blocks) alongside the native `## SPEC-NNN:` format. The
  requirement name becomes the spec title, a deterministic slug becomes the
  `spec_id`, and requirements under `## REMOVED Requirements` import as
  `deprecated` (else `active`). A `fmt` parameter (`"auto"` default |
  `"livespec"` | `"openspec"`) forces the dialect, and pointing `path` at an
  `openspec/` **directory** walks its whole `specs/`/`changes/` tree
  (capability = folder name → `module`). Positions livespec as the
  traceability/graph layer beneath spec-driven-development authoring tools.

## [0.20.0] - 2026-07-16

### Breaking — RF → Spec nomenclature + taxonomy (hard cut, no aliases)
- **Taxonomy:** `RF` (Functional Requirement) generalized to `Spec`, a
  broader concept with a `kind` column: `functional_requirement`,
  `non_functional_requirement`, `adr`, `design`, `constraint`, `epic`,
  `other`. RF was too narrow — a `Spec` can now model ADRs, NFRs, and
  other non-functional artifacts alongside functional requirements.
- **Schema (migration v11):** `rf` → `spec`, `rf_symbol` → `spec_symbol`,
  `rf_dependency` → `spec_dependency`, `rf_coverage_snapshot` →
  `spec_coverage_snapshot`; `rf_id` columns → `spec_id`; new `spec.kind`
  column (defaults to `functional_requirement` on migrated rows).
  Existing `RF-NNN` string ids are preserved as-is (not renumbered);
  new specs generate `SPEC-NNN` ids.
- **Annotations:** `@rf:` → `@spec:`, `@not_rf` → `@not_spec`. Markdown
  spec imports now parse `## SPEC-NNN: Title` headings (was `## RF-NNN:`).
- **Tools renamed** (no old-name aliases — calling a dropped name is a
  hard error): `list_requirements`→`list_specs`,
  `get_requirement_implementation`→`get_spec_implementation`,
  `propose_requirements_from_codebase`→`propose_specs_from_codebase`,
  `bulk_link_rf_symbols`→`bulk_link_spec_symbols`,
  `import_requirements_from_markdown`→`import_specs_from_markdown`,
  `create_requirement`→`create_spec`, `update_requirement`→`update_spec`,
  `delete_requirement`→`delete_spec`, `link_rf_symbol`→`link_spec_symbol`,
  `link_rf_dependency`→`link_spec_dependency`,
  `unlink_rf_dependency`→`unlink_spec_dependency`,
  `get_rf_dependency_graph`→`get_spec_dependency_graph`,
  `scan_rf_annotations`→`scan_spec_annotations`,
  `scan_docstrings_for_rf_hints`→`scan_docstrings_for_spec_hints`.
  `analyze_impact(target_type="requirement")` → `target_type="spec"`.
  `generate_docs(target_type="requirement")` → `target_type="spec"`.
- **`list_specs`** gains a `kind` filter alongside `status`/`module`/`priority`.
- **Markdown importer parses `kind`:** `**Kind:** adr` / `**Tipo:** nfr` (Spanish/
  English synonyms for all 7 kinds) sets `spec.kind` on import; defaults to
  `functional_requirement` when omitted, same as before.
- **Explorer bundle surfaces `kind`:** `data.json` specs now carry `kind`; the
  UI renders a compact FR/NFR/ADR/Design/... chip on the spine card and detail
  header, and `kind` is searchable in the spec filter box.
- **Plugin `livespec-rf` renamed to `livespec-spec`.**
- **Config:** `.livespec.toml` `[requirements]` table renamed to `[specs]`
  (`sync_from`, `links_seed` keys unchanged).
- **Resources:** `project://requirements` → `project://specs`,
  `project://requirements/{rf_id}` → `project://specs/{spec_id}`,
  `doc://requirement/{rf_id}` → `doc://spec/{spec_id}`.
- **Prompts renamed:** `audit_requirement_coverage`→`audit_spec_coverage`,
  `extract_requirements_from_module`→`extract_specs_from_module`.
- **Payload keys renamed** across `analyze_impact`, `audit_coverage`,
  `git_diff_impact`, `export_explorer`'s `data.json`, e.g.
  `dependent_requirements`→`dependent_specs`,
  `requirements_touched`→`specs_touched`,
  `rf_coverage`→`spec_coverage`, `requirements`→`specs`,
  `audit_coverage`'s `modules_without_rf`→`modules_without_spec`
  (counts, list, and `next_cursor` key — missed in the initial pass,
  caught during live MCP revalidation after reconnect).
- **Explorer bundle:** rebuilt HTML/JS labels, ids, routes and CSS classes
  (`#rfnav`→`#specnav`, `.spine .rf`→`.spine .spec`, etc.) — re-run
  `export_explorer` (or `index_project(explorer=True)`) to regenerate.
- **Scripts renamed:** `scripts/apply_rf_links.py`→`scripts/apply_spec_links.py`,
  `scripts/sync_livespec_rfs.py`→`scripts/sync_livespec_specs.py`.
  `docs/requirements/livespec-rfs.md`→`livespec-specs.md`,
  `livespec-rf-links.{md,json}`→`livespec-spec-links.{md,json}`.
- No temporary aliases or deprecation shims — single breaking release.
  Migration v11 handles existing databases transparently on next
  `index_project`; callers must update tool/field names in one pass.

### Fixed — packaging & boot (audit batch P1)
- **Package builds again**: the duplicate `force-include` of `templates/`
  (already shipped via `packages`) hard-failed `uv build` / any install
  from sdist or git. The force-include now ships only
  `docs/AGENT_PLAYBOOK.md` into the wheel. CI gained a `ruff + uv build`
  job that verifies wheel contents (schema.sql + playbook) so packaging
  regressions fail fast.
- **`LIVESPEC_PLUGINS` no longer bricks fresh sessions**: with the env var
  set and no cached session workspace, `tools/list` used to construct
  state with `workspace=None` and die with `WorkspaceRequiredError`
  before the override was ever read — which also blocked every
  subsequent `tools/call`. The override is now parsed directly without
  touching state.
- **Unknown `LIVESPEC_PLUGINS` values fall back to DB detection** (with a
  logged warning) instead of silently hiding every plugin on a typo like
  `specs`.
- **`agent_playbook` prompt works on installed (non-checkout) deployments**:
  it now loads the packaged copy via `importlib.resources`, falling back
  to `docs/` in checkouts. Previously site-packages installs always got
  the "playbook file missing" stub.
- **Instrumentation middleware no longer masks workspace errors**: calls
  without a `workspace` used to trigger an unconditional
  `mkdir .mcp-docs-agent-log-fallback` in the server CWD — replacing the
  actionable "workspace is required" error with `Permission denied` on
  read-only CWDs and littering junk dirs on writable ones. Workspace-less
  calls now dispatch untouched; a malformed `.livespec.toml` also no
  longer fails every tool call through the logging-enabled check.
- **CLI**: `--version` flag; `sqlite3.DatabaseError` (corrupted
  `docs.db`) and `PermissionError` (read-only workspace) now exit with
  actionable one-line errors instead of tracebacks.
- **Dependencies**: dropped unused `rank-bm25`; pinned `fastmcp>=3,<4`
  (the middleware imports `fastmcp` internals that a 4.x could move).
- Generic `workspace` parameter examples in every tool schema (the
  author's personal machine paths shipped in the public schema before).
- sdist no longer packages `.coverage`, stray PNGs, or `.playwright-mcp/`.

### Fixed — storage & concurrency (audit batch P2)
- **Migrations are now transactional** (schema migration framework): each
  migration + its `schema_migrations` bookkeeping row commit as one unit.
  A crash mid-`_m011` (the RF→Spec rename) previously left the DB
  half-renamed — with the guard being skip-on-rerun, the populated legacy
  tables were stranded and empty `spec*` shells served every query forever.
- **`UNIQUE(project.root)`** (migration v12): `get_or_create_project` was
  SELECT-then-INSERT with no constraint, so a race (two threads, or the
  MCP server + `livespec-mcp index` CLI in another process) created
  duplicate `project` rows and silently split symbols/specs/coverage
  across two `project_id`s. The migration dedupes existing duplicates
  (repointing child rows), the resolver is now `INSERT OR IGNORE` +
  re-SELECT, and `AppState.project_id` is cached after first resolution.
- **Graph cache no longer serves a half-built graph**: the cache generation
  now keys on the latest *finished* index run with `files_changed > 0`.
  Previously a `load_graph` during an in-flight index could cache partial
  (uncommitted) state under the key that stayed current after the run,
  and every no-op reindex (each watcher tick) needlessly rebuilt the
  ~4s / 183MB graph.
- **Watcher isolation**: `index_project(watch=True)` now reindexes on a
  dedicated WAL connection instead of the shared tool connection —
  removing dirty reads and the "unlocked write joins the indexer
  transaction and gets silently rolled back" hazard. On LRU eviction /
  `reset_state`, a workspace's watcher is stopped before its connection
  is closed (it used to keep firing reindexes against a closed DB).
- **`needs_reextract` survives a failed run**: the forced-re-extract flag
  is now cleared inside the commit transaction only after a successful
  index, instead of up front. A crashed forced run no longer leaves
  migration-added columns (`visibility`, `decorators`) NULL forever.
- **Deletion-only reindex prunes chunks**: `git rm`-ing a file now rebuilds
  chunks so FTS + vector search stop returning hits for deleted files.
- **Index run is atomic**: ref resolution, annotation scan, manual-link
  restore, counts, and the run-finish `UPDATE` now run inside the same
  transaction as the symbol writes (previously autocommit — thousands of
  per-statement WAL commits, and a crash mid-resolve left content hashes
  updated but edges unresolved, which the next incremental run skipped).
- **`PRAGMA busy_timeout = 30000`**: cross-process writers no longer hit
  `database is locked` after 5s during a cold index.
- **schema.sql now defines** `symbol_ref.scope_module`,
  `spec_coverage_snapshot`, and `agent_scratch` so a fresh install and a
  migrated DB converge (they were migration-only before).
- **`chunk_au` FTS trigger** only fires on real text changes
  (`WHEN old.text IS NOT new.text`), ending the FTS write-amplification
  where every `embed_pending` timestamp UPDATE rewrote the chunk in FTS5.
- Guarded the `mtime` `stat()` against a file vanishing mid-index (it was
  outside the read try/except and could abort the whole run).

### Fixed — domain correctness (audit batch P3)
- **Impact traversal is BFS, not DFS** (`descendants_within` and the two
  inline copies in `compute_spec_test_coverage` and the spec dependency
  walk): a node reachable within `max_depth` via a short path is no longer
  dropped because a longer path discovered it first. `who_calls`,
  `who_does_this_call`, `analyze_impact`, `find_orphan_tests`, and coverage
  were under-reporting blast radius / falsely flagging specs untested.
- **Multi-chunk symbols keep all their chunks**: `upsert_chunks` grouped
  the delete-then-insert per source instead of deleting inside the loop —
  previously a symbol that split into N chunks kept only the last one
  (and returned aliased rowids), making large symbols searchable by only
  their final fragment. Unchanged symbols now reuse their rows (preserving
  embeddings) instead of re-inserting.
- **Transient parse errors no longer destroy Spec↔code links**: when a
  Python file fails to parse (saved mid-edit), the indexer preserves its
  existing symbols (and the `spec_symbol` links riding on them) and retries
  on the next index instead of wiping them via cascade.
- **Conditionally-defined Python symbols are extracted**: functions/classes
  under `if TYPE_CHECKING:`, `try/except` import shims, `with`, `for`,
  `while`, and `match` bodies were invisible (missing symbols + false
  dead-code positives on their callers).
- **Chained method calls each record an edge**: `promise.then(h).catch(e)`
  now emits refs for both `then` and `catch` (the old text-split dropped
  every non-first segment of a call chain — pervasive in JS/TS/Java).
- **`.tsx` files get import scoping and exported visibility** (they were
  excluded from the JS/TS import + visibility scans, so every ref in a
  `.tsx` file was unscoped and no React component was ever `exported`).
- **`@spec:` annotation verb boundary**: `@specifically`, `@testsuite`,
  `@seed` no longer create confidence-1.0 Spec links (the verb matched as
  a prefix of a longer word). Negation list gained
  `cannot/can't/won't/isn't/shouldn't/wouldn't`.
- **Nested-def calls attributed once**: a call inside an inner function/
  method is no longer also attributed to every enclosing symbol (a class no
  longer appears to call what its methods call), shrinking edge inflation.
- **Markdown spec importer** ignores `## SPEC-NNN:` headers inside fenced
  code blocks (no more phantom specs) and only treats a line as metadata
  when a key sits at its start (prose like "must show status: active" is no
  longer swallowed and mis-parsed).
- **`body_hash` drifts on whitespace inside string literals** (`"pad "` vs
  `"pad"`) — it was stripping string-content tokens.
- **Vector search over-fetches proportionally** in a multi-project DB so
  the KNN's post-JOIN project filter can't starve results.
- **Edge weights refresh monotonically** (`ON CONFLICT DO UPDATE SET
  weight = MAX(...)`) so a disambiguated edge upgrades from 0.5 to 1.0
  without ever downgrading or deleting (resolver stays INSERT-only).
- **Watcher relevance check is workspace-relative**: a workspace under a
  path segment like `build/` or `.work/` no longer rejects every event and
  silently goes dead. Off-by-one in split-chunk line ranges corrected;
  seeded-link `confidence` is preserved instead of forced to 1.0.

### Fixed — tools layer (audit batch P4)
- **`analyze_impact(target_type="spec")` honors the pagination contract**:
  it returned three FULL unpaginated symbol lists (depth-5 cones unioned
  over every linked and dependent-spec symbol) — the 4-7M-char payload
  class the v0.7 contract exists to prevent. Now paginated
  (`limit`/`cursor`), `summary_only` returns counts, and `min_weight` is
  applied like the symbol/file branches.
- **`git_diff_impact` detects renames**: it now uses
  `git diff --name-status -M` and includes a rename's OLD path (where the
  indexed symbols live), so the caller cone / affected specs / suggested
  tests for a renamed+edited file aren't silently dropped.
- **git ref option injection closed**: `--end-of-options` guards the
  caller-supplied `base_ref`/`head_ref` range so a ref beginning with `-`
  can't be parsed as a git option (e.g. `--output=` → file write).
- **Unbounded `IN (...)` queries chunked**: a depth-5 cone larger than
  SQLite's host-parameter cap (999 / 32766) no longer raises a raw
  `OperationalError`; the seven affected queries run in parameter-safe
  chunks.
- **Workspace errors are shaped**: a missing / non-existent `workspace`
  now returns `{error, isError, hint}` (a new pre-validating middleware)
  instead of a raw protocol error — the most common agent mistake.
- **`create_spec`**: auto-numbering uses MAX(spec_id)+1 (was
  last-inserted, which collided on out-of-order/imported ids), and a
  duplicate id returns a shaped error instead of leaking
  `sqlite3.IntegrityError`.
- **Stable cursor ordering**: `find_orphan_tests` and
  `grep_in_indexed_files` now `ORDER BY` a stable key so a paginated walk
  spanning a re-index can't skip/duplicate rows.
- **Explorer per-Spec `endpoints`** are the intersection of a Spec's
  symbols with the real endpoint surface (the old filter was always true,
  labeling every linked symbol an owned endpoint and inflating
  `dashboard.with_endpoints`). `compute_endpoints` is now computed once
  per bundle build instead of twice.
- **`agent_scratch` notes are readable**: `quick_orient` now surfaces a
  symbol's scratch note (the tool was write-only — nothing ever read the
  notes back).
- **`audit_coverage` stops writing on read**: the coverage trend snapshot
  is recorded only on the primary (first-page, full) fetch, not on
  `summary_only`, cursor pages, or every Explorer bundle rebuild.
- **`list_specs` `has_implementation`** is filtered in SQL before the
  LIMIT (a page could silently shrink to 0 while matching specs existed
  beyond the limit).
- **`find_symbol`** escapes LIKE wildcards (a query with `%`/`_` matches
  literally) and clamps a negative `limit` (was `LIMIT -1` = unbounded).
- **`bulk_link_spec_symbols`** rejects an invalid `relation` (a typo like
  `implement` used to store silently, invisible to every
  `relation='implements'` query) and a non-numeric `confidence` with a
  shaped per-mapping error instead of a raw `ValueError`.

### Performance (audit batch P5)
- **Chunk rebuild preserves embeddings**: `rebuild_chunks` no longer
  `DELETE`s every chunk up front (which reset every `embedded_at` to NULL
  and forced a full re-embed on any edit). It upserts each source — reusing
  a source's rows verbatim when unchanged — then deletes only chunks whose
  source disappeared, and reads each file ONCE (all its symbols share the
  read) instead of once per symbol. Orphaned `chunk_vec_*` rows (vectors for
  deleted chunks) are pruned so the vec index stops growing monotonically.
- **Coverage audit is O(V+E), not per-symbol cones**: the implicit-coverage
  split in `audit_coverage` now runs a single multi-source forward BFS from
  the spec-linked symbols instead of a depth-10 backward cone per symbol per
  orphan file (minutes → sub-second on a spec-adopting Django), and batches
  the file→symbol lookup into one scan instead of a query per file.
- **PageRank cached per graph**: `quick_orient`, `get_project_overview`, and
  `propose_specs_from_codebase` share a memoized PageRank on the (already
  run-cached) `GraphView` — it was recomputed on every call (measured 5.4s
  on Django's 465K-edge graph).
- **`find_dead_code` parses each file once**: the five Python dead-code scan
  helpers now share one `(path, mtime)`-keyed AST-parse cache (was ~5 parses
  per file, ~11K per call on Django) and re-parse after an edit + re-index
  (the old path-only cache went stale).
- **sqlite-vec loads once per connection** instead of on every `vec_search`
  and lanes-payload call.

## [0.19.0] - 2026-06-30

### Changed — brownfield RF bootstrap
- **`import_requirements_from_markdown`** always visible in core menu (no
  chicken-and-egg: RF rows no longer required to see the import tool).
- **`[requirements].sync_from`** + **`links_seed`** in `.livespec.toml` — post-
  `index_project` hook re-imports markdown specs and optional
  `bulk_link_rf_symbols` seed (`domain/requirements_sync.py`).
- **`scripts/sync_livespec_rfs.py`** — run sync without full re-index.
- **`find_endpoints`**: pytest fixtures and `tests/**` scaffolds excluded from
  default sweep (`framework='pytest'` still lists fixtures).
- **`import_requirements_from_markdown`**: warns on duplicate `## RF-*` headings
  across different markdown paths.
- **`bulk_link_rf_symbols`**: actionable `hint` when qname looks like a test
  module (`tests.pkg.mod`) instead of a test function.
- **`embed_chunks`**: install hint (`uv pip install -e ".[embeddings]"` + MCP
  reconnect) when extras missing.
- **Explorer**: `coverage_source === 'derived'` shows **integration-only** badge.
- **`agent_scratch_clear(qname=...)`** — clear one note; omit to clear all.
- **Resource URIs** documented in `resources.py` (`project://`, `doc://`,
  `code://`; no `livespec://` alias).

### Added — FastAPI onboarding installer
- **`livespec-mcp fastapi init [path]`** — index + Explorer bundle + autowire +
  installs `.cursor/rules/livespec-fastapi.mdc`, `.cursor/skills/livespec-fastapi/`,
  and `.livespec/SESSION_PROMPT.md` from shipped templates.
- Templates live under `src/livespec_mcp/templates/fastapi/`.

### Added — FastAPI HTTP routes in Explorer
- **Python HTTP route extraction** (`domain/extractors.py`): AST parse of
  `@app.get("/path")`, `@router.post(...)`, `api_route`, Flask `route` →
  `http_method` / `http_path` on `compute_endpoints` entries (Explorer + MCP).
- **Explorer HTTP Try-it**: base URL input + **Execute** (`fetch`) for
  GET/POST/PUT/PATCH/DELETE when `method` + `path` are known; CORS note in UI.
- **`livespec_mcp.explorer.fastapi`**: `enable_explorer(app)`,
  `explorer_lifespan`, `LivespecExplorerMiddleware` — mount at runtime without
  patching `main.py`.
- **Autowire** emits `mount_explorer(app, prefix="<mount_path>")` from
  `[explorer].mount_path` in `.livespec.toml`.

### Added — FastAPI explorer autodetect
- **`index_project` FastAPI autodetect**: `_should_build_explorer` builds the
  RF Explorer bundle on first index when `find_fastapi_entrypoints` finds
  `app = FastAPI(...)` in `main.py` / `app.py` (in addition to
  `explorer=True` or an existing `.mcp-docs/explorer/` bundle).

### Added — agent tooling
- **`grep_in_indexed_files`**: pattern search limited to indexed workspace
  files (paginated).
- **`agent_scratch` / `agent_scratch_clear`**: per-project agent notes in SQLite
  (schema migration v10).
- **Optional agent call log**: `[agent] log_calls = true` in `.livespec.toml`
  → `.mcp-docs/agent_log.jsonl` (`instrumentation.py`).
- **`payload_warning`** on `who_calls`, `analyze_impact`, `git_diff_impact`
  when estimated payload is large and `summary_only` was not used.

### Changed — tool surface
- **`export_explorer`** promoted to always-visible core (not gated by docs
  plugin). Default core menu **24** tools (+ plugins when workspace qualifies).

### Added — CI PR RF impact comment
- **`.github/workflows/livespec-pr-comment.yml`**: on `pull_request`, runs
  `scripts/pr_diff_impact.py` (indexes + `compute_diff_rf_impact`) and posts
  a markdown table of touched RFs via `gh pr comment` when `GITHUB_TOKEN` is
  available; skips posting gracefully when the token is absent.

### Changed — Explorer Overview trend UX
- **Overview landing** shows a compact coverage trend (SVG sparkline + last-3
  snapshot table for `avg_test_coverage`) when `DATA.trend` has snapshots;
  the Changes tab keeps the full bar strip.

### Added — docs
- **README** "FastAPI integration" section (install → index → `/explorer` +
  Try-it HTTP).

## [0.18.0] - 2026-07-01

### Added — per-workspace plugin menu
- **`PluginVisibilityMiddleware`**: RF mutation (10) and docs plugin (4) tools
  stay registered at boot but are **hidden from `tools/list`** and **blocked on
  `tools/call`** until the workspace has `rf`/`doc` rows (or an explorer bundle
  on disk for docs) or ``LIVESPEC_PLUGINS`` includes the plugin. Session caches
  the last ``workspace=`` from tool calls so the menu updates after the first index.
- **`livespec-mcp explorer serve [path]`**: local preview at
  `http://127.0.0.1:8765/explorer/` (`/` and `/index.html` redirect there).
- **`src/livespec_mcp/explorer/`** package: `mount_explorer`, `serve_explorer`,
  `create_explorer_host_app`, FastAPI autowire (`autowire.py`).

### Changed — RF Explorer UX
- **FastAPI `/explorer` mount**: `from livespec_mcp.explorer import mount_explorer;
  mount_explorer(app)` serves the static bundle at `/explorer` (SPA fallback for
  sub-routes). On `export_explorer` / `index_project(explorer=True)`, livespec
  **auto-wires** `mount_explorer(app)` into the first ``app = FastAPI(...)``
  module (`main.py` / `app.py`) when `[explorer] auto_mount = true` (default).
- **Landing at `/explorer`**: client-side router + Overview home; API tab uses
  Swagger-style collapsible operations. Hash routing when the bundle is opened
  from `file://` or a plain static server at bundle root (no `/explorer` prefix
  in the URL path).

### Fixed — search
- Vector lane falls back to FTS-only when the embedder is offline.
- Snake_case queries (`index_project`) tokenize correctly for FTS5 (`index OR project`).

## [0.17.0] - 2026-06-25

### Added — Diff→RF "Changes" view
- `export_explorer(base?, head?)` bakes a **Changes** section: which RFs a
  diff touches + their test coverage, via a new
  `compute_diff_rf_impact(st, base, head)` (reuses the existing
  `git_diff_impact` walk — factored into a shared `_git_diff_changed_files`
  helper). Default range: `main..HEAD`, falling back to `HEAD~1..HEAD`;
  omitted when not a git repo. The PO/reviewer's "what does this branch
  touch" view.

### Added — coverage drill-down (uncovered symbols)
- `audit_coverage`'s per-RF `rf_coverage` now includes `uncovered_symbols`
  (+ `uncovered_symbols_count`): the implementing symbols with no test
  (derived or explicit), capped at 50. The explorer renders it as a
  collapsible "Uncovered symbols" block per RF — actionable "write a test
  for these".

### Added — coverage trend over time
- New `rf_coverage_snapshot` table (migration v9) + `storage/trends.py`
  (`record_snapshot` / `read_trend`). `audit_coverage` records a snapshot,
  **deduped on change** (an identical avg + verified_count since the last
  snapshot is a no-op, so repeated explorer exports don't spam the series).
  The explorer shows a coverage sparkline + per-snapshot strip (`trend` in
  data.json).

### Added — explorer freshness on index
- `index_project(explorer=False)` auto-regenerates the explorer bundle when
  `.mcp-docs/explorer/` already exists (or `explorer=True`), best-effort (a
  failure never breaks indexing). Payload gains `explorer_regenerated`.
  Keeps the static page current without a manual `export_explorer`.

### Added — reproducible RF links
- `docs/requirements/livespec-rf-links.json` (the implements/tests links) +
  `scripts/apply_rf_links.py` make the self-RF *links* reproducible from a
  clone, completing the RF-definition reproducibility from v0.16:
  `index_project` → `import_requirements_from_markdown` →
  `python scripts/apply_rf_links.py`.

## [0.16.0] - 2026-06-25

### Added — automatic RF test coverage (call-graph derived)
- `audit_coverage` now **derives** per-RF test coverage from the call
  graph: a requirement's implementing symbol counts as tested when a
  test symbol's forward call-cone reaches it (bounded depth 3), unioned
  with explicit `relation='tests'` links. New additive payload — a
  per-RF `rf_coverage` list `{rf_id, title, test_coverage_ratio,
  tested_symbols, total_symbols, coverage_source}` (`coverage_source` ∈
  derived / explicit / both / none) plus rollups `avg_test_coverage`
  and `rfs_with_any_test_coverage`. The legacy explicit-link fields
  (`rf_test_coverage`, `rfs_with_test_coverage`) are unchanged. RF
  test-coverage now works automatically for any project whose tests
  call the code directly — no hand-linking required; explicit links
  remain the fallback for in-process MCP/RPC suites the call graph
  cannot follow.

### Changed — RF Explorer surfaces real test coverage
- The explorer's per-RF view shows a **Test coverage %** meter (distinct
  from the existing **Link confidence %** meter) with a `coverage_source`
  badge ("auto-derived (call graph)" vs "explicit test links"); the
  dashboard gains an **Avg test coverage** KPI; `dev_state` flips to
  `verified` whenever an RF has any test coverage. Computed from a single
  `compute_coverage` call (no extra graph load).

### Fixed — RF Explorer polish (Mermaid render + endpoints)
- **Dependencies tab no longer errors.** Mermaid v10 rejects CSS
  `var(...)` inside `classDef`; the topology emitted
  `classDef … fill:var(--mm-*)` → "Syntax error in text". Colours are now
  resolved to concrete values at build time (light/dark still tracked),
  and node/edge labels are HTML-entity-escaped (`& < > "`) so titles like
  "Dead-code & coverage" / "RF↔code" render.
- **Endpoints tab cleaned up + grouped.** `pytest.fixture` entries (test
  infrastructure, not API surface) are split into a separate collapsed
  list and excluded from the endpoint count (57 → 50: 33 tools + 9
  resources + 8 prompts). The tab groups by kind (Tools / Resources /
  Prompts) Swagger-style with per-endpoint signature + RF chips, a
  **copy-call** snippet per endpoint (MCP tool-call skeleton; static spec
  view — no live execution without a server), and a note saying so.

### Added — reproducible self-RFs
- `docs/requirements/livespec-rfs.md` ships livespec's own 12 requirements
  (RF-001..RF-012) in the `import_requirements_from_markdown` format, so a
  fresh clone can regenerate the RF definitions deterministically
  (`index_project` → `import_requirements_from_markdown`).
  `docs/requirements/livespec-rf-links.md` documents the symbol-link seed
  honestly (links are bulk-seeded / `@rf:`-annotatable, not committed
  per-symbol).

## [0.15.0] - 2026-06-25

### Added — RF Explorer (`export_explorer`): auto-generated web view
- New **`export_explorer`** tool (in the `livespec-docs` plugin) writes
  a self-contained static bundle to `.mcp-docs/explorer/`: `data.json`
  (the machine-readable "spec") + `index.html` (a zero-dependency,
  no-server viewer opened straight from `file://`). It is
  Swagger-for-your-codebase but **organised by Requirement** — an RF
  spine with each RF's implementing symbols (+ signatures), owned
  endpoints, RF→RF dependency topology (Mermaid), a framework-aware
  endpoint lens, and a coverage-gaps view. Pure projection of the RF
  graph: re-run to refresh, no daemon, local-first preserved. Tool
  count 32 → 33. The viewer is light/dark, keyboard-navigable, and
  inlines its data so it works fully offline (except the Mermaid CDN,
  which degrades gracefully).
- **Stakeholder / Product-Owner framing.** The view leads with a
  project **status dashboard** (counts per development state, %
  implemented, # verified, # exposing endpoints) and a per-RF
  **`dev_state` derived from code evidence** — `not_started` (no
  implementing symbols) → `in_progress` → `implemented` → `verified`
  (has test-relation links) — rather than a hand-maintained field.
  Each RF leads with its plain-language description and state; the
  symbol/signature table is collapsed under "Technical detail". The
  declared `status` is shown alongside and **flagged when stale**
  (e.g. declared "draft" but the code shows it implemented). The
  per-RF `coverage` number is labeled honestly as **link confidence**
  (mean confidence of the RF↔symbol links), never as test coverage.

### Added — `find_symbol` typo suggestions
- `find_symbol` with zero matches now includes a `did_you_mean` list
  (same suggester as the not-found errors) instead of a bare empty
  result — found dogfooding v0.14.0 through the workflow runner proxy: a typoed
  query left the agent at a dead end. Key absent when there are
  matches or no close candidates.

### Fixed — `find_endpoints` now detects plugin-registered tools
- `find_endpoints` missed tools registered through the `livespec-rf`
  plugin (decorated via `mutation_tool`/`agentic_tool` aliases of
  `mcp.tool`). It now unions the decorator-alias set — the same
  mechanism `find_dead_code` already used — so the full tool surface
  is reported, not just direct `@mcp.tool` decorations.

### Changed — `propose_requirements_from_codebase` default depth 2 → 3
- The default `module_depth` was 2, which collapsed deep packages
  (e.g. an entire `src/<pkg>` subtree, hundreds of symbols) into one
  giant, auto-mislabeled RF. The default is now **3** for sub-module
  granularity; the parameter remains fully overridable.

### Added — `find_orphan_tests` caveat for in-process MCP suites
- The payload now carries a `caveat` field flagging that the count is
  an upper bound: tests that exercise code through FastMCP
  `Client(mcp)` indirection reach zero production symbols in the
  static call graph and therefore look orphaned when they are not.

### Fixed — package imports cleanly from source
- `livespec_mcp.__version__` no longer raises when the distribution
  metadata is absent (running straight from `src/`); it falls back to
  `0.0.0+source`. `pytest` config gained `pythonpath = ["src"]` so the
  suite is runnable without an editable install (CI/from-source).

## [0.14.0] - 2026-06-12

Personal-fit sprint (multi-repo friction) + v0.13 framework sprint —
v0.13 was never tagged, so this release ships both batches.

### Fixed — embedding model cache survives reboots
- fastembed's default cache is `$TMPDIR/fastembed_cache` — wiped on
  every reboot on tmpfs systems, silently re-downloading ~200MB of
  model weights. Models now cache in
  **`~/.cache/livespec-mcp/fastembed`** (XDG-aware, shared across all
  workspaces). An explicit `FASTEMBED_CACHE_PATH` env var still wins.
  The unused per-workspace `Settings.models_dir` field was removed —
  per-workspace model copies were never the right design.

### Added — index-freshness recipe for Claude Code
- README documents a `PostToolUse` hook that runs
  `livespec-mcp index "$CLAUDE_PROJECT_DIR"` in the background after
  every Edit/Write — incremental hash-skip makes no-op runs cheap.
  This is the recommended freshness mechanism for single-user
  sessions; the watcher remains for multi-agent-free environments.

### Added — closure-capture detection for TS/JS/TSX + Rust
- **`find_dead_code(include_non_python=True)` no longer flags nested
  named functions referenced in their parent's body** — the
  `new Watcher(onEvent)` / `let cb: fn() -> i32 = on_event;` callback
  pattern. Port of the Python v0.8 fix #11 scan to tree-sitter; open
  since v0.8. Go is exempt by design (no named nested functions exist —
  closures are anonymous and never become symbols).

### Fixed — resources broken under multi-tenant (since v0.12)
- **Every `project://` / `doc://` / `code://` resource raised
  `WorkspaceRequiredError` in real use** since v0.12 made `workspace`
  per-call (resources have no parameter channel; the in-repo test
  fixture masked it). Resources now bind to the **most recently used
  workspace** (whatever the last tool call touched) — correct by
  construction for single-repo sessions. Before any tool call, JSON
  resources return an `mcp_error`-shaped payload with a hint; text
  resources a one-line explanation.
- **Resource error payloads now use the `mcp_error` shape**
  (`{error, isError, hint?}`) instead of ad-hoc `{"error": ...}` JSON —
  closes the v0.6 P4 contract gap for the resource surface.

### Changed — explicit unsupported-language reporting
- Files whose extension maps to a language **without an extractor**
  (c, cpp, c_sharp, kotlin, swift, scala) are no longer indexed as
  silent zero-symbol rows. They're skipped at walk time and counted in
  a new `languages_unsupported` payload key on `index_project`
  (`{"cpp": 12, ...}`), so agents see the coverage gap instead of
  inferring it. `.livespec.toml [index].languages` now validates
  against extractor-supported labels only.
- `index_project(force=True)` restores manual RF links with one
  set-based `INSERT..SELECT` instead of two queries per link.

### Fixed — watcher reindex failures now logged
- The debounced watcher worker swallowed every reindex exception
  (`except Exception: pass`). Still survives bad runs, but now logs the
  traceback under the `livespec.watcher` logger.

### Added — headless CLI subcommands
- **`livespec-mcp index <path> [--force] [--embed]`** and
  **`livespec-mcp status <path>`** run the exact same pipeline as the
  `index_project` tool / `project://index/status` resource and print
  JSON to stdout — index from cron, systemd timers, pre-commit hooks or
  CI without an MCP host in the middle. Errors go to stderr with exit
  code 1. `livespec-mcp` with no arguments (and the explicit
  `livespec-mcp serve`) remains the stdio MCP server, so existing
  mcp.json entries are untouched.

### Added — `.livespec.toml` per-repo config
- **Optional `.livespec.toml` at the workspace root** tunes indexing
  per-repo, loaded fresh on every `index_project` call (no restart).
  `[index]` table: `ignore` (gitignore-syntax patterns that **outrank**
  `.gitignore`, negations included), `languages` (extractor-label
  allow-list, e.g. `["python", "typescript"]`), `max_file_bytes`
  (default 2 MB). Malformed config fails the call with an actionable
  message instead of being silently ignored. `index_project` payload
  gains a `repo_config` echo key (`null` when no file). New dependency:
  `tomli>=2` on Python < 3.11 only (3.11+ uses stdlib `tomllib`).

### Added — gitignore-aware indexing
- **`index_project` now honours `.gitignore`** (root and nested files,
  `!negation` patterns included) via the `pathspec` library, layered on
  top of the existing hardcoded `DEFAULT_IGNORES` baseline. Git
  precedence semantics: the deepest `.gitignore` with an opinion wins;
  ignored directories are pruned (never descended), so re-includes
  inside an ignored directory don't apply — same limitation git
  documents. Workspaces without any `.gitignore` behave exactly as
  before. New dependency: `pathspec>=0.12`.

### Added — Hono framework support (call-style routing)
- **`find_endpoints(framework='hono')`**: scans indexed TS/JS files whose
  source mentions Hono for `app.get('/users', handler)` /
  `app.on('PURGE', '/cache', h)` / `app.route('/api', sub)` patterns.
  Each entry reports `hono_method` + `hono_path`; named handlers resolve
  to their symbol (`qualified_name`), inline arrows fall back to a
  `file:line` pseudo-qname. Opt-in only (reads files on demand, not part
  of the `framework=None` sweep).
- **Named-handler protection**: identifiers passed to registration-style
  calls (`get/post/put/delete/patch/options/all/route/use/on/once/
  subscribe/register/connect/addEventListener/addListener`) now emit
  `callback_arg` refs at extract time (inside symbol bodies → `who_calls`
  answers), and `find_dead_code(include_non_python=True)` runs a TS/JS
  module-level registration scan mirroring the Python
  `_runtime_registered_names` — the canonical Hono/Express pattern
  registers handlers at module top-level where no symbol owns the call.
  Also benefits Express-style apps and event emitters.

### Added — Spring Boot + Angular framework support
- **`find_endpoints(framework='spring')`**: surfaces `@RestController` /
  `@Controller` classes and `@GetMapping` / `@PostMapping` /
  `@PutMapping` / `@DeleteMapping` / `@PatchMapping` / `@RequestMapping` /
  `@ExceptionHandler` / `@EventListener` / `@Scheduled` methods.
- **`find_endpoints(framework='angular')`**: surfaces `@Component` /
  `@Injectable` / `@Directive` / `@Pipe` / `@NgModule` classes.
- **`find_dead_code` Spring/Angular awareness**: Spring stereotype +
  mapping annotations count as entry points (DI container invokes them).
  Angular template-bound classes (Component/Directive/Pipe) protect ALL
  their methods — HTML templates are invisible to the indexer
  (`(click)="save()"`); lifecycle hooks (`ngOnInit` & friends) are
  protected on any Angular-decorated class.

### Added — TS decorator + Java annotation extraction
- **`symbol.decorators` now populates for TS/JS/TSX and Java**, not just
  Python. TS/JS: `decorator` nodes on the declaration, on a wrapping
  `export_statement` (`@Component() export class Foo`), or as preceding
  siblings of class members (`@HostListener() onResize()`). Java:
  `annotation` / `marker_annotation` inside `modifiers`
  (`@RestController`, `@GetMapping("/x")`, dotted forms preserved).
  Foundation for Angular / Spring Boot framework detection.
- **Schema migration v8** (`ts_java_decorators_reextract`): no schema
  change; queues `needs_reextract` so existing DBs backfill decorators on
  the next `index_project` without `force=True`.

### Fixed — dual-decorator alias false positives in `find_dead_code`
- **Decorator aliases now recognized as entry points.** The plugin-framework
  pattern `agentic_tool = mcp.tool if X else _noop_decorator` hid the real
  decorator from the entry-point matcher — the stored decorator name is the
  alias, whose last segment is not in the known set. New cached per-file AST
  scan (`_entry_point_decorator_aliases`) collects assignment targets whose
  value (directly or through either branch of a conditional expression)
  resolves to an entry-point dotted name; works for assignments inside
  function bodies (`register()` pattern). Both IfExp branch names are also
  protected (`_noop_decorator` was only referenced inside the expression).
  Wire-validated: `find_dead_code` on livespec-mcp itself **22 → 0**.
- **Genuinely dead code removed** instead of suppressed: `graph.subgraph_edges`
  (orphaned by the v0.8 `get_call_graph` drop) and the watcher registry
  helpers `get_watcher` / `unregister_watcher` / `all_watchers` (orphaned by
  the v0.8 watcher-tool drops; `register_watcher` + `stop_all_watchers`
  remain — they serve `index_project(watch=True)` and atexit cleanup).

## [0.12.0] — 2026-05-29

### Added — multi-repo workspace support (require workspace on every call)
- **`workspace` is now required on every tool call.** No more
  `LIVESPEC_WORKSPACE` env var dependency or per-session state.
  Pass the absolute repo root on every invocation; the LRU cache
  (`get_state`) makes repeated calls to the same workspace cheap.
  One MCP server instance can now serve multiple repos concurrently
  by varying only the `workspace` argument — no restart required.
- **`index_project` docstring fixed** (B021). The docstring was an
  `f"""..."""` expression — Python treats it as a runtime expression,
  not `__doc__`, so MCP clients saw `None` as the tool description.
  Fixed by restoring a plain docstring and appending
  `WORKSPACE_DOCSTRING_NOTE` via `index_project.__doc__ =` after the
  function definition. Closes the "None description" report for the
  flagship tool.

### Fixed — JSDoc banner-with-text + manual-links data loss on force=True
- **`_is_separator_only` extended** to skip banner-style line comments
  with internal text wrapped in ≥2 separator chars (`// --- Token
  Management ---`, `// ============= Tool Execution Dispatcher
  =============`). Previously only pure separator lines (`// ---`)
  were dropped, so banner sections still won `docstring_lead` over
  the JSDoc immediately below. Locked in by
  `test_ts_jsdoc_skips_banner_with_internal_text`.
- **Data-loss fix on `index_project(force=True)`**: re-extraction
  cascade-deleted every `rf_symbol` row through the `symbol` FK,
  silently wiping links created by `bulk_link_rf_symbols` /
  `link_rf_symbol`. The indexer now snapshots non-annotation
  rf_symbol rows before re-extract and restores them by symbol qname
  after the new symbols are inserted. `index_project` payload gains
  `manual_links_restored`. Annotation-sourced links (`source =
  'annotation'`) intentionally NOT snapshotted — they are re-derived
  from fresh docstrings by `scan_annotations`, so preserving them
  would shadow legitimate edits to `@rf:` tags. Locked in by
  `test_manual_links_survive_force_reindex`.

### Added — JS/TS JSDoc support + agentic bulk-link + extractor-aware audit
- **JSDoc annotations now extracted on JS/TS.** `_ts_extract` reads the
  comment(s) immediately preceding a declaration (walking through wrapping
  `export` / `export default` statements) and stores the cleaned text as
  the symbol's `docstring`. Both `/** ... */` block comments and runs of
  `//` line comments are accepted, so any `@rf:RF-NNN` sitting above a
  TS/JS function/class/method now wires up automatically through the
  existing `scan_annotations` matcher — Python parity for the
  Deno/Node/React/Vue/Svelte stacks. Each comment is stripped
  individually before joining (so a `/** @rf:... */` adjacent to `//`
  line comments still has its tag at line-start where the matcher
  anchors), and pure ASCII separator lines (`// ---`, `// ===`) are
  dropped so they don't crowd out the meaningful JSDoc as
  `docstring_lead`. Locked in by `test_ts_jsdoc_docstring_populated`
  and `test_ts_jsdoc_wins_over_adjacent_separator_line_comment`.
- **`bulk_link_rf_symbols` promoted to the agentic surface.** Previously
  only registered by the `livespec-rf` plugin (which loads on DB-state
  signal), it is now part of the default tool tier so agents always
  have an escape hatch for languages or file types where the in-source
  annotation extractor can't reach (configs, SQL, YAML, languages
  without docstring extraction yet). Plugin no longer re-registers it.
- **`audit_coverage` distinguishes extractor gaps from real orphans.**
  New `modules_unsupported_language` bucket lists files whose language
  has no annotation extractor today (everything outside Python / JS /
  TS / TSX). They are removed from `modules_truly_orphan` so the
  actionable list is no longer drowned by false positives — the gap is
  in the extractor, not the project.

### Added — v0.12 P1 RAG layer wired end-to-end
- **`search` MCP tool** (new, default surface). Hybrid retrieval over
  AST-aware chunked symbols + RFs. FTS5 lane always live; vector lane
  fuses via Reciprocal Rank Fusion (k=60) when `[embeddings]` extra is
  installed and chunks are embedded. Reverses the v0.8 drop: this
  iteration the tool is wired to a real chunk pipeline and locked in
  by 9 tests, not the orphan stub from v0.7.
- **`embed_chunks` MCP tool** (new). Populates `chunk_vec_code` /
  `chunk_vec_text` vec0 tables for any chunks missing embeddings.
  No-ops cleanly when extras aren't installed (returns `mcp_error`
  with install hint).
- **`index_project` payload** gains `{chunks, embeddings}` fields and
  a new `embed=False` flag. Rebuilds chunks idempotently after the
  symbol/edge pass; skipped when no files changed and a chunk set
  already exists. With `embed=True`, also runs `embed_pending` so
  vector lane activates without a separate call.
- **9 tests** locking the contract: 6 default (chunk population, FTS
  keyword hit, scope filter, error shape, no-vec without embed,
  rebuild skip on no-change) + 3 `@pytest.mark.embeddings` (vec0
  populated, hybrid query lights up `lanes.vector`, `embed_chunks`
  idempotent). Suite total **243 default + 3 embeddings = 246**.
- **`.gitignore`** hardened for personal + ML artefacts: `.claude/`
  whole, model weight extensions (`.onnx|safetensors|gguf|bin|pt`),
  numpy dumps, fastembed/HF cache dirs, debug dumps, editor/OS files.

No schema migration (`chunk` + `chunk_fts` + `embedded_at` already
existed). No new dependencies (`fastembed` + `sqlite-vec` remain
opt-in via `pip install -e ".[embeddings]"`).

## [0.11.0] — 2026-05-01

The "TS framework readiness" release. Closes session-05 bugs #18-#20
(Deno Fresh / TS over-reporting) plus the last big bucket of Django
runtime-registration false-positives. Every win lands behind the same
default surface — no new tools, no breaking changes.

**Wire-validation against `SpeedRunners-landing` (217 files / 2532 symbols / 16567 edges, Deno Fresh + TS + TSX):**

| Tool | v0.10 | v0.11 | Delta |
|---|---:|---:|---:|
| `find_dead_code` (default) | 974 | **0** | −100% |
| `find_dead_code` (`include_non_python=True`) | 974 | **118** | −88% |
| `find_endpoints(framework="fresh")` | 0 (n/a) | **340** | new tool branch |
| `top_symbols` from `_fresh/` or `dist/` | 18/20 | **0/20** | clean |

The default-mode 974 → 0 reflects the combined effect of P0 (bundler dirs filtered), P1 (islands/routes recognised as entry points) and P2 (JSX edges connect islands to their renderers). The non-Python opt-in still drops 88% (974 → 118) because the bundler filter alone removes most of the noise even when entry-point heuristics are bypassed by `include_non_python=True`.

### Added — v0.11 P0 bundler/build output dir filter
- New module-level helper `_is_bundler_output_path(path)` recognises
  generated artefact dirs (`_fresh/`, `dist/`, `build/`, `.next/`,
  `out/`, `node_modules/`, `.svelte-kit/`, `target/`, `__pycache__/`,
  `.turbo/`, `.vite/`, `.cache/`, `.parcel-cache/`) plus minified
  artefacts (`*.min.js`, `*.min.mjs`, `*.min.css`, `*.bundle.js`).
- Applied in `find_dead_code` (skips bundler-generated symbols from
  the dead-code report) and `compute_project_overview` (filters
  `top_symbols` so generated noise no longer dominates project
  overview). Closes bug #18 surfaced by session 05 (Deno Fresh / TS).
- Tests: `tests/test_bundler_filter.py` covers the helper plus
  end-to-end behaviour for `find_dead_code` and `get_project_overview`.

### Added — v0.11 P1 TS framework entry-point detection
- New helpers `_ts_framework_entry_point_kind(path)` and
  `_is_ts_framework_entry_point(meta)` detect TS framework
  filesystem-routing files: Fresh `islands/`, Next.js `pages/` (pages
  router) and `app/{page,layout,loading,...}.tsx` (app router), SvelteKit
  `routes/+{page,layout,server,error}.*`, and Remix `app/routes/`.
- `find_dead_code`: symbols in those files are skipped from the dead-code
  report (guarded by `include_infrastructure=False` default). Closes
  bug #19 surfaced by session 05 (Deno Fresh / TS over-reporting).
- `find_endpoints`: extended `framework` literal to accept `"nextjs"`,
  `"fresh"`, `"sveltekit"`, `"remix"`. These frameworks are surfaced
  via a path-based scan (no decorators needed), returning symbols with a
  `ts_framework` field (`"fresh"`, `"nextjs_pages"`, `"nextjs_app"`,
  `"sveltekit"`, `"remix"`).
- Tests: `tests/test_ts_framework_entry_points.py` — 24 unit tests on
  path-matching helpers + 8 MCP integration tests (find_dead_code
  suppression + find_endpoints surfacing). 32 new tests total.

### Added — v0.11 P2 JSX element refs as call-graph edges
- `_ts_collect_calls` in `domain/extractors.py` now walks
  `jsx_opening_element` and `jsx_self_closing_element` nodes inside TSX
  function/component bodies and emits an `ExtractedRef` (kind `"jsx"`) for
  each component-typed JSX usage. Uppercase identifiers (`<Counter />`) and
  member-expression leftmost segments (`<Form.Field />` → `Form`) become
  ref targets; lowercase HTML elements (`<div>`, `<span>`) are skipped.
- The resolver's existing `_resolve_refs` path handles JSX refs identically
  to call refs — no schema change required.
- `find_dead_code` no longer over-reports React/Preact components that are
  only used as JSX elements (edge exists → not flagged as dead). Closes
  bug #20 surfaced by session 05 (Deno Fresh / TSX).
- Tests: `tests/test_tsx_jsx_refs.py` — 10 cases covering extractor-level
  ref emission (self-closing, paired, member-expression, HTML skip,
  multiple components) and integration-level call-graph edges + dead-code
  integration win.

### Added — v0.11 P3 runtime-registration name protection
- New `_runtime_registered_names(file_path_abs)` helper walks ALL function/
  method/class bodies for method calls whose attribute name is in a
  conservative set of registration verbs: `register`, `register_lookup`,
  `register_function`, `register_view`, `register_filter`, `register_tag`,
  `register_serializer`, `register_admin`, `connect`, `add_handler`,
  `subscribe`, `add_middleware`, `add_listener`, `on`, `use`.  Collects
  positional `Name` args and keyword `Name` values; ignores string args and
  lambdas to keep false-skip risk minimal.
- Wired into `find_dead_code`'s per-file loop alongside
  `_module_level_referenced_names` and `_publicly_exported_names`. Closes
  the last major bucket of Django false-positives from runtime registrations
  like `Field.register_lookup(MyLookup)` in `AppConfig.ready()`,
  `pre_save.connect(my_handler)` at module level, and
  `app.add_middleware(MyMiddleware)` in setup functions.
- Tests: `tests/test_runtime_registration.py` (13 cases: helper unit tests
  for all patterns + negative cases for non-registration verbs and string
  args + end-to-end `find_dead_code` integration tests).

## [0.10.0] — 2026-05-01

The "library codebase" release. v0.9 dropped Django `find_dead_code`
824 → 514 (−38%). v0.10 drops it further to **348** (−32% additional,
**−58% cumulative from v0.8**). Plus the language-coverage closeout:
session 05 against a Deno Fresh app validates the agentic flow on
TypeScript / TSX / JS, locking 5 profiles into the tier signal.

| Tool on Django (40K symbols) | v0.8 | v0.9 | v0.10 | Cumulative |
|---|---:|---:|---:|---:|
| `find_dead_code` count | 824 | 514 | **348** | **−58%** |
| `find_dead_code` classes | 293 | 251 | 164 | −44% |
| `find_dead_code` methods | 81 | 74 | 24 | −70% |
| `find_dead_code` functions | 450 | 189 | 160 | −64% |

### Added — v0.10 P1 publicly-exported names protect from dead-code
- New `_publicly_exported_names(file_path_abs)` walks each .py file's
  top-level for two patterns and adds them to `find_dead_code`'s
  `global_module_refs`:
  - **`from .impl import Foo, Bar as Baz`** in any module — the
    imported names (and their aliases) are recorded. Critical for
    library `__init__.py` re-exports: `django/contrib/auth/__init__.py`
    re-exporting `authenticate`, `Argon2PasswordHasher`, etc.
  - **`__all__ = ['Foo', 'Bar']`** module-level list/tuple — each
    string's trailing identifier is recorded.
  - `import x.y as z` recognized: bound name (or head segment for
    bare `import x.y`) recorded.
- Closes the largest remaining false-positive bucket on Django
  (~166 of the v0.9 514 candidates).

### Added — v0.10 P0 README lift
- v0.9 Django wins lifted above-the-fold to a four-row pull-out
  table (`find_dead_code`, `find_endpoints(django)`, `quick_orient`
  p95, partial reindex).
- New "30-second tour" section under the headline shows the agentic
  flow as runnable code with realistic JSON output sourced from
  Django session 04 logs.
- `docs/AGENT_QUICKSTART.md` now linked as a callout — existed
  since v0.8 P4 but was never surfaced.
- Plugin auto-detect framing tightened: "fresh repos get a 16-tool
  surface, RF-active repos get 27, with no config".

### Added — v0.10 P2 language coverage closeout (session 05)
- Battle-test session 05 against `SpeedRunners-landing` (Deno Fresh
  app, 217 files / 2532 symbols / 16,525 edges across TypeScript +
  TSX + JS). Validates the agentic flow on the most common non-Python
  stack. **5/5 profiles now covered**: exploration (the workflow runner), refactor
  (livespec-mcp), RF flow (demo-app), Django bugfix
  (Django), TS feature (SpeedRunners-landing).
- Confirmed working clean on TypeScript: `find_symbol`,
  `quick_orient`, `who_calls(max_depth=2)` (paginated to 10 of 27),
  `get_symbol_source`, `analyze_impact(summary_only=True)`,
  `audit_coverage(summary_only=True)` on a 0-RF TS repo.
- Three new TS-specific bugs surfaced (#18-#20):
  - **#18** `get_project_overview.top_symbols` polluted by bundler
    output (`_fresh/`, `dist/`, etc.) — top 18 of 20 symbols on a
    Fresh app live in minified bundles.
  - **#19** `find_dead_code` over-reports on Fresh apps (974
    candidates: 630 in `_fresh/`, 222 in `islands/` referenced via
    JSX from `routes/*.tsx`).
  - **#20** JSX element references not captured as call-graph
    edges. The TSX extractor would need to walk `JSXElement` nodes
    and emit refs.

### Tooling
- Default surface: **16 tools** (unchanged from v0.9). Plugin tier:
  14. Total max active: 30.
- Tests: 175 → **179** (+4 from `tests/test_exports_protect.py`).
- Schema: v7 (no migration in v0.10).

### Deferred to v0.11+
- Bug #18 — bundler-output dir filter on `top_symbols` and
  `find_dead_code` (`_fresh/`, `dist/`, `build/`, `.next/`, `out/`).
  Trivial fix, queue for next cycle.
- Bug #19 — TS framework entry-point detection (Fresh `islands/`,
  Next.js `pages/` + `app/`, SvelteKit `routes/`). Mirrors v0.9 P5
  Django CBV detection for the JS frameworks.
- Bug #20 — JSX element refs as edges in the TSX extractor.
- Out-of-tree runtime registration (Django `Field.register_lookup()`
  runtime calls). The remaining 348 Django candidates are largely
  this pattern.
- Closure-capture detection in non-Python languages.
- Optional LLM-assisted RF refinement on
  `propose_requirements_from_codebase`.

---

## [0.9.0] — 2026-05-01

The "Django readiness" release. Drives the v0.8 P2 battle-test bugs
(#12-#16) to closure end-to-end. The primary signal: same Django
codebase, same queries, dramatically cleaner answers.

| Tool | v0.8 | v0.9 | Delta |
|---|---:|---:|---:|
| `find_dead_code` count | 824 | 514 | −38% noise |
| `find_dead_code` functions | 450 | 189 | −58% |
| `find_endpoints(django)` | 20 | 162 | +8× |

### Removed (breaking) — v0.9 P6
- **`get_index_status` tool**. Honors the v0.8 P3.2 deprecation
  contract. Read the `project://index/status` resource for the
  same payload.

### Added — v0.9 P0 perf
- **Targeted `_resolve_refs` walk** on partial reindex. Closes the
  v0.7 deferred item. When a re-index changes only a subset of
  files (no `force`, no deletions, prior index run exists), the
  resolver walks only refs whose src is in a changed file OR whose
  `target_name` matches a name re-inserted in a changed file. Refs
  from unchanged files to unchanged files keep their existing
  edges (INSERT OR IGNORE on the same `(src, dst)` is a no-op).
  Measured on `requests`: partial reindex 25.3ms → 12.3ms (−51%).
  On Django the relative win is larger (refs scale superlinearly
  with symbols).

### Added — v0.9 P2 pagination on traversals
- **`who_calls`, `who_does_this_call`, `analyze_impact`** now accept
  the v0.7 B3 pagination contract — `limit` (default 200), `cursor`,
  `summary_only`. Closes session-04 bugs #12 and #13. At
  `max_depth=2` on `BaseBackend.authenticate` the unpaginated
  response was 102 KB (400 callers / 71 files); `analyze_impact`
  at `max_depth=3` was 332 KB (664 callers + 848 calls_into).

### Added — v0.9 P3 weight filter on traversals
- **`who_calls` / `who_does_this_call` / `quick_orient` /
  `analyze_impact`** default to `min_weight=0.6`, dropping the
  resolver fan-out edges (weight 0.5 — short-name candidates the
  static analyzer couldn't disambiguate). Closes session-04 bugs
  #14 and #17. Pass `min_weight=0.0` to recover the legacy
  unfiltered cone. The internal correctness tools (`find_dead_code`,
  `audit_coverage`) continue to count every edge so an ambiguous
  caller still proves the symbol is reachable.

### Added — v0.9 P4 Django dead-code accuracy (#16)
- **Skip non-Python files in `find_dead_code` by default**. The
  module-level reference scanner is Python-only — JS/Go/Java
  callsites are invisible to it. Vendored xregexp.js helpers
  (~70 of them) used to be over-reported on Django. New
  `include_non_python=True` opt-in restores the legacy behavior.
- **Recognize string-based dotted-path references** in the
  module-level scanner. Django settings register implementations
  as strings: `INSTALLED_APPS = ['app.apps.AdminConfig']`,
  `MIDDLEWARE`, `PASSWORD_HASHERS`, `default_app_config`.
  `_collect_module_refs` now adds the trailing identifier of any
  validated dotted-path string constant to the refs set.
- **Recognize Django framework inner-class hooks**:
  `class Meta:` / `class Migration:` inner classes are read
  reflectively by Django's metaclasses. Guarded by parent-segment
  PascalCase check so a stray module-level `class Meta:` is still
  flagged dead.

### Added — v0.9 P5 Django CBV detection in `find_endpoints` (#15)
- **`find_endpoints(framework='django')`** now scans class
  signatures for inheritance from Django's class-based view bases
  (View, TemplateView, ListView, DetailView, FormView, CreateView,
  UpdateView, DeleteView, RedirectView, archive views), auth
  mixins (LoginRequiredMixin, PermissionRequiredMixin,
  UserPassesTestMixin, AccessMixin), auth views (LoginView,
  LogoutView, PasswordResetView family), MiddlewareMixin,
  AutocompleteJsonView, and DRF-adjacent (APIView, ViewSet
  family). Matched classes ship a `django_cbv_base` field naming
  the responsible parent. Endpoints from both passes (decorator +
  CBV) are merged on `qualified_name` and sorted by
  `(file_path, start_line)` for stable cursor pagination.

### Tooling
- Default surface: 17 → **16 tools** after dropping
  `get_index_status`. Plugin tier unchanged (11 RF + 3 docs).
  Total max active: **30**.
- Tests: 157 → **175** (+18 net: +4 targeted resolver, +6
  traversal pagination, +4 weight filter, +4 dead-code Django,
  +4 CBV detection; −4 deprecation tests deleted with the tool).
- Schema: v7 (no migration in v0.9).

### Deferred to v0.10+
- Out-of-tree runtime registration detection (Django
  `PASSWORD_HASHERS` + `DATABASES` backend dotted-paths,
  `Field.register_lookup()` runtime calls). The remaining 514
  Django dead-code candidates are largely this pattern.
- Closure-capture detection in non-Python languages (TS arrow
  callbacks, Rust closures). Still open from v0.8.
- Optional LLM-assisted RF refinement on
  `propose_requirements_from_codebase`. Still open from v0.7.
- Session 05 (TS/JS feature flow) for language coverage closeout.

---

## [0.8.0] — 2026-05-01

The "curation" release. v0.7 piled on tools (39 + 4 deprecated aliases);
v0.8 cuts the surface to **17 default tools** plus two auto-loading
plugins (RF mutation = 11 tools, doc management = 3 tools). The
curation is data-driven: 3 sessions of real-agent battle-test logged
40 calls across 3 codebases (the workflow runner, livespec-mcp, demo-app)
and 24 of 39 tools never got called. The drops follow the data, not
the prior intuition. Stakeholder posture stays locked in: RF
traceability is the differentiator (RF agentic tools stay tier-1),
agent UX is the product (4 quick-win composites added before the
battle-test).

### Removed (breaking) — tier-4 drops (v0.8 P3.3)
- **8 tools dropped** based on zero or near-zero agent calls in
  3 sessions across 3 profiles:
  - `list_files` — Grep/ripgrep host with path glob covers it
  - `start_watcher`, `stop_watcher`, `watcher_status` — race-condition
    trap for editing agents; re-run `index_project` on demand
  - `rebuild_chunks` — auto-runs inside `index_project`
  - `get_call_graph` — `who_calls` + `who_does_this_call` cover both
    cones with cleaner output
  - `get_symbol_info` — `quick_orient` (composite) +
    `get_symbol_source` (body) cover both modes
  - `search` — FTS5 lane logged 0 agent calls; `find_symbol` +
    `quick_orient` are the canonical lookup path
- **Deprecated v0.6 RF tool aliases** are gone (P3a):
  - `link_requirement_to_code`     → use `link_rf_symbol`
  - `link_requirements`            → use `link_rf_dependency`
  - `unlink_requirements`          → use `unlink_rf_dependency`
  - `get_requirement_dependencies` → use `get_rf_dependency_graph`

### Changed (breaking) — plugin auto-detect (v0.8 P3.1, P3.4, P3.5)
- New `tools/plugins/` framework: at server startup the active
  workspace's DB is probed; plugins auto-load based on table state.
  `LIVESPEC_PLUGINS=none|all|rf,docs` env var overrides the soft
  default.
- **`livespec-rf` plugin** (auto-on when the `rf` table has rows for
  the active project, or when `LIVESPEC_PLUGINS` includes `rf`):
  registers the 11 RF mutation/linking tools — `create_requirement`,
  `update_requirement`, `delete_requirement`, `link_rf_symbol`,
  `bulk_link_rf_symbols`, `link_rf_dependency`, `unlink_rf_dependency`,
  `get_rf_dependency_graph`, `scan_rf_annotations`,
  `scan_docstrings_for_rf_hints`, `import_requirements_from_markdown`.
- **`livespec-docs` plugin** (auto-on when the `doc` table has rows,
  or when `LIVESPEC_PLUGINS` includes `docs`): registers the 3 doc-
  management tools — `generate_docs`, `list_docs`, `export_documentation`.
- The agentic-read RF tools (`list_requirements`,
  `get_requirement_implementation`, `propose_requirements_from_codebase`,
  `audit_coverage`) stay in the default surface — they answer questions
  an agent ASKS during work.

### Deprecated (non-breaking, drops in v0.9) — v0.8 P3.2
- **`get_index_status` tool**. Use the `project://index/status`
  resource (parity since P3b prep). The tool now ships
  `deprecated`/`replacement`/`removal` keys in its payload and emits
  a one-time stderr warning per process.

### Added — v0.8 P0 quick wins
- **`get_symbol_source(qname)`** — body slice extraction. Lighter than
  `get_symbol_info(detail='full')` when only the source text is needed.
  Returns `{qualified_name, file_path, start_line, end_line, source,
  body_hash}`.
- **`who_calls(qname, max_depth=1)`** — agentic alias for the backward
  cone of `analyze_impact`. Returns only the caller list, no forward
  cone, no RF rollup. Use when the agent's question is "what would
  break if I touched this?".
- **`who_does_this_call(qname, max_depth=1)`** — forward-direction
  counterpart of `who_calls`.
- **`quick_orient(qname)`** — composite first-contact snapshot.
  Combines symbol metadata, the first non-empty docstring line, the
  top-5 direct callers and top-5 direct callees ranked by PageRank, and
  any linked RFs. Replaces a typical `find_symbol` → `get_symbol_info`
  → `analyze_impact` → `get_requirement_implementation` chain with a
  single call.

### Added — v0.8 P2 prep (battle-test harness)
- **`bench/agent_log_analyze.py`** — aggregator over one or more
  `agent_log.jsonl` streams. Per-tool call count, errors, latency
  p50/p95, result_chars p50/max; top follow-up pairs (`A → B` within
  a session — surfaces 3-tool chains that a composite tool could
  collapse); silent-tool list (registered but never called — drop
  candidates). Markdown by default, `--json` for diffing across runs.
  Pre-fills the input feed for the v0.8 P3 curation pass.
- **`docs/AGENT_USAGE_DATA.md`** — skeleton for the field log. Lists
  target codebases, methodology notes, and the Findings template
  to fill once P2 sessions complete.

### Added — v0.8 P1 instrumentation
- **Agent dispatch logging middleware**
  (`src/livespec_mcp/instrumentation.py`). Writes one JSONL line per
  `tools/call` to `<workspace>/.mcp-docs/agent_log.jsonl` with
  `{ts, tool_name, args_redacted, latency_ms, result_chars, error,
  session_id, workspace}`. Args are redacted: any string containing
  the absolute workspace path is rewritten to `<workspace>/...` so
  logs are shareable. `LIVESPEC_AGENT_LOG=0` disables. Failures
  writing the log are swallowed — instrumentation never breaks
  dispatch. Sets up the v0.8 P2 battle-test (5 codebases × 3-5
  sessions) and feeds the v0.8 P3 data-driven curation pass.

### Added — v0.8 P2 battle-test sessions
- **3 sessions logged** across 3 codebases (the workflow runner 1173 syms, livespec-mcp
  itself 495 syms, demo-app 23 syms / 6 RFs), 40 calls total.
  Surfaces 11 bugs (#1-11), all fixed in this release.

### Fixed — v0.8 P2 bug batch (#1-11)
- **#1 Edge resolver same-name fan-out** (`_resolve_refs`). Multiple
  symbols sharing a short name (`list_tools` x3, `_cosine` x2)
  matched against a single call site, polluting `who_calls` and
  `quick_orient.top_callees`. Same-file fallback weight 0.7 when scope
  doesn't disambiguate. livespec-mcp edge count 969 → 752 (−227,
  ~22% reduction in false positives).
- **#2 Entry-point flag** in `quick_orient`. `@mcp.tool` / `@app.route`
  / etc. with 0 callers no longer reads as "dead". Output now ships
  `is_entry_point: bool` + `framework_decorators: [...]`.
- **#3 Structural-pattern noise** in `get_project_overview`. Top
  symbols dominated by `.get` x4 modules, `add_parser` x6 CLI
  subcommands, `run` x5 etc. — high PageRank but zero "what is this
  codebase about" signal. New filter excludes names that appear in
  ≥3 distinct files; opt-out via `include_structural_patterns=True`.
- **#4 `__main__` guards** as entry points. `bench.run.main`,
  `server.main` etc. flagged dead despite being called from
  `if __name__ == "__main__":` blocks. Module-level AST walk now
  collects refs from those guards.
- **#5 List/tuple-stored function refs**. `_m001_drop_dead_tables`
  through `_m007_visibility` flagged dead despite being referenced
  in the `MIGRATIONS = [(version, name, fn), ...]` list literal.
  Module-level walk now picks up bare-name refs in collection
  literals.
- **#6 Cross-file middleware lifecycle hooks**.
  `AgentLogMiddleware.on_call_tool` flagged dead despite being
  registered cross-file via `mcp.add_middleware(AgentLogMiddleware())`.
  Detection extended to recognize classes passed as arguments to
  `add_middleware` / similar registration calls.
- **#7 Test-fixture leakage** in `git_diff_impact.suggested_tests`.
  Files under `tests/fixtures/`, `tests/data/`, `__fixtures__/` now
  excluded from suggestions (they are not tests, they are inputs).
- **#8 `__init__.py` orphan flag** in `audit_coverage`. Package-marker
  files (`__init__.py`, `mod.rs`, `package-info.java`, `lib.rs`,
  `index.{ts,js}`) excluded from `modules_truly_orphan`.
- **#9 RF test-coverage signal** in `audit_coverage`. New
  `rf_test_coverage` field + `rfs_with_test_coverage` count surfaces
  test edges (`relation='tests'`) as a positive signal distinct from
  `relation='implements'`.
- **#10 Test-file proposals** from `propose_requirements_from_codebase`.
  No more "RF-009 Test Shortener" groupings: paths under `tests/`,
  `test/`, `__tests__/`, `fixtures/` skipped.
- **#11 Closure-callback nested fns** in `find_dead_code`.
  `start_watcher._do_reindex` flagged dead despite being passed as
  a callback (`Watcher(on_reindex=_do_reindex)`). Per-file
  `_used_nested_def_names` walk recognizes nested-def references in
  the parent scope's body.

After all 11 fixes wire-validated against livespec-mcp itself,
`find_dead_code` reports 0 (vs 18 pre-fix) — 100% noise reduction on
the dogfood repo.

### Added — v0.8 P4 pitch alignment
- `README.md` rewrite: new headline framing RF traceability as the
  defensible differentiator (not "(optional)"), tool surface restructured
  by tier (default / livespec-rf plugin / livespec-docs plugin),
  Performance section with battle-test numbers, "Agent vs human user"
  section explaining the surface split.
- `docs/AGENT_QUICKSTART.md` documents the canonical brownfield flow.
- `docs/AGENT_USAGE_DATA.md` captures the field log behind the
  curation decisions (40 calls / 3 sessions / 3 profiles).

### Tooling
- Default surface: **17 tools** (down from 39 in v0.7). Plugins add
  11 (rf) + 3 (docs) = **31 max active** when both plugins are loaded.
  Removed 4 deprecated v0.6 aliases for a true wire-count of 31 with
  no deprecated surface.
- Tests: 118 → **157**. Net +39 (+10 quick wins, +5 instrumentation,
  +8 analyzer, +12 plugin autoload, +4 deprecation, +others;
  −9 search/watcher/embeddings tests, −1 alias-compat).
- Schema: v7 (no migration in v0.8).

### Deferred to v0.9
- Drop the deprecated `get_index_status` tool (resource has been
  parity-equivalent since v0.8 P3b prep).
- Closure-capture detection in non-Python languages (TS arrow
  callbacks, Rust closures).
- `_resolve_refs` targeted re-walk (Django partial 7s → 1s) — still
  open from v0.7.
- Optional LLM-assisted RF refinement on `propose_requirements_from_codebase`.

---

## [0.7.0] — 2026-05-01

The "brownfield" release. Closes the friction gap between "fresh project
with livespec from day 1" and "existing 50K-symbol Rust monorepo,
adopting livespec on Tuesday afternoon". Three new agent-facing tools
(bulk_link_rf_symbols, scan_docstrings_for_rf_hints,
propose_requirements_from_codebase) plus correctness fixes that the
a large Rust monorepo stress test surfaced.

### Added — brownfield onboarding flow
- **`propose_requirements_from_codebase()`** (B2) — the headline feature.
  Heuristic RF discovery: groups symbols by qname prefix at
  `module_depth`, ranks each group by PageRank-weighted score, proposes
  one RF candidate per actionable group with humanized title +
  description from the top symbol's docstring + suggested_symbols list.
  Pair with create_requirement + bulk_link_rf_symbols to convert from
  "no RFs" to "fully traced" in N rounds instead of N×M.
- **`bulk_link_rf_symbols(mappings)`** (B1) — batch-link N RF↔symbol
  pairs in one transaction. Returns per-entry result so failures don't
  abort the batch. Idempotent (re-link returns ok=True linked=False).
- **`scan_docstrings_for_rf_hints()`** (B6) — surfaces RF candidates
  from existing docstrings that aren't yet linked. First sentence +
  leading verb extraction; verb_histogram_top output gives the agent
  the input signal for B2.

### Added — tool quality
- **Pagination on aggregator tools** (B3) — `find_dead_code`,
  `audit_coverage`, `find_orphan_tests`, `find_endpoints`,
  `git_diff_impact` now accept `limit` (default 200) + `cursor` +
  `summary_only`. Triggered by the a large Rust monorepo stress test where
  `audit_coverage` produced 286K chars, `find_dead_code` 4.4M chars,
  `git_diff_impact` 7.3M chars — all over the MCP 25K-token budget.
- **`find_dead_code` skips Rust `pub` items** (B4) — symbols whose
  visibility is `pub` / `exported` / `public` are excluded by default
  (they have invisible callers from outside the indexed crate).
  `pub(crate)` and `pub(super)` are NOT skipped (scope-bounded).
  Override with `include_public=True`. The 23K dead-flagged symbols on
  a large Rust monorepo dropped to a manageable list.
- **Schema migration v7**: `symbol.visibility` column populated by the
  extractor for Rust (`pub`/`pub(crate)`/`pub(super)`/`private`),
  TS/JS (`exported`), Java/PHP (`public`/`private`/`protected`).
- **`find_symbol` is separator-agnostic** (B5) — query
  `SyncQueue::push` matches Rust qnames stored as
  `app.src.server.sync_queue.SyncQueue::push`. Works in both
  directions (`Type.method` query also reaches `Type::method` qnames)
  and accepts `/` as a separator (path-style searches).

### Tooling
- Tools: 32 → 35 (+ 4 deprecated v0.6 aliases still present through
  v0.7 → wire count 39).
- Tests: 97 → 118 (+3 find_symbol normalization, +6 pagination,
  +2 visibility, +3 bulk_link, +3 rf_hints, +4 propose_requirements).

### Deferred to v0.8
- Drop the v0.6 deprecated aliases (`link_requirement_to_code`,
  `link_requirements`, `unlink_requirements`,
  `get_requirement_dependencies`) — they were promised through v0.7.
- `_resolve_refs` targeted re-walk (partial reindex on Django: 7s → ~1s).
- LLM-assisted RF refinement: optional sampling layer on top of B2's
  heuristic to refine titles + descriptions with the agent's reasoning.

---

## [0.6.0] — 2026-05-01

The "hardening" release. Stops the feature treadmill to pay down debt:
explicit migration framework, unified error shape, performance baseline on
a 40K-symbol repo with the obvious hotspot patched, deprecated tools
removed, ambiguous tool names disambiguated. Pitch reframed honestly —
"living traceability + on-demand docs" instead of overclaiming on the docs
side.

### Removed (breaking)
- **`use_workspace` MCP tool** (deprecated since v0.2). Pass
  `workspace=<path>` to every tool, or set `LIVESPEC_WORKSPACE` in the env.

### Renamed (deprecated aliases retained through v0.7)
- `link_requirement_to_code`     → `link_rf_symbol`
- `link_requirements`            → `link_rf_dependency`
- `unlink_requirements`          → `unlink_rf_dependency`
- `get_requirement_dependencies` → `get_rf_dependency_graph`

The old names still work — they delegate to the new implementations and
will be removed in v0.7. Naming disambiguates the two link concepts:
`link_rf_symbol` (RF → code) vs `link_rf_dependency` (RF → RF).

### Added
- **Explicit migration framework** (P2) — replaces ad-hoc
  `_migrate_v1_to_v2` with `schema_migrations(version, name, applied_at)`
  table backing an ordered, append-only migration list. Each migration
  is a small idempotent function; once applied, the version is recorded
  so subsequent connects skip already-applied work. Six migrations
  registered, retroactively covering every v0.1→v0.5 schema change.
- **Unified error payload helper** (P4) — `tools/_errors.py:mcp_error()`
  enforces a single shape across every tool error site:
  `{error, isError, did_you_mean?, hint?}`. Refactored ~15 sites in
  analysis, requirements, docs, and search tools. Removed the legacy
  `warning` field on `analyze_impact`.
- **Hints on actionable errors** — RF-not-found, symbol-not-found,
  file-not-indexed, cycle-detected, embeddings-missing, git-not-on-PATH,
  git-timeout. Each one now ships with a one-line `hint` field telling
  the agent what to run next.
- **Graph cache** (P3) — `domain/graph.py` now caches the loaded
  `GraphView` keyed by `(db_path, project_id, last_index_run_id)`.
  Building the NetworkX object from SQL costs ~4s on a 40K-symbol repo
  and was repeated on every analysis call; cache hits drop to µs and
  invalidate automatically when a new index run lands.
- **Django stress test** (P3) — `bench/run.py --large` runs against
  Django 5.1.4 (~40K symbols, 1M edges). Numbers documented in
  `bench/README.md`.

### Fixed
- **Duplicate (qname, start_line) crash** — Django's compatibility shims
  (`def cached_property(...)` defined twice under a Python-version `if`)
  produced symbols that tripped the v0.6 schema's UNIQUE constraint.
  `_replace_symbols` now deduplicates by `(qname, start_line)` before
  insert, keeping the first occurrence (source order).

### Changed
- **README pitch** — was "living documentation"; now "living
  traceability + on-demand docs" with an explicit table calling out
  what is/isn't auto-maintained. Drift is detected, not fixed —
  auto-doc-on-drift is a deferred v0.7+ candidate.

### Deferred to v0.7
- **`_resolve_refs` targeted re-walk** — partial reindex on Django
  takes 7s because the resolver re-walks all 1M `symbol_ref` rows. Filter
  to refs whose `target_name` matches a name in the changed file.
- **Auto-doc-on-drift watcher mode** — optional, opt-in, with a clear
  cost UX (LLM calls implicit).
- **Multi-tenant memory pressure handling** — current LRU=8 doesn't
  consider per-workspace RSS; a Django-scale cache could hit ~5GB worst
  case across 8 workspaces.
- **Drop deprecated v0.6 aliases** (`link_requirement_to_code`,
  `link_requirements`, `unlink_requirements`,
  `get_requirement_dependencies`).

### Tooling
- Tests: 83 → 97 (+4 migrations, +6 error shape, +3 graph cache, +1
  alias-still-works).
- Tool count: 33 → 32 (use_workspace removed) plus 4 deprecated aliases
  through v0.7. Wire count during the deprecation window: 36.

---

## [0.5.0] — 2026-05-01

The "self-improvement from real-world usage" release. Bug fixes from a
demo-project run, two new agent-modeling features (decorators + RF
dependency graph), and a hardened matcher with a regression-locked golden
dataset. Closes the last multi-language scoped-resolution gap (Rust).

### Added
- **`find_endpoints(framework=None)`** — list symbols decorated with
  framework entry-point markers (route, command, fixture, tool, task, etc).
  Per-framework presets: flask, fastapi, click, pytest, fastmcp, celery,
  django.
- **RF dependency graph** (P2):
  - `link_requirements(parent_rf_id, child_rf_id, kind)` with cycle
    detection on insert. `kind` ∈ {requires, extends, conflicts}.
  - `unlink_requirements(parent, child, kind=None)` — drops one specific
    edge or every edge between the pair.
  - `get_requirement_dependencies(rf_id, direction='both', max_depth=5)` —
    walk the RF graph forward / backward / both.
  - `analyze_impact(target_type='requirement')` now cascades through
    dependents — changing RF-001 surfaces every RF that transitively
    depends on it as `dependent_requirements`.
- **Multi-RF, confidence override, and explicit negation in the matcher**:
  - `@rf:RF-001, RF-002` — multi
  - `@rf:RF-001:0.85` — per-line confidence override (range [0.0, 1.0])
  - `@not_rf:RF-001` / `@!rf:RF-001` — cancel any L1+L2 hit on the listed
    RF in this docstring (overrides verb-anchored false positives that
    the negation-window heuristic missed).
- **Golden-dataset regression test** (`tests/data/matcher_golden.jsonl`,
  35 cases) — locks every supported annotation form against silent
  regression.
- **Rust scoped resolution** via `use` declarations (P4.A3) — closes the
  last common-language gap from P0.4. `use crate::module::Item`,
  `Item as alias`, brace groups, and recursive paths all populate the
  imports map. Cross-module Rust calls now resolve to weight=1.0 edges.
- **`audit_coverage`: `modules_implicitly_covered` + `modules_truly_orphan`**
  (P0.A1) — splits `modules_without_rf` into "reached transitively by
  rf-linked symbols" vs "actually orphan". The truly_orphan list is the
  actionable subset. Real bug surfaced on the demo-app run.
- **`symbol.decorators` (JSON)** — schema migration v3 adds the column
  and queues a forced re-extract via `_migration_state.needs_reextract`.
  Python `_py_extract` populates from `decorator_list`. Tree-sitter langs
  ship with `[]` until per-language extractors land.

### Changed
- **`find_dead_code` skips framework-decorated symbols by default**
  (P1.B1). A `@app.route` handler, `@click.command`, `@pytest.fixture`,
  `@mcp.tool`, etc. is no longer flagged as dead even with zero
  in-project callers — they have hidden callers (HTTP routers, CLI
  dispatchers, pytest collection, MCP). Pass `include_infrastructure=True`
  to bypass.
- **`git_diff_impact` clean error messages** (P0.A2) — previously dumped
  the full `git diff --help` output (~80 lines) into the error field
  when the workspace wasn't a git repo or the ref was unknown. Now
  classifies common stderr signatures and returns a single line.
- **body_hash invariant under reformat** (P0.D2) — Python is unchanged
  (already stable through ast.dump). Tree-sitter languages now seed the
  body hash from a leaf-token walk that ignores whitespace, blank lines,
  and comment nodes. Reformat (autoformat run, indent change, blank-line
  shuffle, comment add/remove) no longer drifts the doc; real semantic
  change still does.
- **`call_target_and_leftmost`** treats `::` as a path separator alongside
  `.`, enabling Rust `Item::method()` and PHP `Class::method()` to extract
  rightmost target + leftmost identifier correctly.

### Tooling
- Tool count: 30 → 33 (+ link_requirements, unlink_requirements,
  get_requirement_dependencies; find_endpoints replaced an internal helper).
- Tests: 76 → 83 (+1 audit transitive split, +1 git_diff not-a-repo,
  +3 body_hash stability, +2 decorators in dead/endpoints, +1 Rust
  scoped, +5 RF deps, +1 golden dataset runner, +misc).
- Schema migration v3: `symbol.decorators` + `rf_dependency` table.

### Deferred to v0.6
- mkdocs site (C5) — nontrivial setup, not blocking.
- Auto-doc on drift mode in the watcher — needs careful UX around LLM
  cost.
- Streaming graph queries via SQLite recursive CTE — only matters above
  ~50K symbols.

---

## [0.4.0] — 2026-05-01

The "multi-language parity + agent UX" release. Closes the scoped-resolution
debt from P0.4 across 5 more languages, adds three aggregator tools that
reuse the call graph + RF tables for free, and surfaces `did_you_mean`
suggestions on misspelled symbol identifiers.

### Added
- **Scoped resolution for TS/JS, Go, Ruby, PHP** (P1) — closes the multi-language
  parity gap from P0.4 (Python-only). ES6 imports + CommonJS requires for
  TS/JS, package imports + aliases for Go, `require_relative` for Ruby (+
  Const.method receiver lookup), `use` namespaces for PHP (+ `Class::method`
  scoped-call lookup). Cross-file/cross-package calls now emit `symbol_edge`
  rows with `weight=1.0`.
- **`find_dead_code()`** (P2) — symbols with zero callers and zero RF links;
  filters entry-point paths (`tests/`, `scripts/`, `bin/`, `__main__.py`,
  `manage.py`) and implicit entry points (dunders, FastMCP `register` outers,
  DI helpers).
- **`audit_coverage()`** (P2) — three RF coverage signals:
  `modules_without_rf`, `rfs_without_implementation`, `rfs_low_confidence`
  (avg confidence < 0.7).
- **`find_orphan_tests()`** (P2) — test functions whose forward call cone
  never reaches a non-test symbol.
- **`did_you_mean` field** (P2) on every `Symbol '<x>' not found` error
  across 5 tools (`get_symbol_info`, `get_call_graph`, `analyze_impact`,
  `link_requirement_to_code`, `generate_docs`). Two-pass matcher: SQL
  substring + difflib edit-distance.
- **`stop_all_watchers()` + `atexit` hook** (P2) — server shutdown flushes
  WAL files cleanly.

### Changed
- `_resolve_module_path()` for TS/JS converts relative paths and strips
  `.ts/.tsx/.js/.jsx/.mjs/.cjs` plus trailing `/index`.
- `call_target_and_leftmost()` now reads `receiver` (Ruby), `scope` (PHP),
  `object` (JS member access) fields. Strips PHP `$` and namespace
  backslashes when computing the leftmost identifier.

### Tooling
- Tool count: 26 → 29.
- Tests: 53 → 71 (59 default + 2 embeddings + 10 new in this batch).
- New language fixtures: TS / JS / Go / Ruby / PHP cross-module dirs.

### Fixed (CI)
- `.github/workflows/ci.yml` switched from `uv pip install --system`
  (PEP 668: externally managed `/usr` Python on Ubuntu runners) to per-matrix
  `uv venv --python X.Y` + `uv run pytest`. Matrix now actually runs each
  Python version; embeddings job also fixed.

---

## [0.3.0] — 2026-04-30

The "honesty + agent-loop" release. Closes the multi-language coverage debt
from v0.2 and adds the killer demo tool: `git_diff_impact`.

### Added
- **`git_diff_impact(base_ref, head_ref, max_depth)`** — changed files →
  callers → impacted RFs → suggested test files. The CI/PR-review entry
  point. (P1)
- **`delete_requirement(rf_id)`** — cascade-removes `rf_symbol` links. (P1)
- **`import_requirements_from_markdown(path)`** — bulk-create RFs from
  `## RF-NNN: Title` markdown with `**Prioridad:**` / `**Módulo:**`
  metadata. Idempotent. (P2)
- **`code://symbol/{qname}` resource** — fetch the source body of a symbol
  by qualified name. (P2)
- **`watch=True` flag on `index_project`** — start the file watcher in the
  same call. (P1)
- **Hypothesis property tests** — 4 properties covering matcher invariants,
  resolver weights, and indexer idempotence. (P2)
- **Memory benchmark** — RSS sampling during index of `requests` repo,
  baseline in `bench/results-baseline.json`. (P2)
- **GitHub Actions CI** — matrix Python 3.10/3.11/3.12 + dedicated
  embeddings job. (P2)
- **Ruby + PHP fixtures + extractor tests** — upgrades both languages from
  "untested" to "tested" in the language-support table. (P2)
- **Embeddings smoke test** — guarded by `pytest -m embeddings`, validates
  fastembed + sqlite-vec end-to-end when extras are installed. (P1)

### Changed
- **Auto-scan `@rf:` annotations after every `index_project`** — traceability
  stays fresh without requiring a separate `scan_rf_annotations` call. (P0)
- **PageRank infrastructure filter** in `get_project_overview` —
  `_is_infrastructure` heuristic excludes DI helpers, dunders, FastMCP
  `register` outers, and 1-line wrappers from the top-N by default. Opt-in
  with `include_infrastructure=True`. (P0)
- **Scoped resolution by imports for Python** — `symbol_ref.scope_module`
  populated from `import` / `from … import …` statements. Edges resolve to
  weight=1.0 when the target is in scope, weight=0.5 only as global
  fallback. (P0)
- **Migration `_migration_state.needs_reextract`** consumed correctly so
  stats reflect post-upgrade reality. (P0)

### Tooling
- **26 MCP tools** (was 23 in v0.2). Net additions: `git_diff_impact`,
  `delete_requirement`, `import_requirements_from_markdown`.
- **53 tests** total (51 default + 2 `embeddings`-marked).
- **8 languages with passing extractor tests:** Python, Go, Java,
  JavaScript, TypeScript, Rust, Ruby, PHP.

---

## [0.2.0] — internal

Multi-tenant + tool consolidation. Tagging skipped; rolled into v0.3.

### Added
- `use_workspace(path)` runtime workspace switching, then per-call
  `workspace=` argument. LRU cache (size=8) of DB connections.
- `start_watcher` / `stop_watcher` / `watcher_status` (watchdog wrapper).
- Bench suite (`bench/run.py`, `bench/results-baseline.json`).
- Large-repo procedural fixture (100+ symbols).
- Regression test suite locking in 4 prior bugs (edge wipe on idempotent
  re-index, FTS5 score corruption, signature drift, lost edges from
  unchanged files during incremental).

### Changed
- **Tool consolidation 25 → 23.** Six v0.1 tools were removed in favor of
  parameterized variants (see migration table below).
- Stateless server: workspace is resolved per-call (env →
  `LIVESPEC_WORKSPACE` → cwd) instead of held as global state.
- Persistent `symbol_ref` table (replaces in-memory ref dict from earlier
  experiments).

### Removed (breaking)
| v0.1 tool | Replacement |
|-----------|-------------|
| `find_references(identifier)` | `analyze_impact(target_type='symbol', target=qname, max_depth=1)` — read `impacted_callers` |
| `suggest_rf_links(rf_id)` | `search(query=<rf.title + rf.description>, scope='code')` + post-filter |
| `embed_pending()` | `rebuild_chunks(embed='yes')` |
| `generate_docs_for_symbol(identifier)` | `generate_docs(target_type='symbol', identifier=…)` |
| `generate_docs_for_requirement(rf_id)` | `generate_docs(target_type='requirement', identifier=rf_id)` |
| `detect_stale_docs(target_type)` | `list_docs(target_type, only_stale=True)` |

---

## [0.1.0] — internal

Bootstrap. Phases 0–6 of the original design.

### Added
- FastMCP 2.x server with stdio transport, `fastmcp.json` entry.
- SQLite schema (`project`, `file`, `symbol`, `edge`, `rf`, `rf_symbol`,
  `doc`, `chunk` + FTS5 + optional `vec0` virtual table). WAL mode,
  `foreign_keys=ON`.
- Tree-sitter + `tree-sitter-language-pack` parsing for the multi-language
  generic extractor.
- Python `ast`-based extractor for high-precision Python (functions,
  classes, methods, decorators, calls).
- NetworkX call graph + PageRank with pure-Python fallback.
- xxhash content/body/signature hashing for incremental re-index.
- Two-level `@rf:` annotation matcher (`@rf:RF-NNN` weight 1.0,
  verb-anchored phrase weight 0.7) with negation guard.
- BM25 (`rank-bm25`) + FTS5 keyword search; optional `[embeddings]` extra
  with `fastembed` + `sqlite-vec` and Reciprocal Rank Fusion.
- `generate_docs` (dual-mode: caller-supplied vs MCP sampling), drift
  detection on body + signature hashes, `export_documentation` to markdown
  or JSON.
- 7 user-facing prompts: `onboard_project`, `analyze_change_impact`,
  `audit_requirement_coverage`, `extract_requirements_from_module`,
  `document_undocumented_symbols`, `refresh_stale_docs`, `explain_symbol`.
- Resources: `project://overview`, `project://index/status`,
  `project://requirements`, `project://requirements/{rf_id}`,
  `project://files/{path*}`, `project://symbols/{qname*}`,
  `doc://symbol/{qname*}`, `doc://requirement/{rf_id}`.

[0.12.0]: https://github.com/Rixmerz/livespec/compare/v0.11.0...v0.12.0
[0.23.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.23.0
[0.11.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.11.0
[0.7.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.7.0
[0.6.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.6.0
[0.5.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.5.0
[0.4.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.4.0
[0.3.0]: https://github.com/Rixmerz/livespec/releases/tag/v0.3.0

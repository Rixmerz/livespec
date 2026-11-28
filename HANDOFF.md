# livespec — Session Handoff

> **Para reanudar el trabajo después de `/clear`:** abrí este archivo y pedile al agente "leé HANDOFF.md y continuá". Contiene todo el contexto necesario para seguir sin re-explicar.

---

## 1. Identidad del proyecto

- **License:** GNU AGPL v3.0 only (`LICENSE`, SPDX `AGPL-3.0-only`).
  Relicensed from MIT in the post-0.29 docs/license pass. Network copyleft
  applies when a modified livespec is offered over a network (MCP/SaaS/API).
- **Repo remoto:** https://github.com/Rixmerz/livespec (branch `main`)
- **Repo local:** `<repo>` (Arch box,
  desde 2026-06; el path histórico `<repo>`
  era la máquina macOS anterior — referencias viejas en este doc pueden
  mencionarlo)
- **Demo project:** `<demo-repo>` (4 archivos Python con `@rf:` annotations en docstrings, ya tiene RFs persistidas en su `.mcp-docs/docs.db`)
- **MCP server:** Claude Code plugin `livespec@livespec-dev` **0.33.0**
  (marketplace `livespec-dev` = `Rixmerz/livespec`; also installable as
  `livespec@rixmerz`). Pin `uvx livespec@0.33.0` and/or Cursor `user-livespec`
  pointing at a local checkout. **Every tool requires `workspace=/abs/repo`**
  — there is no `LIVESPEC_WORKSPACE` env fallback (removed).
- **Git user:** Juan Pablo Díaz S.
- **GitHub user:** Rixmerz (auth via gh CLI con scopes `repo, gist, read:org, workflow`).

---

## 2. Stack técnico (no cambiar sin razón)

- **FastMCP 3.x** — stdio transport, src-layout, `fastmcp.json`
- **SQLite** (un único `docs.db` en `.mcp-docs/`), WAL, ACID, foreign_keys=ON, single-file backup con `cp`
- **tree-sitter + tree-sitter-language-pack** (1.6.2 — pinned `<1.6.3` por falta de wheel macOS arm64 en versiones más nuevas)
- **Python `ast`** para extracción Python de alta precisión + scoped resolution por imports
- **NetworkX 3.x** para call graph + PageRank (con fallback pure-Python si scipy no está)
- **xxhash** para content/body/signature hashing
- FTS5 BM25 lane usa el bm25 nativo de SQLite (la dep `rank-bm25` se removió en v0.20 — nunca se importaba)
- **watchdog>=4.0** para file watcher
- **hypothesis + psutil** en `[dev]` extras
- ~~fastembed + sqlite-vec~~ **eliminados** (**v0.29.0**) — `search` es FTS5-only; mig v19 limpia `chunk_vec_*` / `embedded_at`

Todo el stack es local-first: 0 servicios externos, 0 API keys obligatorias, 0 Docker.

---

## 3. Estado actual

### v0.38.0 (release preparado 2026-11-28, rama local `ls-rel`)

Commit `chore(release): 0.38.0` sobre `b03bb38` (merge del PR #31). Solo ediciones de
archivos: CHANGELOG `[Unreleased]` promovido a `[0.38.0] - 2026-11-28`, versión 0.38.0 en
`pyproject.toml`, `uv.lock`, `plugin/.claude-plugin/plugin.json`, `plugin/.mcp.json` y
`plugin/commands/livespec-ui.md` (pines `uvx livespec@...`). Sin tag ni GitHub release:
el dueño etiqueta desde su máquina (dispara el workflow de PyPI). Suite: 1588 passed; ruff check + format limpios; `uv build` produce 0.38.0.
Las secciones "Unreleased" de abajo son historia de lo que quedó en 0.38.0.

### Unreleased — trial Django a escala (rama `ls-scale`, local sobre `95a5334`)

**1586 tests (1575 + 11 nuevos; uno de `test_type_ref_precision.py` cambió de expectativa:
un `from .core import *` ahora se sigue).** Sin migración (la última sigue en v35).
Defectos de la prueba orient + migrate de una regla en Django 5.1.4 (2832 archivos,
39,8k símbolos):

1. Re-exports de Python: `py_modules.PyModules._lookup_star` (star import, `__all__`
   literal, ciclos y saltos acotados) + `indexer._resolve_refs` (la llamada resuelve por
   la cadena cuando el módulo no define el nombre; también con renombre
   `from m import f as g`, el extractor guarda el nombre original). Tests:
   `test_python_reexport_calls.py`.
2. Clases usadas: el extractor Python escaneaba solo cuerpos de función; ahora
   `_collect_calls` también corre sobre el cuerpo de clase (las llamadas son de la clase) y
   un nombre pasado como argumento de llamada es un ref `type` (solo se conserva si nombra
   una clase del proyecto). Tests: `test_class_body_and_argument_refs.py`. El código a
   nivel de módulo sigue sin símbolo emisor (lo cubre el escáner por nombre de dead code).
3. `find_data_access`: `summary_only` ya no trae `unresolved_models` (solo el conteo),
   `path` y `include_tests` (FileScope en `data_access_store.py`). Tests:
   `test_data_access_scope.py`.
4. `find_dead_code(path=)` -> `runtime_coverage` (`public_runtime_state(path=)`).
5. `analyze_impact(symbol)` lista profundidad 1 y cuenta el resto por profundidad
   (`include_transitive=True` lista todo); overview con 30 nombres estructurales.
   Tests: `test_payload_trim.py`.
6. Aristas runtime: ya estaban etiquetadas (`via_external_edge`); se añadió
   `external_edges.runtime_only_hint`.

Cifras Django (copia en `/tmp/claude-0/ls-scale-fixture`): overview 20,8 -> 5,6 KB;
`analyze_impact(formset_factory)` 63 -> 19 KB; `find_data_access(summary_only)` 175 -> 0,8 KB;
aristas totales 374k -> 347k (menos fan-out por re-exports resueltos).
**Proyectos ya indexados:** el próximo `index_project` re-extrae Python.

### Unreleased — trial Java (Spring PetClinic)

**Rama `ls-java` (local, sobre `c8510ce`): hallazgos del trial Java, 1570 tests + 5 nuevos
(`tests/test_java_petclinic_trial.py`; un test de `test_spring_angular.py` cambió de expectativa).**
(1) Receptor tipado en Java: `x.m()` con `x` local/parámetro/campo/`this.campo` de tipo declarado
-> `symbol_ref.receiver='object'` + `receiver_class`, el resolver (`indexer._resolve_refs`, rama
`RECEIVER_OBJECT`) ata al método de esa clase o su ancestro indexado a peso 1.0 y no hace
fan-out; tipo que no es clase del proyecto, `var`, lambda, nombre declarado dos veces con tipos
distintos o cadena -> resolución previa. PetClinic: `Owner.addVisit` 0 -> 3 callers.
(2) Spring: prefijo de `@RequestMapping` de clase, formas array/`value=`/`path=` y
`@RequestMapping(method=)` de método, una ruta por path (`_java_mapping_routes`); PetController era
el único con prefijo de clase y la feature nunca existió. (3) `find_dead_code`: `main`, métodos de
interfaces Spring Data y `@Override` de bases externas, siempre fuera (`framework_implemented`).
(4) JPA: `_Java._relationships` + `_derive_jpa_relationship_rows`; pets/visits/specialties/
vet_specialties dejan de ser `unaccessed`. (5) `propose_specs_from_codebase`: sin cambio, ya tiene
`max_proposals`. Pendiente: su agrupación por prefijo de qname da un solo spec "Java"
(`src.main.java`) con `module_depth=3`.

### Unreleased — evidencia de ejecución, aristas de herencia/tipo, acceso a datos, clones

**Rama `fix/trial3-js` (local): tercer trial (CLI JavaScript), 1570 tests + 14 nuevos
(`tests/test_trial3_js.py`).** `new X()` en JS/TS crea arista `calls`; los símbolos `module` ya no son
candidatos de `find_dead_code`; vendor/bundles (`vendor`, `third_party`, `dist`, `build`, `out`,
`coverage`, `*.min.js`, `*.bundle.js|mjs`, línea >2000 chars en 2 KB) se omiten por defecto con
`generated_skipped` en `index_project` (`include_generated=True` o `!vendor/` en `.livespec.toml`);
los errores de middleware ya no vienen en sobre de lista. Export JS sin callers: no reproducido.

**Rama `fix/trial2-findings` (local, sobre `4a9240c`): segundo trial.** `find_dead_code(path=)`
(archivo o directorio relativo, mismo prefijo que `find_clone_clusters`; candidatos, tiers
runtime y todos los conteos solo de lo definido ahí; ruta desconocida -> `mcp_error` con hint);
`get_project_overview.runtime_evidence` suma `symbols_non_test` y `symbols_with_hits_non_test`
(denominador de cobertura); migración 35 `runtime_source.index_run_id` (último run que cambió
archivos al ingerir, backfill desde `ingested_at`) y `stale_evidence: true` + `sources` en
`runtime.rescued` y `runtime_stale_*` en `quick_orient` cuando toda fuente con hit es anterior
al último run que cambió algo (regla gruesa: no se puede preguntar por "archivo de un llamador
previo" porque su re-extract ya borró las aristas runtime). Se marca, no se descarta. Además
se restauró el cuerpo de `_m030` (solo tenía docstring, no encolaba el re-extract) y
`test_migration_30` ya no usa `MIGRATIONS[-1]`. Suite: **1556 passed**.

**Merge previo `fix/trial-findings` (`4a9240c`): hallazgos del primer trial.** Endpoints Flask,
tier `registered_by_decorator` en `find_dead_code`, lecturas por relaciones many-to-many en
`find_data_access`, `ingest_traces(remove=True, trace_path=[...])` selectivo, parámetros
desconocidos -> `mcp_error` con los nombres válidos, y `.mcp-docs/` con `.gitignore`
autoexcluyente.

**Rama `fix/java-implicit-members` (local, sobre `5f5567b`): miembros Java implícitos.**
Records = símbolo `class` + un método accesor por componente; Lombok (`@Getter`/
`@Setter`/`@Data`/`@Value`, clase o campo) genera `getX`/`isX`/`setX` en la línea del
campo, marcados `livespec:generated:*` en `decorators` (sin migración; `find_dead_code`
los omite salvo `include_infrastructure`); `this::m`, `this.m()` y `m()` en constructor
o inicializador resuelven por la jerarquía (clase, ancestros, clase contenedora);
`src/main/java` y `src/test/java` son un solo paquete (se compara la declaración
`package` dentro del módulo, gana la raíz del llamador). `@ToString`/`equals`/`@Builder`
no se modelan. java-design-patterns: muestra de 40 referencias 29 aciertos / 3 destino
erróneo / 8 sin arista -> 39 / 0 / 1; `calls` 102 336 -> 119 586 (+17 k, casi todo
abanico 0.5 hacia accesores generados). Suite: **1527 passed**.

**Rama `fix/super-overrides-barrels` (local, sin integrar).** Resolver/extractores:
`super()` resuelve al método de la base más cercana (DFS izquierda-derecha);
`analyze_impact`/`quick_orient` informan overrides (`overriding_methods`,
`overridden_by`, `overrides`); aristas atadas por span (símbolos con el mismo
qname); enum/`@interface` Java y enum/alias TS son símbolos; barrels TS (5 saltos)
y alias de import; `Type::method` y tipos anidados en Java. Migración **34**
(`symbol_ref.receiver_class`, re-extract). Suite: **1514 passed**.

**Rama `fix/evident-class-param`:** un parámetro sin anotación es de clase evidente
solo si una sentencia directa del cuerpo lo reasigna (`t = Template(t)`) antes de
cualquier otro uso; si no, resolución por nombre. `Type::miembro` en Java sin símbolo
(Lombok, record) y clase con ancestros todos indexados: sin arista. Django: +1 en
`django/` (`setup_databases -> TimeKeeper.timed`), +65 en `tests/` (`render_template`,
reasignación condicional), 0 quitadas. Suite: **1517 passed**.

**Rama `fix/trace-noise`: `ingest_traces` ignora spans de orden imposible.**
`parent_not_yet_entered` / `parent_already_exited` (misma traza, mismo hilo; Node
exento) no crean arista ni hit y se cuentan en `skipped` y `discarded_spans`.
Suite: **1457 passed**. `bench/results-ecosystem.json` re-medido con el FlowTrace
corregido (artefactos del serializador 27.8 % -> 0 en click). El helper `_Trace`
de `tests/test_trace_ingest.py` ahora deja los spans abiertos hasta `close()`/`write()`
(el orden real); los exits inmediatos que escribía antes eran órdenes imposibles.

**Rama `ccr-e8c6f0df-fdpwls` (PR #31, borrador), sobre `c9b7afd` (v0.37.0).**
`pyproject.toml` sigue en 0.37.0. Suite medida en este árbol: **1490 passed**
(`uv sync --all-extras && uv run pytest -q`; antes del lote, 1326).
**44 core / 59 tools**, migraciones 29–33. Cuatro piezas, cada una con su
commit y su entrada en CHANGELOG `[Unreleased]`:

- `ingest_traces` (mig. 29): detalle abajo.
- Aristas nativas `inherits` / `references` para Python, TS/TSX y Java
  (mig. 30, solo marca re-extract). Una clase base usada solo por herencia o
  un tipo usado solo en anotaciones ya no figura como código muerto;
  `analyze_impact` muestra subclases y usuarios del tipo. `who_calls` sigue
  mostrando solo invocaciones por defecto. Enum y alias de tipo no-objeto de
  TS no son símbolos, así que no reciben aristas.
- `find_data_access` (mig. 31, `tools/data_access.py`): qué símbolo lee o
  escribe qué tabla, desde SQL en strings y ORM (SQLAlchemy, Django, Prisma,
  Knex, JPA). Los modelos Prisma y las entidades JPA sin `@Table` quedan como
  no resueltos. Rama `fix/data-access-recall` (mig. 33): SQL en constantes y
  variables locales, constantes importadas (un salto), `CREATE TABLE` en código
  como declaración, convención Flask-SQLAlchemy, SQLAlchemy 2.0 y colecciones
  write-only; validado en delta-cube, livespec y microblog (ver CHANGELOG).
- `find_clone_clusters` (`tools/clones.py`, sin migración) y modo esquema en
  `quick_orient` (acepta una ruta de archivo; en clases agrega sus miembros).

Pendiente del owner: abrir el cambio OpenSpec de estos requisitos, y decidir
versión y tag.

#### Detalle de `ingest_traces`

Qué aterrizó (CHANGELOG `[Unreleased]`):

- **Tool core nueva `ingest_traces(trace_path=None, dry_run=True, remove=False)`**
  → 42 core / 57 tools en ese commit. Lee JSONL FlowTrace schema v2 (un archivo, una
  lista, o un directorio de `*.jsonl`), en streaming, y resuelve cada `enter` a
  un símbolo ya indexado: por `file`+`line` (path exacto, si no sufijo único; el
  nombre del método tiene que coincidir con el símbolo de esa línea) o por
  nombre único (method + class + module según el runtime). Nunca adivina; lo
  demás va a `unresolved` por razón.
- **Dominio:** `domain/trace_ingest.py` (lector, `SymbolResolver`, `TracePlan`,
  persistencia, lectura de evidencia) y `domain/location.py` (la query de
  `resolve_location`, ahora compartida; payload de esa tool sin cambios).
- **Migración 29 `runtime_evidence`:** `runtime_source` (una fila por ARCHIVO
  de traza: path + content hash), `runtime_hit` (conteos por símbolo y
  source), `runtime_edge` (pares caller→callee por source). Las filas
  `symbol_edge` con `origin='runtime:flowtrace'` se derivan de `runtime_edge`.
  No se reutilizó `external_ingest` (mig 23): es una fila por (project, origin)
  con un solo path, y la evidencia runtime es la suma de varios archivos.
- **Idempotencia = por archivo fuente.** Re-ingerir un archivo (mismo path, o
  mismo contenido en otro path) reemplaza lo que aportó: no duplica hits y
  retira la arista que sólo ese archivo sostenía. Archivos distintos acumulan.
  `remove=True` borra exactamente aristas + hits + provenance de este origen.
- **Consumidores:** `who_calls` / `who_does_this_call` marcan
  `via_external_edge: "runtime:flowtrace"`; el bloque `external_edges` nombra
  el origen y reporta `stale.evidence_lost` tras un re-extract;
  `find_dead_code` gana `runtime` (`rescued_by_runtime`, `not_seen`,
  `no_evidence`) y `runtime` por candidato — sólo si hay hits; sin trazas el
  payload es idéntico byte a byte (test). `quick_orient.runtime_calls`,
  `get_project_overview.runtime_evidence` y `project://index/status` idem.
- `ingest_external_graph(remove=True)` ya no se lleva una arista que una traza
  también observó (se re-afirma bajo el origen runtime).
- **Tests:** `tests/test_trace_ingest.py` (21) + un caso en
  `tests/test_error_shape.py`.

Pendiente / a decidir por el owner:

- OpenSpec: `openspec/specs/graph/spec.md` no tiene todavía un requirement
  para evidencia runtime (no se abrió un change en `openspec/changes/`).
- Un `index_project(force=True)` re-inserta todos los símbolos y por lo tanto
  borra toda la evidencia runtime (igual que hace con las aristas Graphify);
  no hay auto-re-ingesta equivalente a `[graph] auto_ingest`.
- Los golden fixtures de FlowTrace todavía no traen `file`/`line`; la
  resolución por ubicación está probada con trazas escritas a mano, no con
  salida real de las capas de captura.

**Rama `fix/trial-findings` (local, sin integrar; commits dc1dd65..b1d7f2e).** Siete hallazgos del primer
ensayo en una app Flask: métodos/prefijo/framework en `find_endpoints`, tier `registered_by_decorator` y
`runtime.rescued` en `find_dead_code`, lecturas de la tabla de asociación en `find_data_access`,
`ingest_traces(remove=True, trace_path=...)` parcial, error de parámetro desconocido con hint, y
`.mcp-docs/.gitignore`. Detalle en CHANGELOG `[Unreleased]`.

### v0.36.0 (released 2026-11-01)

Release of three fixes found running livespec on a mid-size Python + TypeScript repository:
attribute calls resolved by their receiver (migration 28, `symbol_ref.receiver`; a str method no
longer links to a project function of the same name, calls never cross language families) and
`find_orphan_tests` counting tests only (#24); a 35% faster fresh index with byte-identical
output and CLI subcommands that no longer import the MCP server (#25); and the PR spec-impact
comment, which imported no specs and never counted a spec definition edit (#26). Suite: 1323
passed. See CHANGELOG [0.36.0].


**HEAD: `02ac6a5` (part release: OpenSpec deltas, archive, CHANGELOG,
ROADMAP, cross-repo guide, HANDOFF), on top of part plan-tool `400d73b` and
part schema-edit `5def9f9`, plus a docs-only follow-up `17dd70b` and the
dogfood follow-up fix on top of it (below). Not pushed, not tagged;
`pyproject.toml` stays at 0.33.0.**
Virtual schema-first is complete, all three phases, under `[Unreleased]`:
**41 core / 56 tools** in all, no new migration in that batch (27 was the last; 28 came with the attribute-call fix below). The
OpenSpec change is archived (`openspec/changes/archive/2026-10-25-virtual-schema-first/`),
so `openspec/specs/schemas/spec.md` holds the ten `schemas-*` requirements.
Tests measured in this tree: **1267 collected, 1267 passed**. The owner's
rule: nothing is pushed, tagged or version-bumped until all three phases are
done and validated; they are done, and the push, tag and release wait for the
owner.

### Fix (Unreleased) — diff impact sees spec definitions; the PR comment sees specs

Branch `fix/diff-impact-spec-files` from `origin/main` (`9478b92`). The PR
comment job said "No tracked specs are touched" on PR #24 (which edited two
`openspec/specs/*/spec.md`) and PR #25 (core indexer code). Reproduced on a
fresh clone: the index `scripts/pr_diff_impact.py` builds held 0 specs and 0
links — the script never imported `openspec/` (no `.livespec.toml`, and it
skipped even the `[specs]` sync). It now calls `import_specs` (config, else
`openspec/`). Separately, spec definition edits were never a touch:
`domain/tracks.spec_definition_edits` reads them from git; `git_diff_impact`
adds `spec_definitions_changed`, `compute_diff_spec_impact` adds `via`,
`definition_change`, `definition_path`, `specs_indexed`; the comment has a
`How` column and says when the index holds no specs. Tests:
`tests/test_diff_spec_definitions.py` (5); key-set tests updated in
`test_git_diff_schema_impact.py` and `test_rf_trend.py`. 1275 → 1280.

### Perf (Unreleased) — index pipeline and a CLI that skips the server

Branch `perf/index-pipeline`, stacked on `fix/attribute-call-resolution`
(not on `main`, no PR). `server.py` keeps `main()` and builds `mcp` lazily
from the new `app.py` (PEP 562 `__getattr__`), so `index`/`status`/
`grammars`/`--version` never import fastmcp (`tools/indexing.py` imports
`FastMCP` only for typing). `_py_extract` finds nested imports and classes
with `_py_walk_statements` (statements only, `ast.walk` order) and
`_collect_calls` uses `_py_children`; `_py_enum_names` takes the class list.
`_replace_symbols`, `_resolve_refs` and `rag.rebuild_chunks` (`_ChunkWriter`)
batch with `executemany` and keep the same rowids. `body_hash` is unchanged
(the `ast.dump` cost was a profiler artefact; see CHANGELOG). Proof: table
dumps of a fresh index of the cauce copy and of livespec, and of an
incremental re-index, are byte-identical before/after. Tests:
`tests/test_python_extract_equivalence.py`, `tests/test_cli_lazy_server.py`.
Numbers in CHANGELOG.

### Fix (Unreleased) — attribute calls need receiver evidence; orphan tests are tests

On top of `f8268d2` (release 0.35.0), branch `fix/attribute-call-resolution`
(owner opens the PR; not on `main`). Two bugs found indexing a mixed Python +
TypeScript repo with 0.35.0. **Migration 28** (`symbol_ref.receiver`) is now
the last; it queues a re-extract on a DB that holds symbols.

1. The resolver linked `X.f()` to any symbol named `f`: one module-level
   `join` got 457 callers (2 real) from `"".join`, `os.path.join`,
   `sep.join` and TS `parts.join`, and led `get_project_overview`.
   `_py_extract` / `_ts_collect_calls` now classify the receiver
   (`RECEIVER_MODULE|SELF|OBJECT`; literals emit no ref) and scope an
   imported receiver to the dotted path it names (`ExtractResult.bindings`;
   imports nested in functions count). `_resolve_refs` keeps a call inside
   its language family, sends `self`/object receivers to methods only
   (`self.f()` in a base-less Python class: its own methods), and caps a
   method matched on an unknown object at 0.6. Python and JS/TS receivers
   only; other tree-sitter languages drop literal receivers and otherwise
   resolve as before. Call edges on that repo 29,363 → 16,195; livespec
   4,265 → 3,863.
2. `find_orphan_tests` took every function in a test file as a test (203 of
   219 rows were helpers). `_is_test_function` follows each runner's
   collection rule; `test_helper_symbols_skipped` is new. 218 → 28 on that
   repo, 46 → 18 on livespec.

Tests: `tests/test_attribute_call_resolution.py` (6), one new in
`tests/test_aggregator_tools.py`, one new + one rewritten in
`tests/test_test_file_detection.py` (an `orphanHelper` in a `*.test.ts` was
asserted to be an orphan test; it is a helper), and the
`tests/test_weight_filter.py` fixture moved from `obj.helper()` (no longer
a fan-out) to a bare `helper()`. All new tests fail on `f8268d2`.
1267 → 1275 passed. Two refs of one caller reaching one callee now keep the stronger weight whatever their order (`seen_pairs` holds the best weight, not a set).

### Fix (Unreleased) — `get_state` follows a `group_db` that changes after first use

On top of `ff7afef`. `state.get_state` read `[workspace] group_db` only when it
built the `AppState`; a workspace used before `.livespec.toml` existed (or
before `group_db` changed) kept writing through the cached connection to
`.mcp-docs/docs.db` while `index_project` reported the new `group_db`, so the
shared DB stayed empty and `find_legacy_flows` said `grouped: false`. Now every
call compares the cached `settings.db_path` with `_read_group_db(ws) or
workspace_db_path(ws)`; on a mismatch it opens the new DB first (so a failure
keeps the old state), then `_close_state` (watcher, then connection) drops the
old one. The eviction path uses the same `_close_state`.
Spec: new requirement in `openspec/specs/storage/spec.md`. Tests: 4 new in
`tests/test_grouped_db.py` (group_db added, removed, unchanged keeps the same
state, `index_project` end to end); the three that change state were red before
the fix. 1263 → 1267.

### Dogfood follow-up (Unreleased) — the plain index, then sync order links

A full dogfood of phases 1-3 on a fresh copy of livespec (this tree's `src`
on `PYTHONPATH`, temp `LIVESPEC_HOME`, `Client(mcp)`) fixed three bugs, on
top of `17dd70b`:

- **3a item 10, fixed.** `import_specs_from_markdown_file` (behind
  `sync_openspec`, `import_specs_from_markdown` and the `[specs]` re-import of
  `index_project`) runs `scan_annotations` after writing the specs and returns
  `spec_links_created`. In the order `index_project` → `sync_openspec` the ten
  `schemas-*` ids now have 27 links, the same as after `force=True`; the sync
  creates 45 links over all 34 specs (the old "44 after force" was that total
  minus the next bug).
- **`git_diff_impact`'s `@spec:` was mid-sentence**, so it never linked
  (`_PREFIX_HEAD_RE` reads annotations at line start only). Moved to its own
  line; `tests/test_spec_import_links.py` now fails on any `@spec:<real id>`
  in `src` the parser would not read.
- **The stale refusal of `plan_schema_change(apply=True)` named
  `web:src/user.ts` twice** (interface + Zod in one file); deduplicated.
- Tests: `tests/test_spec_import_links.py` (4, each red before its fix) and
  one assertion in `test_a_target_edited_after_indexing_refuses_the_whole_apply`.
  1259 → 1263.

### v0.34 (Unreleased) — virtual schema-first, phase 3 of 3

Phase 3 answers *what exactly do I write in each repository?* The core tool
`plan_schema_change(entity, change, field, ...)` (`tools/schemas.py`, planner
and writer in `domain/schema_plan.py`, text engine in `domain/schema_edit.py`)
takes `add`, `remove`, `rename`, `retype` or `optionality` and returns every
declaration of the entity in the group with its action and a status: `edit`
with exact line edits (file, 1-based range, current and new text), `none`,
`manual` with a one-sentence reason, or `stale` when the file no longer
hashes as indexed. Each side keeps its spelling (`contact_email` in Python
and SQL, `contactEmail` in TS and Zod), a Pydantic `Field(alias=...)` is
renamed through the alias, a missing Python import is added, a SQL table
edit carries a PostgreSQL migration hint that is never written, and the
readers are `schema_impact`'s. Nine types can be written; `list` / `ref` /
`enum` / `unknown` are an `mcp_error`. It is read-only by default;
`apply=True` writes only the files of the projects in `apply_workspaces`,
refuses the whole apply with nothing written when a target changed since
indexing, resolves outside its root or no longer takes its edits, keeps mode
and line endings, never creates a file and never re-indexes. That is the
second sanctioned write into a project, after `CHANGESPEC.md`. No migration:
fields are placed by re-parsing the hash-verified file. The OpenSpec change
gained `Coordinated schema change plan` and `Applying a schema change plan`
(15 scenarios, each mirroring a named test) and is archived.

- **Commits**: `5def9f9` part schema-edit (`domain/schema_edit.py` +
  `tests/test_schema_edit.py`), `37b0f53` part plan-tool
  (`domain/schema_plan.py`, the tool, the `tests/fixtures/schema_group/`
  three-repo group, `tests/test_plan_schema_change.py`, README / CLAUDE.md /
  AGENT_QUICKSTART / BETA_CHECKLIST / Skill / both playbooks), `400d73b` (the
  empty-field validation case), then part release `02ac6a5` and its ROADMAP
  wording follow-up. Tests,
  by `pytest --collect-only` at each commit: 1097 (`ca8bbdb`) → 1222
  (`5def9f9`) → 1258 (`37b0f53`) → 1259 (`400d73b`); `test_schema_edit.py`
  124, `test_plan_schema_change.py` 36.
- **Verify** (this tree): `pytest -q` 1259 passed; `ruff check src tests`
  clean; `ruff format --check src tests scripts bench` clean (task 6.11 ticked:
  clean on `main` since `a298e7b`, 182 files); `openspec validate --all
  --strict` 13 passed, 0 failed (the change is archived, so 13 specs and no
  change); `docs/CROSS_REPO.md` = `templates/CROSS_REPO.md` and
  `docs/AGENT_PLAYBOOK.md` = `templates/AGENT_PLAYBOOK.md` by `cmp`.
- **Archive**: `openspec archive virtual-schema-first --yes` → `schemas:
  create`, `+ 10 added`; the placeholder Purpose of `openspec/specs/schemas/spec.md`
  is replaced with a real one; `grep -c '^### Requirement:'` on it gives 10.
- **Dogfood: archived copy** (`/tmp` copy, no `.git`, no `.venv`, a temp
  `LIVESPEC_HOME`, the copy's `src` on `PYTHONPATH`, `fastmcp` `Client(mcp)`):
  `index_project` (231 files, 2536 symbols), `sync_openspec` (34 specs
  created, 3 archived changes, `2026-10-25-virtual-schema-first` with 10
  deltas), `list_specs(capability="schemas")` returns exactly the ten ids.
  After a plain `index_project` the Spec links are still 0;
  `index_project(force=True)` creates 44, and `get_spec_implementation` then
  links all ten ids: `schemas-coordinated-schema-change-plan` to
  `schema_edit.edit_declaration`, `schema_plan.plan_change` and the
  `plan_schema_change` tool, `schemas-applying-a-schema-change-plan` to
  `schema_plan.apply_plan`, and the other eight to 1-7 symbols each (26 in
  all).
- **Dogfood finding (fixed since, see the follow-up above)**: `sync_openspec` imports the specs
  but links no existing `@spec:` annotation to them, and an incremental
  `index_project` with no changed file skips `scan_annotations` (it runs only
  when a file changed, on `force=True` or after a deletion,
  `domain/indexer.py:366`). So the documented "index, then sync" order leaves
  every new spec at 0 symbols until `index_project(force=True)` or
  `scan_spec_annotations`. Pre-existing; item 10 in 3a.

### v0.34 phase 2 summary (reference)

Phase 2 answers *what breaks, here and in the other repositories, if I change
this field?* The core tool `schema_impact(entity, change, field, ...)`
(`tools/schemas.py`, logic in `domain/schema_impact.py`) takes `add`,
`remove`, `rename` or `retype` and lists every declaration of the entity in
the group with the action it needs (`add` / `present`, `remove` / `absent`,
`rename` / `both_present` / `renamed` / `absent`, `retype` / `compatible` /
`absent`), then every reader with project, file, line, role (`endpoint` with
method and path, `test`, `symbol`) and the channels that found it: `graph`
(backward call cone over the union of the group's graphs, so a frontend
`fetch` reaches a backend handler through its route), `schema_binding` and
`spec:<id>` (mirrored `xrepo-*` ids join repos). `git_diff_impact` gains
`schema_impact` + `counts.schema_entities` only when a changed symbol is a
bound schema declaration: field changes read from git at base and head, the
actions the other declarations need, reader counts per project and a sample,
`follow_up` calls. `analyze_impact` does not follow schema links (phase 1's
open item 1, closed). The fixes: SQL backslash escapes in string literals no
longer drop later tables, and a Pydantic `Field(alias=...)` is matched by its
alias (no more false `missing_field`). The OpenSpec change now holds eight
`schemas-*` requirements and stays open until phase 3.

- **Commits**: `2ca5d55` P5 OpenSpec deltas, `57cd00b` + `61d9d60` P6
  extraction fixes (on `main`, merged with P5 in `31ff49d`; `ce97164` on the
  `cauce/task-838` side branch carries the identical P6 diff, so `git log -S`
  on `main` finds only `57cd00b`), `71e733b` P7
  `schema_impact` + the `git_diff_impact` fold (on top of P5), then P8 (this
  docs commit: CHANGELOG, HANDOFF, ROADMAP, cross-repo guide, `tasks.md`). P5
  and P6 joined as separate parts. Tests 1060 (`a44cf22`) → 1093 (P7 +28, P6 +5).
- **Verify** (this tree): `ruff check src tests` clean; `ruff format --check
  src tests` reports one file, `tests/test_schema_index.py:316`, which is
  pre-existing (it came in with `a44cf22` and is the same on `main`; item 7 in
  3a); `openspec validate --all --strict` 13 passed, 0 failed;
  `docs/AGENT_PLAYBOOK.md` = `templates/AGENT_PLAYBOOK.md` and
  `docs/CROSS_REPO.md` = `templates/CROSS_REPO.md` by `cmp`.
- **Dogfood: archived copy** (temp dir): `openspec archive
  virtual-schema-first -y` (+8 requirements) + a real Purpose → `openspec
  validate --all --strict` 13 passed, 0 failed. Through `Client(mcp)`:
  `index_project(force=True)`, `sync_openspec` (32 specs, 3 changes), re-index
  (219 files, 2338 symbols, 38 Spec links). `list_specs(capability="schemas")`
  returns the 8 ids; `get_spec_implementation` links
  `schemas-cross-repo-schema-impact` to `schema_change_impact` and the
  `schema_impact` tool, and `schemas-schema-impact-of-a-diff` to
  `diff_schema_impact`.
- **Dogfood: two-repo group** (backend: Pydantic `User`, two FastAPI routes
  building it, a test, a `.sql` table; frontend: a TS interface, two `fetch`
  calls to those routes, a function under a mirrored `xrepo-user-profile`
  Spec; all schemas `@schema: user`). `schema_impact` for remove `nickname`,
  rename `email` → `contact_email` and retype `id` → `uuid` lists the 3
  declarations with file:line (retype: Pydantic and SQL `retype`, TS `string`
  `compatible`, so `to_change` 2) and 6 readers: back `api/routes.py:9`
  `GET /api/users/{user_id}` and `:14` `POST /api/users` (endpoints, depth 1),
  `tests/test_routes.py:4` (test, depth 2); front `src/client.ts:3` and `:8`
  (graph, depth 2, across the routes) and `src/profile.ts:2`
  (`spec:xrepo-user-profile`). Called from the frontend, the frontend comes
  first. An unknown field `nick` → `did_you_mean: ["nickname"]`. After a
  second backend commit that drops `nickname`, `git_diff_impact(base_ref=
  "HEAD~1")` has `counts.schema_entities: 1` and one entry: `field_changes`
  `removed nickname` on the Pydantic model, `remove` actions for the SQL table
  and the TS interface, readers 6 (back 3: 2 endpoints + 1 test; front 3),
  `follow_up: ["schema_impact(entity=user, change=remove, field=nickname)"]`;
  with `summary_only=True` the readers keep `counts` and `by_project` and
  drop `sample`.
- **Dogfood: livespec itself** (a clone, no `group_db`): its product code binds
  no entity; the test fixtures bind `user-profile` (Pydantic, SQL, TS) and
  `address` (one Zod schema). `schema_impact(entity="user")` →
  `did_you_mean: ["user-profile"]`. On `user-profile`, remove / rename /
  retype / add give the expected actions per side and 0 readers, with both
  hints (no `group_db`; no call edge, type positions, `grep_in_indexed_files`).
  `git_diff_impact` over P7 (`HEAD~1`) and over phase 2 (`a44cf22`) has no
  `schema_impact` key: the changed `SymbolRef` dataclass is a schema
  declaration with no binding, so the payload is unchanged, as specified.
- **Dogfood findings** (code left alone): (1) in the group, every reader
  reaches the Pydantic model; the SQL table and the TS interface have no
  reader of their own, and the zero-reader hint stays silent because the
  graph channel found readers through the Pydantic side. That is the
  type-position cost the design names (item 9 in 3a). (2) Phase 1's dead-code
  item is closed by `a44cf22`: on livespec, `find_dead_code` with
  `include_non_python`, `include_public` and `include_infrastructure` lists 177
  candidates, none `table` or `variable`; its 13 `type_alias` candidates are
  Python aliases, not schemas.

### v0.34 phase 1 summary (reference)

Shared data schemas stay where they live, and livespec now knows which
declarations describe the same entity and where they drift, field by field.
Pydantic models, dataclasses, TypeScript interfaces and object type aliases,
Zod `z.object` consts and SQL `CREATE TABLE` (`.sql` files, read in pure Python
with no grammar) are recorded with typed fields: 13 neutral types
(`domain/schema_types.py`), optional and nullable kept apart, names matched
through `name_key` (`user_id` = `userId`). A `@schema: <entity>` line binds a
symbol to an entity without being a Spec annotation (`domain/matcher.py`);
`indexer._resolve_schema_links` links every pair bound to one entity,
database-wide, so a `group_db` links across repositories, in a dedicated
`schema_link` table that stays out of the call graph. The core tool
`schema_drift` and the resources `project://schemas` and
`project://schemas/{entity}` report `missing_field`, `type_mismatch`,
`nullability_mismatch` and `optional_mismatch` with file:line for every side
(`domain/schema_drift.py`, `tools/schemas.py`). Migration 27 `schema_symbols`
(4 tables) re-extracts existing indexes once. The OpenSpec change
`openspec/changes/virtual-schema-first/` (capability `schemas`, six
requirements) stays open until phases 2-3; until it is archived, the six
`schemas-*` ids on the new code are unknown to the real repo's store, as
expected.

- **Commits**: `5cf4226` P0 OpenSpec change, `2aae3e2` P1 field-level
  extraction, `13ae004` P2 persistence + `@schema:` + cross-repo links,
  `02ac814` P3 `schema_drift` + resources, then P4 (this docs commit:
  `tasks.md`, CHANGELOG, HANDOFF, ROADMAP, cross-repo guide). Tests 965 → 1008
  (P1) → 1019 (P2) → 1057 (P3).
- **Dogfood: archived copy** (temp dir): `openspec archive virtual-schema-first
  -y` + the real Purpose → `openspec validate --all --strict` 13 passed, 0
  failed. Indexed (216 files, 2262 symbols, no parser errors) and synced (30
  specs, 3 changes) through `Client(mcp)`; `scan_spec_annotations` created 35
  links and none of the six ids is unknown (the 7 unknown ids are pre-existing
  test fixtures). `get_spec_implementation` returns 5 / 5 / 2 / 1 / 2 / 2
  symbols for R1-R6: the 17 `@spec:schemas-*` annotations in `src/`.
- **Dogfood: two-repo group** (backend: Pydantic model + `.sql` migration;
  frontend: TS interface + Zod schema; all `@schema: user`): 4 schemas, 6
  links, one finding of each kind (`lastLoginAt` missing in both backend
  schemas, `is_active` bool vs SQL `INTEGER`, `email` nullable only in SQL,
  `nickname` optional in Pydantic and Zod but not in the TS interface), 1
  uncomparable (`payload`, a union), `created_at` = `createdAt` matched, a
  bound function listed under `not_schemas`, and `entity="usr"` →
  `did_you_mean: ["user"]`.
- **Dogfood: livespec's own `storage/schema.sql`**: 28 `table` symbols (= its 28
  `CREATE TABLE` statements; the FTS5 virtual table is skipped) with 194
  fields, no parse error. Across the repo, 93 schema declarations: 50
  dataclass, 31 sql_table, 5 zod, 3 pydantic, 3 ts_interface, 1 ts_type
  (fixtures included).
- **Dogfood finding (code left alone)**: `find_dead_code(include_non_python=True)`
  lists all 28 `table` symbols of `storage/schema.sql` as removal candidates
  (they have no callers); the default `find_dead_code` (8 candidates) is
  unaffected. Item 5 in 3a, since closed by `a44cf22`.

### v0.33.0 summary (reference)

**HEAD: `v0.33.0`, taggeado y liberado 2026-10-18.** Pin PyPI / plugin /
`uvx livespec@0.33.0`. Trae los tracks y `CHANGESPEC.md` (PR #22: 4 tools core,
38 core / 53 en total, migraciones 25 y 26) y `git_diff_impact` por símbolo.

**tracks: specs cambiadas vs. solo tocadas**

Sobre `635e3cc` (rama `ccr-82a9fa1e-z0iknt`), un commit con código, docs y el
cambio OpenSpec archivado. 965 tests.

- **Regla** (`domain/tracks.py:SpecTouch.tier`, `primary_spec`): una spec de un
  track es `changed` si el rango trae un delta OpenSpec para ella o si es la
  anotación explícita primaria (primer id de la primera línea `@spec:` /
  `@implements:`, lado head para añadidos/modificados, lado base para
  eliminados) de un símbolo cambiado; si no, `touched`. Menciones con verbo,
  `@tests:` / `@see:`, ids secundarios y filas de la tabla de enlaces nunca la
  vuelven `changed`. `AnnotationHit.explicit` (matcher) marca el nivel 1.
- **`CHANGESPEC.md`** (`domain/changespec.py`): las cambiadas conservan su
  `### <spec-id>`; las tocadas van en una línea
  `Also touched: a, b <!-- livespec:touched -->`, sin sección ni código
  propio. Solo se lee como specs tocadas una línea con el
  marcador: las líneas de continuación del Why no van indentadas, y un prefijo
  `Also touched:` a secas truncaría un Why anterior. Las entradas sin marcador
  se leen igual que antes (todas las secciones `changed`). Una spec tocada con
  why (dado o ya escrito) conserva su sección; `record_track` lee los whys ya
  registrados (`recorded_reasons`) antes de construir la entrada.
- **Tools**: `propose_track` / `record_track` devuelven `changed_specs` y
  `touched_specs` paginados (`counts.specs_touched` sigue siendo el total;
  `specs_changed` y `specs_touched_only` son los tramos); `record_track(include_touched_sections=False)`;
  `get_spec_history` y la UI marcan `tier`. Migración 26: `track_spec.tier`.
- **Evidencia**: en la app Deno Fresh, el rango de 7 deltas (antes 37 specs)
  queda en 7 changed + 30 touched; en livespec, `57b14ff..635e3cc` sigue en 8
  changed / 0 touched (sus anotaciones son de una spec por símbolo).
- **OpenSpec propio**: `tracks-changed-and-touched-specs` archivado en
  `openspec/changes/archive/2026-10-18-tracks-changed-and-touched-specs/`.
- **Abierto**: el código que solo alcanza a specs tocadas no se escribe en el
  archivo en la forma compacta (`include_touched_sections` lo recupera), así
  que `get_symbol_history` no lo ve; los tests
  anónimos (`Deno.test(...)`) siguen sin ser símbolos.

### Unreleased — tracks y `CHANGESPEC.md`: la historia de código ↔ spec

Rama `ccr-82a9fa1e-z0iknt` sobre `57b14ff` (main tras el PR #21): `01aed8b`
(código + docs) y el commit del cambio OpenSpec archivado. 956 tests.

- **Tracks** (`domain/tracks.py`, `domain/changespec.py`,
  `domain/git_range.py`, `tools/tracks.py`, migración 25): un track es un rango
  git con nombre y su porqué. `propose_track` (borrador, no escribe),
  `record_track` (escribe `CHANGESPEC.md` en la raíz, idempotente por rango),
  `get_spec_history`, `get_symbol_history`. Diff por símbolo con `body_hash`
  (el reformateo no cuenta), renombres pareados por nombre local, deltas
  OpenSpec por requisito, y en repos OpenSpec solo se acreditan specs que
  existían en el head del rango. `index_project` reconstruye las tablas
  `track*` desde el archivo. 38 core / 53 total.
- **`git_diff_impact` por símbolo**: `changed_symbols` 274 → 25 en un commit de
  39 archivos de una app Deno Fresh; 158 → 13 y 434 → 140 en dos commits de
  livespec.
- **OpenSpec propio**: cambio `tracks-y-changespec` archivado en
  `openspec/changes/archive/2026-10-18-tracks-y-changespec/`; nueva capacidad
  `openspec/specs/tracks/`, `analysis` y `ui` modificadas.
- **Abierto**: una función enlazada a muchas specs las marca a todas como
  tocadas (en el repo Fresh, 37 specs para 7 deltas); los tests anónimos
  (`Deno.test(...)`) no son símbolos y no aparecen en el track.

### Unreleased — ids de spec sin tildes, `const` de TS con JSDoc y gramáticas que no fallan en silencio

Integrado en la rama `ccr-82a9fa1e-z0iknt` junto con `livespec ui` (abajo).
939 tests.

- **Transliteración de ids** (`domain/md_specs.py`, `domain/spec_alias.py`,
  migración 24 `spec_alias`): los encabezados con tildes dan ids legibles; los
  ids viejos se renombran en el lugar al sincronizar y quedan como alias, así
  las anotaciones `@spec:` antiguas siguen enlazando y se reportan como
  `deprecated_annotation_ids`. Probado sobre un repo OpenSpec en español de 186
  requisitos y su base v21 real: 0 creados, 76 renombrados, 311 enlaces
  conservados.
- **TS/JS `const`** (`domain/extractors.py`): el JSDoc se lee de la
  declaración; `const x = wrapper(<fn>)` de nivel módulo (Fresh 2 `define.*`,
  `forwardRef`) y `define.page(function X(){})` son símbolos función; métodos de
  objetos con `name` se califican por él.
- **Gramáticas** (`domain/languages.py`, `domain/grammar_fetch.py`):
  `parser_errors` + `warning` en el índice; si el descargador nativo rechaza la
  CA de un proxy, se reintenta con TLS de Python, sha256 verificado. Nueva
  dependencia `zstandard` (< 3.14).

### Unreleased — la UI sale del repo: `livespec ui` sobre un registro de usuario

**HEAD:** rama `worktree-agent-a0dd096c9921cbe35` (un commit sobre `9bc9043`,
sin push; se mergea junto a los cambios paralelos de slugs y del extractor TS).
**Tools:** 49 (34 core + 12 Spec + 3 docs) — bajan `export_explorer` y
`export_flow_explorer`. **Migración:** sin cambios. **Tests:** 911 → 892
(salen 41 casos: 6 archivos de tests del explorer + 3 del Flow host en
`test_payload_ergonomics.py`; entran `tests/test_ui.py`, 21 casos, y 1 de pin
del comando en `test_plugin_pin_sync.py`).

Pedido del owner: sacar la UI tal como estaba (bundles HTML/JS escritos dentro
del repo del usuario, que ensucian el código, pesan y hay que mantener) y
reemplazarla por un comando `ui` que levante, desde la base de datos, UNA UI
navegable de TODOS los proyectos indexados, segmentada por proyecto o por
grupo. Hard cut como en `[0.20.0]`: se fueron `tools/explorer.py`,
`tools/flow_explorer.py`, el paquete `explorer/` (asgi, fastapi, install,
autowire, playground), `templates/fastapi/`, los subcomandos `explorer` y
`fastapi`, `index_project(explorer=)` con su refresco/autodetect FastAPI, la
tabla `[explorer]` de `.livespec.toml` (ahora se ignora) y el desbloqueo del
plugin docs por bundle en disco. Lo nuevo: `registry.py` (registro en
`$LIVESPEC_HOME` → `$XDG_DATA_HOME/livespec` → `~/.livespec`, que escriben
`index_project` y `livespec index`, con estado `missing_db` en vez de poda
silenciosa), `storage/readonly.py` (`mode=ro` + `query_only`, e `immutable=1`
cuando no hay `-wal`, para no crear ni los archivos `-shm`/`-wal`), y `ui/`
(`data.py` llama in-process a `compute_coverage(record=False)`,
`compute_spec_test_coverage`, `compute_endpoints`; `server.py` stdlib con
guarda de `Host` y header para el único POST, "Forget"; `static/` HTML/CSS/JS
sin build). Slash command `/livespec-ui`. Docs: README, CHANGELOG, ROADMAP
(addendum), SKILL, AGENT_PLAYBOOK (docs + templates), CROSS_REPO, plugin
README, CLAUDE.md; spec propia `openspec/specs/ui/spec.md` + links en
`livespec-spec-links.json`.

Corrido de verdad: dos repos de prueba en un `group_db` + `/home/user/mecha`;
`livespec ui --port 8765`, 246 requests a todas las páginas/JSON, cero
archivos creados o modificados en los repos (snapshot antes/después);
screenshots con Playwright/Chromium en claro y oscuro. Pendiente: el README
usa una captura con rutas de scratchpad (retomarla sobre un demo limpio), y
`find_endpoints` en un proyecto Fresh lista helpers de islands — es el
comportamiento de `compute_endpoints`, no de la UI.

### Unreleased — bootstrap del índice serializado entre procesos

**HEAD:** `main` en `18db546`. **Tools:** 51, sin cambios. **Migración:** v23,
sin cambios. **Tests nuevos:** `tests/test_concurrent_bootstrap.py` (3 casos).

Llegó de cauce: una tarea falló con `database is locked`. Dos procesos que
abren el mismo índice a la vez (un `livespec index` lanzado por un hook de
sesión al lado de otro, o dos servidores MCP sobre un índice de grupo)
competían en `connect()`: el cambio a WAL y la creación del esquema podían ser
rechazados al instante con "locked" — el `busy_timeout` no cubre ese caso y
además se fijaba después del cambio a WAL — y ambos podían correr la misma
migración (`UNIQUE constraint failed: schema_migrations.version`). Seis
procesos abriendo un índice nuevo fallaban en 9 de 10 rondas.

Ahora `busy_timeout` va primero y el bootstrap corre bajo un lock exclusivo en
`<db>.lock` (`fcntl`; donde no existe, quedan los reintentos ante "locked").
Y `livespec index` ya no responde a un índice ocupado con "Delete
<repo>/.mcp-docs/docs.db": un lock significa que otro proceso está escribiendo
un índice sano; el mensaje ahora dice que se reintente, no que se borre.

Suite local: 796 passed / 111 failed — los 111 son los mismos que sin el cambio, tests de
tree-sitter que en un sandbox sin red no pueden bajar las gramáticas (ver la
nota de la sección siguiente).

### Unreleased — auditoría post-Graphify, 7 tandas

**HEAD:** `main` en `c0e89f0` (merge del PR #20, 10 commits).
**Tools:** 51 (34 core + 12 Spec + 5 docs) — sin cambios, nada nuevo se
expuso. **Migración:** v23 (`external_ingest`). **Tests nuevos:** 8 archivos,
~95 casos. **Suite en CI: 908 passed / 0 failed** en 3.10, 3.11, 3.12 y 3.13.

Nota sobre el conteo local: en un sandbox sin red la suite da 111 rojos, y
esos 111 SON el hallazgo de P0 — tests de tree-sitter que no pueden bajar las
gramáticas. CI ahora las prefetchea en un paso explícito, así que el número
real es 908 en verde. Si te aparece 111 rojos, corré `livespec grammars`.

Auditoría pedida sobre la integración con Graphify que se acababa de landear.
Encontró siete cosas; la más grave no era de Graphify.

**P0 — local-first era falso, y en silencio.** `tree-sitter-language-pack` 1.x
dejó de traer las gramáticas en el wheel y las descarga en el primer uso.
`_ts_extract` se tragaba la falla, el indexer persistía el archivo con cero
símbolos Y avanzaba el content_hash, así que no se reintentaba nunca. Un solo
index offline convertía un repo políglota en Python-only de forma permanente y
`find_dead_code` reportaba cada símbolo TS como muerto. Medido acá: 21 archivos
en 7 lenguajes. Ahora hay `GrammarUnavailableError`, el archivo no se persiste
(y por eso se reintenta solo), `index_project` reporta `languages_failed`, y
`livespec grammars [--check]` hace el prefetch. Es también la causa de los 111
tests rojos en sandboxes sin red.

**P1 — el vocabulario de relaciones se clasificó grepeando la fuente de
graphifyy 0.9.55**, no su README. Faltaban `implements`/`extends`/
`specializes`/`embeds` (herencia en Java, C#, Lisp, Go), y sobraba el riesgo de
`defines`/`exports`, que son `archivo -> símbolo` y habrían vuelto inmatable a
todo símbolo de esos lenguajes — la misma trampa que `method`. `returns` NO
entró: no es una relación emitida. `AMBIGUOUS` es ahora un techo, no un
default. Y la deriva se reporta sola (`unknown_relations`).

**P2 — `who_calls(AppState)` pasó de 2 a 40 tras una ingesta, y 38 eran
anotaciones de tipo.** El default ahora cuenta sólo aristas de invocación
(no-op sin ingesta), lo excluido se nombra en `excluded_by_edge_type`, y
profundidad 1 lleva `edge_type` + `via_external_edge`. El bloque
`external_edges` sale de nueve tools, no de cuatro, y su chequeo pasó de 0.59
ms a 0.0053 ms (dos sondas de rango en vez de un scan completo).

**P3 — la ingesta tenía amnesia.** Migración 23 registra de qué grafo salió,
con qué hash y cuándo. La frescura (`edges_lost` / `graph_changed` /
`graph_missing`) ahora se responde en cualquier momento, no sólo durante la
corrida que la causó. Más cache de grafos parseados (1091 → 672 ms),
`[graph] auto_ingest` y el lock que faltaba.

**P4 — ingesta cross-repo sobre `group_db`.** Un grafo fusionado
(`graphify merge-graphs`) más un group DB es el único lugar donde livespec
puede sostener los dos extremos de una dependencia cross-repo que no es HTTP.
Carril nuevo `cross_repo_callers` / `cross_repo_callees` por SQL directo,
porque el GraphView es por proyecto.

**P5 — layering.** Los helpers de grafo externo bajaron a
`domain/external_source.py`; `indexing.py` ya no importa de `analysis.py` y
`specs.py` perdió su copia privada de cuarenta líneas.
`tests/test_layering.py` lo sostiene.

**P6 — seis tools core no estaban en ningún manual de agente**, incluidas las
dos alrededor de las que giraron los últimos releases.
`tests/test_agent_docs_sync.py` falla si vuelve a pasar.

**P7 — CI y docs.** `ruff format --check` y `uv lock --check` en CI, matriz con
3.13, prefetch explícito de gramáticas, y esta sección. El reformateo va en su
propio commit (`34d3d5f`, 137 archivos, cero cambios de comportamiento).

**Un bug que sólo CI podía ver** (`67f3eba`): `monkeypatch.undo()` revertía
TODOS los parches del fixture, incluido el autouse de conftest que liga las
llamadas de tool al workspace del test, así que la segunda llamada volvía como
error de "workspace requerido". Localmente el `pytest.skip` por falta de
gramática lo tapaba. Regla: un test que se saltea es un test que no se revisa —
si hace falta un skip, escribí también un hermano que verifique el mismo
mecanismo sin la dependencia que lo saltea.

**Sigue abierto:** PR #18 (draft, superado por #19) con el carril
`external_callers` y `scripts/dogfood_caller_gap.py`; los ~111 tests que sólo
pasan con gramáticas descargables siguen rojos en un sandbox sin red (conftest
tiene `requires_grammar()` para marcarlos, aplicado a tres por ahora); y la
capa de documentación de Graphify (`rationale_for` + nodos de prosa) sigue
diferida.

### Unreleased previo — ingerir aristas de Graphify (no solo corroborar)

**HEAD:** rama `claude/livespec-graphify-integration-fy5ybs` sobre `a6e57d7`.
**Tools:** 51 (34 core + 12 Spec + 5 docs). **Migración:** v22
(`symbol_edge.origin`). **Tests nuevos:** `tests/test_external_ingest.py`
(18 casos).

v0.32 solo **consumía** el grafo: `find_dead_code` / `find_orphan_tests`
descartaban candidatos y no se escribía nada. Era a propósito la forma más
débil de consumo, y dejaba sin hacer la mitad que importa — `who_calls`,
`analyze_impact`, "qué se rompe si cambio esto" leen `symbol_edge`, que la
corroboración nunca toca. Una clase base viva solo por `extends`, o un tipo
usado solo en anotación de parámetro, seguía reportando cero callers por más
grafos que hubiera en el disco.

**`ingest_external_graph(graph_path=None, dry_run=True, remove=False,
relations=None)`** escribe esas aristas. Medido sobre este repo contra una
corrida code-only de Graphify de su propio árbol (3564 nodos, 6089 aristas,
`input_tokens: 0`):

    1394 de 1593 símbolos livespec matchearon un nodo   (1 ambiguo)
    1250 aristas `calls` externas que livespec YA tenía  (95% de acuerdo)
     165 aristas que livespec NO tenía
         63 calls · 2 indirect_call · 83 uses · 17 references

`who_calls(ExternalNode)` pasó de **1 caller a 5**: los cuatro métodos que lo
toman como anotación de tipo. livespec no modela uso en posición de tipo.

**La pregunta de provenance, respondida.** `weight` no podía cargarla — es una
escalera de confianza de resolución que `min_weight` filtra, una arista
livespec puede tener cualquier valor ahí, y `UNIQUE(src, dst, edge_type)`
significa que una arista externa puede caer sobre una fila nuestra. Columna
nueva `symbol_edge.origin` (`DEFAULT 'livespec'`, migración 22). No es el
sistema de confianza paralelo que `docs/COMPETITIVE_GRAPHIFY.md` se negó a
construir: la confianza sigue en `weight`; `origin` dice *de quién es la
afirmación*. `_resolve_refs` recupera la fila a `'livespec'` en su `ON
CONFLICT` existente, así que una etiqueta externa nunca sobrevive a nuestra
propia extracción de la misma arista.

**Los tres límites.** (1) La tabla de símbolos sigue siendo nuestra, absoluto:
se ingiere una arista solo si *ambos* extremos ya resuelven a símbolos
livespec. (2) Reversible e idempotente: cada apply borra primero sus propias
filas, `remove=True` las saca todas. (3) Las aristas ingeridas son aristas
comunes después — ése es el punto — y las tools lo **dicen**
(`via_external_edge` en profundidad 1, bloque `external_edges`).

**Las relaciones de import quedan apagadas, y la medición explica por qué.**
La corroboración acepta `imports` como evidencia, correctamente (68 de los 133
descartes del sweep de 13 repos). La ingesta no puede heredarlo: `who_calls` no
distingue edge types, así que una fila `imports` haría que los importadores se
reporten como callers. Y la medición liquida el trade a costo cero: ingerir
**las nueve** relaciones sobre este repo agrega exactamente las mismas **165**
aristas — Graphify cuelga los imports de sus nodos por archivo, y un nodo de
archivo nunca matchea un símbolo livespec.

**Ventana de staleness.** Un re-extract borra los símbolos de cada archivo
cambiado y el cascade FK se lleva sus aristas ingeridas. `index_project`
muestrea el conteo *antes* de la corrida y reporta las dos mitades
(`external_edges_stale`): contar solo después no reportaría nada justo para
las filas que la corrida destruyó.

**El bug que sólo aparece en una DB vieja.** La primera versión ponía `CREATE
INDEX ... ON symbol_edge(origin)` en `schema.sql`. Ese archivo corre *antes* de
las migraciones en cada `connect()`, y `CREATE TABLE IF NOT EXISTS` es no-op
sobre una DB que ya tiene la tabla: reventaba con `no such column: origin` en
la base de **todo** usuario existente, antes de que la migración que agrega la
columna pudiera correr. CI pasó igual porque todos los tests construyen DBs
frescas. Se encontró construyendo una DB con el código de `main` y abriéndola
con el nuevo. El índice ahora vive en la migración, y hay dos tests de
regresión — la ruta de upgrade, y un guard general de que `schema.sql` nunca
indexa una columna que agrega una migración. Regla para el futuro: **un índice
sobre una columna que agrega una migración va en la migración.**

**Sigue diferido:** la capa de documentación (316 aristas `rationale_for` +
409 nodos de prosa). Sigue siendo lo más cercano que Graphify tiene a nuestro
wedge Spec↔código y la única pieza que necesitaría un LLM.

### v0.32.0 — baseline de deuda + 22 tools que no tenían descripción

**Baseline (§8 del plan CodeLayer).** Lo que se congela es una *violación*, no
un símbolo. Congelar símbolos fue el primer intento y dejaba muda la situación
principal: después de capturar, escribir una copia nueva de `format_currency`
no reportaba nada porque el símbolo duplicado estaba congelado. Un test lo
destapó. Ahora: dos o más cuerpos que ya compartían forma al capturar son deuda
aceptada; un símbolo único no es violación, así que una copia posterior sí
reporta. La regla del boy scout es la única forma en que la deuda congelada
vuelve a hablar, y viene apagada.

**El hallazgo que no buscaba.** 22 de 48 tools no tenían descripción en
`tools/list` — `find_symbol`, `search`, `quick_orient`, `create_spec`,
`list_specs` entre ellas. Un literal triple-comillas seguido de
`+ WORKSPACE_DOCSTRING_NOTE` no es un docstring: Python solo trata un literal
pelado como tal, así que `__doc__` quedaba en `None`. El patrón se lee bien, y
por eso sobrevivió. Decorador `_workspace_note` + un test que falla si vuelve a
pasar.

50 tools MCP (33 core). 76 tests entre los cuatro archivos nuevos.

### v0.32.0 — `search_similar` + huellas cacheadas

Nivel 0 (hash de AST normalizado) y nivel 1 (winnowing de k-gramas) delante de
un write. El nivel 2 (embedding semántico) queda deliberadamente afuera: cuesta
segundos, y segundos delante de un write es una función que se desactiva.

Dos cosas que salieron de correrlo contra este repo y no de leerlo:

1. **764 ms sobre 1443 símbolos.** Calcular huellas on-demand corta de disco
   cada cuerpo del repo en cada llamada. No es una función lenta: es una que
   nadie deja prendida. Migración 21 (`symbol_fingerprint`) la cachea por
   `body_hash` → **19 ms**. Clave por hash de cuerpo y no por id de símbolo:
   sobrevive rename, move y reindex; un cuerpo que cambió simplemente no
   acierta, y esa es toda la invalidación.

2. **El primer intento no encontró nada** y el algoritmo estaba perfecto (hash
   idéntico, similitud 1.0 al compararlo a mano). El corpus era el problema: el
   archivo era nuevo y no estaba indexado. Confirma que el chequeo de índice
   viejo en SessionStart (§6.5 del plan de CodeLayer) no es paranoia.

28 tests. 48 tools MCP.

### v0.32.0 — `read_unit`: la clausura de contrato

La tool que faltaba para que el índice sirva a un agente, no solo a un reporte.
`read_unit(qname, depth=1, token_budget=2000)` devuelve cuerpo + firmas de
callees + definiciones de los tipos de esas firmas + lo que lanza + tests que
lo cubren. `resolve_location(path, line)` es la inversa, para stack traces.

Medido sobre este repo, 20 símbolos por orden alfabético (muestra reproducible;
el spike previo ordenaba por fan-out y cambiaba entre corridas):

    tokens   mediana 469   p90 721   max 1559
    bajo el presupuesto de 2k:  20/20
    tipos DEL PROYECTO resueltos: 100%   gaps reales: ninguno

Dos decisiones que costaron una medición equivocada antes de encontrarlas:

1. **`external_types` va separado de `unresolved_types`.** Mezclados, la
   métrica daba 23% cuando cada miss era un import de terceros (`DiGraph`,
   `Table`, `Response`). La separación se hace mirando las líneas de import de
   los archivos involucrados, no agrandando una lista de nombres conocidos.
2. **El presupuesto se aplica AL FINAL.** La primera versión recortaba callees
   antes de resolver tipos, o sea medía una clausura que todavía no existía: el
   payload podía quedar muy por encima del presupuesto reportando
   `degraded: False`.

Un bug de render salió de leer la salida, no de aserciones sobre el dict:
`gateway.authorizeauthorize(...)` y `billing.DeclinedErrorclass DeclinedError`
— el índice guarda firmas en la forma que produjo cada extractor y concatenar
el qualified_name encima duplicaba el nombre.

19 tests nuevos en `tests/test_contract_closure.py`. 47 tools MCP (eran 45).

### v0.32.0 — alias de tipo como símbolos

`kind='type_alias'`. Una firma está escrita en un vocabulario que el índice no
tenía: de los tipos nombrados en 20 clausuras reales, **45 de 79 no resolvían**,
casi todos `Annotated[...]` de `tool_params.py` / `workspace_param.py`
(`Workspace` x7, `Limit`, `QName`, `MaxDepth`, `SummaryOnly`, `SymbolQuery`).

Regla angosta a propósito: nivel de módulo, CapWords, ligado a expresión de
tipo. Constantes fuera — el radio de impacto real es dead code. 11 alias en este
repo, cero tests cambiados (111 failed / 605 passed antes y después; las 111 son
el download de parsers bloqueado por el proxy).
### v0.32.0 — el resolver dejó de abanicar sobre homónimos

**501 de 2523 aristas `calls` (20%) eran ruido**: el mismo nombre corto resuelto
contra cada definición homónima. Tres reglas nuevas lo bajan a **95 de 2112 (4%)**.

1. **Scope léxico** (0.8) — la regla de mismo-archivo no sirve cuando los doce
   `text` están en un solo archivo, cada uno dentro de un padre distinto. Se
   recorre la cadena de ámbitos del llamador de adentro hacia afuera.
2. **Parámetro del llamador** (sin arista) — `f(..., text)` llamando `text(n)`
   llama a lo que le pasaron, no al closure homónimo de otra función.
3. **Import externo** (sin arista) — `os.walk` llega como `walk`; el
   `scope_module='os'` es la prueba de que ningún `walk` propio es el destino.
   Solo cuando el scope no es de ningún módulo del proyecto.

Callees de `indexer._iter_files`: **15 → 4**, y esos 4 son los reales.

Suite: 615 passed con el cambio, 605 sin él — los 10 de diferencia son los tests
nuevos, cero regresión. Las 111 fallas de este entorno siguen siendo el download
de parsers de tree-sitter-language-pack bloqueado por el proxy TLS del sandbox.


**HEAD: `v0.32.0`, taggeado y liberado 2026-08-17.**
Pin PyPI / plugin / `uvx livespec@0.32.0`.

### v0.32.0 — `_py_signature` conserva las anotaciones

`_py_signature` construía la firma solo con `arg.arg` y nunca leía
`node.returns`. Cada símbolo Python del índice guardaba una firma sin tipos
(`_cmd_index(path, force)`); las anotaciones estaban en el AST y se
descartaban. Medido sobre este repo: **0/1332 → 812/1332 (61%)** de firmas
Python con tipo, el resto es fuente genuinamente sin anotar.

Importa porque la firma es lo único que ve un consumidor que **no** abre el
archivo — `get_spec_implementation`, el payload de símbolos del Explorer, y
cualquier agente leyendo un símbolo sin su fuente.

De paso: separadores `/` y `*`, `*args`/`**kwargs` con anotación, y defaults
marcados como `x=...` en vez de volcar la expresión al store. El offset de
defaults se calcula contra `posonlyargs + args` juntos — hacerlo solo contra
`args` corre todos los defaults un lugar en cualquier función con `/`.

`signature_hash` cambia, así que el primer índice tras actualizar reporta
drift una vez sobre los símbolos Python anotados y se estabiliza al siguiente.

**Verificación en este entorno:** la suite queda igual con y sin el cambio
(111 failed / 605 passed, y 23/66 en el subconjunto `-k
"python or extract or index or signature or drift"`). Las 111 fallas son
ambientales, no de `main`: `tree-sitter-language-pack` 1.6.2 descarga los
parsers en runtime desde GitHub releases y el proxy TLS del sandbox lo rechaza
(`invalid peer certificate: UnknownIssuer`), así que todo test de lenguaje
no-Python falla aquí. El cambio es Python-puro (`ast`), de modo que su radio
de impacto cae entero dentro de lo que sí se puede verificar en este entorno.

### v0.32.0 — consumir Graphify en vez de solo coexistir

`find_dead_code(corroborate_with=<graph.json>)` lee un grafo de Graphify como
evidencia corroborante. **No revierte** la decisión de julio de no portar sus
features — es su forma más fuerte: importar es cómo obtenés aristas de herencia
y alcance de 36 lenguajes sin construir ninguna de las dos.

Verificado contra un `graph.json` real (no contra la doc): es node-link de
NetworkX, `source_file` es relativo al repo (mismo shape que `file.path`) y
`source_location` es `"L53"`, así que el match por posición es directo. Un
corpus solo-código **no gasta LLM ni API key** — extracción sobre `src/` dio
`input_tokens: 0` y todas las aristas `_origin: "ast"`.

**Evidencia dura:** sobre un composer TS real, 46 candidatos a dead → **27**.
De los 19 descartados verifiqué 3 a mano y los 3 eran fallos genuinos de
livespec: una llamada cross-file que el resolver perdió, una clase base viva
solo por `extends` (no modelamos herencia), y una interface usada solo como
anotación de tipo. Los dos tools coincidieron en 385/434 aristas `calls` (89%),
lo que valida a ambos; livespec sigue encontrando más en total (2481 vs 1855).

Límites que se sostienen: la corroboración **nunca agrega símbolos ni aristas**
(el call graph sigue siendo nuestro, el archivo externo solo quita candidatos);
`contains`/`rationale_for` no cuentan como evidencia; archivo faltante, JSON
ilegible o grafo de otro repo devuelven `mcp_error` en vez de un "0 descartados"
que se leería como visto bueno; y cualquier arista sin `_origin: ast` levanta un
`warning` para que la promesa zero-LLM no se erosione en silencio.

**Segunda pieza (comunidades → propuestas de Spec).**
`propose_specs_from_codebase(community_graph=…)` agrupa por comunidad detectada
en vez de por prefijo de qname. El prefijo sigue el layout de carpetas, no la
capacidad: una feature partida entre `services/` y `routes/` se lee como dos.
Sobre el mismo servicio TS consolidó **20 propuestas en 12** (177 de 189
símbolos agrupados por comunidad). Solo se consume la *membresía* (Leiden,
determinista), nunca las etiquetas LLM de Graphify — los títulos se derivan de
los símbolos. Y los spec_id nunca se siembran del número de comunidad: los ids
de Leiden dependen de la corrida, así que `community-4-checkout` se volvería
`community-7-checkout` en el próximo build. Ese bug lo cazó un test.

**Tercera pieza (tests huérfanos) + el hallazgo negativo que importa.**
`find_orphan_tests(corroborate_with=…)` hace la pregunta espejo: no "¿algo
referencia esto?" sino "¿esto alcanza algo fuera de los tests?". Sobre un
servicio Java: 17 huérfanos → **9** (JUnit `setUp` haciendo
`new RepositoryImpl()`, verificado a mano). Sobre livespec mismo: 26 → **26**,
cero. El harness in-process `Client(mcp)` despacha por nombre string y es un
punto ciego que **ambos** extractores comparten.

Esa es la lección general de toda esta línea de trabajo y conviene no
olvidarla: **la corroboración solo ayuda donde los puntos ciegos difieren.** No
es que Graphify sea más exhaustivo — livespec encuentra más aristas en total —
es que falla distinto. Donde fallan igual (dispatch dinámico, harnesses por
string, reflection) no se recupera nada, y el payload reporta cero en vez de
fingir.

**Cuarta pieza (descubribilidad).** Todo lo anterior era inalcanzable en la
práctica: ningún agente va a pasar `corroborate_with` para un archivo que no
sabe que existe — el mismo fallo de descubrimiento que motivó
`get_cross_repo_guide` en 0.31.3. Nueva tabla `[graph] external` en
`.livespec.toml`, y un grafo en la ruta por defecto de Graphify se **anuncia**
en el payload (`corroboration_available`) pero **nunca se consume solo**: un
índice que cambia sus respuestas porque apareció un archivo en disco sería peor
que uno al que hay que pedírselo. Precedencia: argumento explícito → config →
solo hint.

**Quinta pieza (barrido de 14 repos) — y el bug que encontró.** La afirmación
"la corroboración ayuda" se apoyaba en 2 repos verificados a mano. El barrido
(`scripts/dogfood_corroboration.py`, rutas por env y repos etiquetados
posicionalmente) la convirtió en número: `find_dead_code` **382 → 264** (ayudó
en 11 de 13, mediana 50%); `find_orphan_tests` **273 → 260** (ayudó en 3 de 7).
O sea: corroborar dead code sirve ampliamente, corroborar tests huérfanos
sirve poco.

Y la primera corrida decía 382 → 167 (56%), con `method` como la relación de
evidencia más grande (98 de 223 descartes). **Estaba mal.** Graphify emite
`method` como `Clase -> .metodo()`: mismo archivo, desde la clase que lo
declara, y lo tiene todo método. Es contención, igual que `contains`, y
contarlo como evidencia volvía inmatable a todo método de toda clase. Pasarlo a
`STRUCTURAL_RELATIONS` cortó el beneficio medido casi a la mitad. **Dos repos
verificados a mano no lo revelaron; trece sí.** Hay test de regresión
(`test_method_is_structural_not_evidence`) y los números publicados quedaron
corregidos en README, CHANGELOG y COMPETITIVE_GRAPHIFY.

**Sexta pieza (auditoría de las relaciones restantes).** Tras corregir
`method`, `imports` (68) e `indirect_call` (49) pasaron a dominar el número
publicado, así que los audité con la misma sospecha. Los dos son legítimos:
`imports` es archivo→símbolo importado (cross-file real) e `indirect_call` es
referencia a nivel módulo, que es justo lo que livespec cubre con
`_module_level_referenced_names`. Pero apareció otra cosa: **los nodos-archivo
de Graphify viven en `L1`, igual que los símbolos de módulo de livespec**, y
como `by_position` guarda el primero que ve, el archivo podía quedarse con el
slot y prestarle sus aristas `imports_from` a lo que se consultara. Ahora un
match posicional solo se acepta de un nodo callable o cuyo label sea el nombre
buscado.

**Alcance honesto: esto NO movió las cifras publicadas** (382 → 264 antes y
después). Los filtros propios de livespec dejan los símbolos de módulo fuera
de los candidatos a dead, así que la colisión estaba enmascarada — 28 de 44
rescates *crudos* en un repo, 0 después de los filtros del tool. Es un fix de
correctitud en la capa de matching, no un número recuperado. Vale distinguirlo
del caso `method`, que sí infló el resultado.

Diferido a propósito: ingerir aristas en `symbol_edge` (medido: **133** aristas
que livespec no tiene en su propio repo) y la capa documental (**316** aristas
`rationale_for` + **409** nodos de prosa) — esta última es lo más parecido que
Graphify tiene a nuestro wedge Spec↔código, y la única pieza que necesitaría un
LLM. Ambas requieren resolver la pregunta de provenance de forma deliberada.

### v0.32.0 (2026-08-11) — ergonomía de payloads (dogfood polyrepo)

Batch salido de usar livespec como agente sobre un grupo polyrepo real (13
repos en un `group_db` + varios sueltos). Cuatro hallazgos, ninguno en el
motor: viven en la capa de payload y en los docs. Tests 672 → **688**
(`tests/test_payload_ergonomics.py`, `tests/test_tool_count_sync.py`).

1. **`find_dead_code` no decía qué filtros produjeron el número.** Dos
   corridas legítimas sobre el mismo repo daban 6 y 24 sin nada en el payload
   que dijera cuál era cuál; la explicación `not_swept` que ya existía sólo
   disparaba con count exactamente 0. Nuevo `filtered_out` (+
   `filtered_out_hint`) atribuye cada descarte al flag que lo incluiría, con
   contadores y sin listas de nombres, así que también viaja en
   `summary_only` — que es el modo donde la pregunta se hace. Validado: el
   mismo repo pasa de 6 a 24 con `include_tests=True`, y ahora el payload lo
   dice solo.
2. **El replay automático de `links_seed` era ruido.** Emitía una fila por
   mapping en cada `index_project`, así que un repo en estado estable
   devolvía decenas de filas diciendo "no-op". Ahora elide las no-op y
   reporta `results_omitted`; los contadores no cambian y el tool explícito
   `bulk_link_spec_symbols` sigue itemizando todo (el caller eligió esos
   mappings).
3. **El host del Flow Explorer se saltaba repos cuyo bundle era posterior al
   export.** `local_explorer` en `data.json` graba el estado del disco al
   momento del export y el host lo trataba como única verdad: un repo cuyo
   Spec Explorer se generó después quedaba sin montar y su
   `/repos/<name>/explorer/` daba 404. Ahora el disco es la autoridad, con
   fallback derivado del root del proyecto; un repo sin bundle real sigue sin
   montarse.

4. **Los conteos de tools que anuncian los docs estaban viejos, y nada lo
   chequeaba.** `get_cross_repo_guide` entró en 0.31.3 como 28º tool core y
   todos los docs que abren con un número seguían diciendo 27 core / 44 total
   — incluido un ítem del beta-checklist titulado *"everywhere that counts
   tools"*. `scan_annotation_verbs` estaba registrado y no figuraba en la
   lista del README. Corregido a **45 total (28 core + 12 Spec + 5 docs)** en
   README, `CLAUDE.md`, `docs/BETA_CHECKLIST.md` y `docs/AGENT_QUICKSTART.md`,
   y nuevo `tests/test_tool_count_sync.py` que assertea los conteos contra el
   registry vivo + que todo tool core aparezca en el README. El próximo tool
   que se agregue rompe la suite en vez de driftear. (El test encontró el
   segundo faltante solo.)
5. **El CI estaba en rojo desde el 2026-08-07 y nadie lo había notado.** No
   eran los tests: el job `ruff + package build` fallaba con dos `RUF001`
   que entraron en `d46616e` (0.31.2) — un guion largo en un comentario CSS
   y una comilla tipográfica en copy HTML del Flow Explorer, ambos texto
   generado. O sea que nada entre 0.31.2 y 0.32.0 aterrizó con pipeline
   verde. **Ojo:** el `commit-guard` local no corre ruff, así que un commit
   puede pasar el hook y romper el CI igual — correr `ruff check src tests`
   a mano antes de pushear.

### v0.31.3 (2026-08-07)

Tool `get_cross_repo_guide` + resource `project://cross-repo` so hosts that
cache a stale `resources/list` still discover polyrepo/`xrepo-*` Specs.
(0.31.2 added the guide/resources; some clients never listed them.)

### v0.31.2 (2026-08-07)

Cross-repo Spec discovery (`cross_repo_workflow`, `guide://cross-repo`,
`project://group`) + Flow Explorer Mermaid/embed fixes.

### Nota (2026-08-04) — historial reescrito

Los ejemplos de la presentación y de este HANDOFF usan **nombres de repo
genéricos** (`api-composer-a`…`sm-composer-m`); las métricas son las
reales del barrido. Al normalizarlos se reescribió todo el historial, así
que **cambiaron todos los SHAs** y los tags quedaron re-apuntados: un
clon viejo necesita re-clonar o `git fetch --all && git reset --hard
origin/main`. Mantener los nombres genéricos en cualquier ejemplo nuevo.

- **v0.31.0 quedó yanked en PyPI**: el sdist empaquetaba notas internas de
  sesión y el deck de la charla, no solo código de usuario.
  `[tool.hatch.build.targets.sdist].exclude` ahora las excluye por nombre;
  `tests/test_plugin_pin_sync.py` fuerza que el pin del plugin siga a
  `pyproject.toml`. Reinstalar desde **0.31.3** (o al menos 0.31.1+).

Qué landeó en 0.31.0 (además del hard-cut OpenSpec ya en `main`):

- **`find_endpoints` default = HTTP-ish.** Spring DI (`@Bean`/`@Service`/…),
  Angular UI, Click, FastMCP y Celery salen del sweep default (opt-in con
  `framework=`). Go: `scan_go_routes` (gin/echo/chi/`HandleFunc`). Next.js
  ya no confunde `src/app/pages/` (Angular) ni `error.component.ts` con
  magic files.
- **`find_dead_code` excluye tests por defecto** (`src/test/`, `*.test.ts`,
  …); `include_tests=True` para verlos. En el group demo: TransportSvc 77→4,
  flight-search-g 52→1, SPA default endpoints 167→~1 (angular=143).
- **Presentación** alineada (audiencia devs, arquetipos SA, léxico).
- **Hard-cut `SPEC-NNN`** (ya en `c237fd1`): solo slugs OpenSpec; validate
  estricto; mint/`fmt=livespec`/import nativo fuera.

Retest post-fix: 13/13 group tools green + cross-repo Composer→HotelSvc hop OK
(`user-livespec` local). El marketplace pin viejo `0.30.1` seguía
reportando TransportSvc dead=77 hasta este tag.

**P0 plugin checklist (2026-08-03):** install `livespec@rixmerz` 0.31 ✓;
Skill+onboard+subagent en cache ✓; cold-open `index→overview→list_specs`
✓ (13 Specs); `workspace` omit/empty → `mcp_error` ✓; gate vacío = 27
core / con Specs o `LIVESPEC_PLUGINS=all` = 44 ✓; mutation smoke
`create_spec`+`link_spec_symbol`+`export_openspec` ✓; dogfood dead=1;
`/livespec-onboard` vía comando Cursor ✓.
**P0.8–10:** `git_diff_impact(HEAD~5..HEAD)` OK (no shallow fail) —
release `222c042..83cadfe` → 20 files / 252 symbols / 160 callers /
11 Specs / 32 suggested tests; docs-only HEAD~1 → 0 symbols + hint
honesto. `analyze_impact(mcp_error)` → 40 callers / 6 Specs;
`analyze_impact(file=analysis.py)` → 72 callers / 7 Specs.
`find_legacy_flows` en hub Composer group_db → legacy_server=2,
orphan_client=36, hint “Confirm with traffic… confidence=low” ✓
(candidatos ≠ borrar).

Pendiente post-P0: P1 14–20, P2 Explorer/hop inverso, slides CTA/screenshot.

**P1 validation (2026-08-03):**
- **14 orphan SPA:** count=222; caveat del tool nombra FP por indirección.
  Sample `app.routes.spec.ts`: TestBed + mocks + `it(` — helpers
  `loadRoutes`/`buildRoute` salen como `no_outgoing_calls` (helpers de
  spec, no “suite muerta”). Además 33/95 test files sin símbolo
  (Jest/vitest anónimo) → hint honesto.
- **15 who_calls Go/Rust/Ruby:** fixtures `Helper`/`helper` → 2 callers
  c/u (`TopLevelOne` + `Greet`/`greet`). Resolución scoped OK.
- **16 frameworks:** Express insurance default=5; Spring TransportSvc=13;
  Angular SPA default=1 / `framework=angular`=143; sandbox
  FastAPI=1 + Hono=1 (default=2). (`framework=next` inválido —
  usar `nextjs`.)
- **17** `search(mcp_error)` count=5; `grep(include_tests)` count=5
  `scope_fresh=true`.
- **18** `propose_specs` → 2 proposals (skipped_covered=11);
  `scan_annotation_verbs` → `@rf` did_you_mean=`@spec`;
  `bulk_link` bad id → failed shaped.
- **19** import nativo `## SPEC-NNN` → error migrate; `fmt=livespec`
  → invalid + did_you_mean openspec/auto; árbol OpenSpec → created=1.
- **20** pagination dead `limit=3`: next_cursor=3, páginas disjuntas;
  count exacto 540 (con tests).
- **P2.24 hop inverso:** `who_calls(getHotelList)` en HotelSvc →
  `route_callers` = `listByChunk` + `listByChunkSupplierA` (Composer) ✓

**P2 validation (2026-08-03):**
- **21 Flow Explorer:** `export_flow_explorer` OK — 13 projects, 110
  endpoints, 165 route_ref; HTML menciona hop Composer→HotelSvc (`listByChunk` /
  `getHotelList`); `bridge_note` = HTTP hops resolved.
- **22 Spec Explorer:** `export_explorer` + `index_project(explorer=True)`;
  `livespec explorer serve .` → HTTP 200 `/explorer/`, `/data.json`,
  `/specs`, `/playground/status` (playground readonly).
- **23 SA faltante:** orphan_client=36; samples `/airlines`, `/send-fare`,
  Third-party SPA paths → `no_indexed_server_hop` confidence=low; hint pide
  APM. Narrativa “orphan ≠ basura” sostenida.
- **25 spot:** solo-own livespec (13 Specs linked, dead=1) + vise
  (dead=10, 0 Specs). **solo-demo:** clones no están en disco — skipped.
- **27 did_you_mean:** `find_symbol(mcp_eror)` sugiere `mcp_error`;
  `who_calls` typo → error + did_you_mean; `create_spec(SPEC-999)` →
  PREFIX-NNN rejected.
- **28 perf SPA (340 files / 2330 sym):** cold `force` **7.49s**, warm
  **0.21s** (files_changed 340→0). Alineado al claim ~7s.

Checklist A (plugin) + P1 + P2 core: **cerrada** salvo solo-demo on-disk.
Talk B: slides Visual + CTA + Q&A/timing añadidas (arc → 24 antes del anexo);
screenshots Spec/Flow Explorer en `docs/assets/`.

### v0.30.0 / v0.30.1 resumen (referencia)

**Release `v0.30.0` on `main`.** Tests **639**. PyPI `livespec==0.30.1`
(Trusted Publishing via tag). Plugin pin `livespec@0.30.1` (histórico).

Highlights: Spec Explorer MCP playground (Try it / `call_tool`); product-only
orphan KPIs (`modules_non_product` vs `modules_truly_orphan`); typed Explorer
`parameters` + Cursor schema honesty (`SchemaCompat` + `param_descriptions`);
OpenSpec self-tree strict-valid; harness test-credit for verified Specs;
AGPL-3.0-only. Surface **27** core + **12** Spec + **5** docs = **44**.

**Public beta** (not 1.0): README + `docs/BETA_DOGFOOD.md` /
`docs/BETA_CHECKLIST.md`. Pin histórico `uvx livespec@0.30.1`.

**OpenSpec self-dogfood:** `validate_openspec(strict=True)` green; SPEC-013
linked; Explorer **13/13 verified**; product orphans **0**.

**Barrido beta 23 repos (31-jul, post-0.30):** re-index con `force` + las 23
tools read-only sobre 13 repos de un grupo `group_db` y 10 repos sueltos.
17 027 símbolos / 30 103 edges / **31,5 s**; 500 llamadas, 21 fallos (4,2 %).
El script y los datos viven **fuera de este repo** (workspaces privados; nunca
commitear paths ni nombres de repos de terceros).

Backlog del barrido: cerrado en 0.31.0 (call-style ids, Spring routes,
`grouped`/`group_db`). Lo que queda es extractor puro y pide re-extract:
prefijo `@RequestMapping` de clase en Spring, y símbolo propio para arrow
inline (hoy resuelve al scope contenedor).

### v0.29.0 resumen (referencia)

**Release `v0.29.0`.** Tests **627**. FTS-only (vectors out, mig v19);
`find_legacy_flows`; group_db symbol lookup; Tier-B noise; Express/Hono
default endpoints; audit IMPROVE; Skill/agent polyrepo + legacy-safety.
Docs/beta surface alignment + AGPL relicense landed in the 0.30 cut.

### v0.28.1 resumen (referencia)

**HEAD was `e02c424` / `565718f` pre-0.29.** Checklist flow-group PASS.
P0 group lookup; legacy infra filter; dead_code auto non-python; Spring hint.

### v0.23+ / OpenSpec resumen (referencia)

**Nomenclatura (authoring):** OpenSpec markdown (`openspec/specs/...` con
`### Requirement:` + `#### Scenario:`) es la **única** SSoT de autoría.
Livespec es el motor de grafo/trazabilidad debajo. El catálogo nativo
`## SPEC-NNN:` fue **hard-cut** en **0.31.0** — no hay import-compat. Ver
Skill `livespec` + `docs/AGENT_PLAYBOOK.md` §5.

**Shipped through `v0.23.0` then `v0.29.0`/`v0.30.0`/`v0.31.0`:** OpenSpec
round-trip + change lifecycle + scenario traceability; product/`livespec`
command (PyPI package `livespec`); cross-repo routes + `group_db`; FTS-only
curation; Explorer playground; OpenSpec-slug-only dialect. Pin is **0.31.1**.

<details><summary>OpenSpec batch detail (v0.22→0.23 era)</summary>

Tier 2: `RENAMED` FROM/TO, Purpose round-trip, apply warnings/`dry_run`, mig v18.
Tier 3/4: `livespec` command alias; SPEC-013 dogfooded on self.

</details>


### 3.0 Histórico (post-0.20): cross-project + SDD interop — **landed**

Stream que cerró en v0.23–v0.29 (OpenSpec + `group_db` + route edges +
`find_legacy_flows`). El texto abajo es archivo de batches; el estado vivo
está en §3 arriba y en `docs/BETA_DOGFOOD.md`.


- **Interop OpenSpec** (LANDED `27257a7`): `import_specs_from_markdown`
  auto-detecta e ingiere el formato OpenSpec (`### Requirement:` +
  `#### Scenario:`), con param `fmt` y soporte de árbol `openspec/`. Wedge: ser
  la capa de trazabilidad/grafo debajo de los tools SDD (OpenSpec/spec-kit/
  Kiro), en vez de competirles la autoría.
- **OpenSpec compat FULL — round-trip + change lifecycle (v0.22)** (branch
  `claude/openspec-compatibility-mf1igv`): de "leer OpenSpec" a "ser ciudadano
  de primera clase de un repo `openspec/`". 3 capas:
  1. **Scenarios first-class** (mig v15 `spec_scenario`): el `#### Scenario:`
     (WHEN/THEN) deja de aplastarse en `description`; `get_spec_implementation`
     devuelve `scenarios[]` + `coverage.scenario_count`, `list_specs` cuenta
     `scenario_count`.
  2. **Export** (`export_openspec`) escribe el árbol canónico
     `specs/<capability>/spec.md` (+ `changes/`, `archive/`) — cierra el
     round-trip. **Validate** (`validate_openspec`, mirror de
     `openspec validate --strict`): invariante "todo requirement ≥1 scenario".
  3. **Change lifecycle** (mig v16 `spec_change` + `spec_change_delta`):
     `sync_openspec` importa specs+changes en una llamada (lee `openspec.json`);
     `list_spec_changes`/`get_spec_change` inspeccionan; `apply_spec_change`
     funde deltas en las specs canónicas (ADDED/MODIFIED/RENAMED upsert+activa,
     REMOVED deprecia); `archive_spec_change` cierra. Config
     `[specs].openspec_dir` re-sincroniza tras cada `index_project`.
  4. **Scenario-level traceability** (mig v17 `scenario_symbol`):
     `link_scenario_symbol` liga código/tests a un `#### Scenario:` puntual;
     `get_spec_implementation` devuelve `symbols`+`verified` por scenario y
     `coverage.scenarios_verified`. `_sync_spec_scenarios` pasó a upsert
     (matchea `(spec,name)`) para que los links sobrevivan un re-import.
  - Tools 36→44 (29 core + 12 spec + 3 docs). Módulos nuevos:
     `domain/openspec_{export,validate,changes,discover}.py`;
     `test_openspec_interop.py` (16 tests). **CI verde** en py3.10/3.11/3.12 +
     ruff/build (primer run destapó un bug pre-existente py3.10:
     `datetime.UTC` es 3.11+ → `audit_coverage` nunca grababa snapshot en 3.10;
     fix `timezone.utc`). NOTA: los 62 fallos locales de tree-sitter eran del
     entorno sandbox (CI los corre limpios, 445 passed).
- **P1 grouped DB** (LANDED): `.livespec.toml [workspace] group_db` rutea varios
  roots a una DB compartida (cada uno su `project_id`); un Spec de un repo
  linkea/surface símbolos de otro repo del grupo. `st.resolve_symbol` es
  home-first→grupo. Guard total: sin `group_db` → comportamiento idéntico.
  Tests **413 passed**. Ver `state.py:resolve_symbol/group_project_ids`,
  `config.py:group_db`, `test_grouped_db.py`.
- **P2 route edges cross-repo** (LANDED): segunda mitad del pilar polyrepo — el
  call graph cruza front↔back. `route_ref` (mig v14, `role` client/server),
  extractor emite sitios de ruta (`fetch`/`axios`/`requests` + `@app.get`),
  `_resolve_routes(conn)` matchea por `norm_path` DB-wide → `edge_type=
  'invokes_route'`. Surface: `who_calls.route_callers` / `who_does_this_call.
  invokes_endpoints` por query directa a `symbol_edge` (sin tocar el grafo
  NetworkX). HTTP-only; server TS/Hono + gRPC/colas = P2b. Tests **431 passed**.
  Orquestado con la flota vise (`vise:tester` +8 casos; `vise:reviewer`
  confirmó los contratos y destapó 1 defecto de precisión — routers TS
  `api`/`client` con arg handler se mal-clasificaban como client; arreglado con
  discriminador de arg-handler + test de regresión). Ver
  `indexer.py:_resolve_routes`, `extractors.py:normalize_route_path` +
  `_TS_HANDLER_ARG_TYPES`, `test_route_edges.py`.
- **Dogfood fix — callback edges Python** (LANDED): dogfooding livespec sobre sí
  mismo marcó `index_project._do_reindex` (pasado como `Watcher(on_reindex=…)`)
  como falso dead-code. Causa: el extractor Python no capturaba funciones
  pasadas como argumento (el lado TS sí). Fix: `_emit_py_callback_refs` emite
  `callback_arg` refs, scopeado a callees de registro/scheduling o keywords
  callback-ish (`target=`/`key=`/`on_*`) para no inflar el grafo. Mejora todo
  el call-graph, no solo dead-code. Tests **436 passed**
  (`test_callback_edges.py`). NOTA: el MCP conectado corre `uvx livespec-mcp`
  (v0.20 de PyPI), así que el dogfood en vivo no refleja fixes locales hasta
  publicar — validado por la suite local.
- **Diferido con criterio:** P3 curación (`search`/`embed_chunks` → plugin) — el
  ROADMAP prohíbe curar sin battle-test data. Hardening del resolver: el
  `min_weight` ya modela confianza; exponer peso por-arista en el grafo pide
  cambiar la API de traversal (invasivo, valor incremental).

### 3.1 v0.20.0 — RF→Spec + auditoría exhaustiva aplicada (referencia)

**HEAD:** ver `git rev-parse --short HEAD` (batch de auditoría landeado sobre
`46167e4`). pyproject **0.20.0**. Schema **v13**. Tests **403 passed**
(`-m "not embeddings"`) + tests embeddings-gated (requieren descarga de modelo).
CHANGELOG promovido a `[0.20.0] - 2026-07-16`.

**Qué landeó:** además del hard-cut RF→Spec (nomenclatura + taxonomía `kind`,
migración v11, ids `RF-NNN` preservados), se corrió una **auditoría exhaustiva
de 8 dimensiones** y se aplicaron sus ~50 hallazgos en seis tandas commiteadas
(un commit por fase, direct push a `main`):

- **P1 — packaging & boot** (`5a97979`): arreglado el build (`force-include`
  duplicado hacía fallar `uv build`); `LIVESPEC_PLUGINS` ya no brickea
  `tools/list`; instrumentación no enmascara el error de workspace; el prompt
  `agent_playbook` se empaqueta y carga vía `importlib.resources`; CLI
  `--version` + errores shaped; `fastmcp<4`; drop `rank-bm25`; CI con job
  `ruff + uv build` que verifica el contenido del wheel.
- **P2 — storage & concurrencia** (`80e0d95`): migraciones transaccionales;
  `UNIQUE(project.root)` (mig v12) + dedup; cache del grafo keyed en runs
  *finished* con `files_changed>0`; watcher aislado en su propia conexión +
  parado al evictar; `needs_reextract` limpiado solo tras éxito; `busy_timeout`;
  `chunk_au` con guard (mig v13); schema.sql completo (converge fresh↔migrado).
- **P3 — correctness domain** (`3cf740f`): BFS real (deque) en
  `descendants_within` + 2 copias inline; `upsert_chunks` sin DELETE-en-loop;
  parse fallido preserva símbolos+links; extractor Python entra a
  if/try/except/with/for/while/match; cadenas de métodos; `.tsx` en
  imports/visibility; boundary del verbo en matcher; md_specs fences +
  meta anclada; watcher path relativo; body_hash con whitespace en strings.
- **P4 — capa tools** (`4e2439d`): `analyze_impact(spec)` paginado; git
  `--name-status -M` (renames) + `--end-of-options`; `IN(...)` chunkeado;
  middleware que shape-a errores de workspace; `create_spec` MAX+1 +
  IntegrityError shaped; `ORDER BY` estable en cursores; endpoints por spec
  intersectados; `agent_scratch` leíble vía `quick_orient`; snapshot solo en
  fetch primario; `list_specs.has_implementation` en SQL; find_symbol LIKE
  escape + limit clamp; bulk_link valida relation/confidence.
- **P5 — performance** (`9d3ad2a`): rebuild_chunks preserva embeddings +
  lee cada archivo una vez + limpia vectores huérfanos; coverage O(V+E)
  (BFS invertido); PageRank cacheado en GraphView; find_dead_code parsea
  cada archivo una vez (cache por (path,mtime)); sqlite-vec una vez por conn.
- **P6 — tests & docs** (este commit): correcciones de superficies que mentían
  (CLAUDE.md workspace obligatorio, AGENT_PLAYBOOK tool gated, README install
  desde source, fastmcp.json, conteos de tools 24/stale); tests de contrato
  faltantes (update_spec/delete_spec CRUD, resiliencia a source malformado,
  C4 e2e); ROADMAP §0 con el pilar **cross-project** (features polyrepo/
  microservicios — ver ROADMAP para el plan en 2 fases A/B).

**Regresiones cubiertas:** `tests/test_audit_p{3,4,5,6}_regressions.py` +
adiciones a `test_migrations.py`, `test_plugin_visibility.py`,
`test_plugin_autoload.py`.

**Gate:** `uv run pytest -q -m "not embeddings"` → **403 passed**.

**Pendiente:** tag `v0.20.0` + GitHub release (bookkeeping); opcional PyPI.

### v0.20.0 batch RF→Spec (referencia — landeó en `46167e4` y anteriores)

Hard cut RF→Spec en 6 fases mecánicas (schema v11, 13 tools renombradas,
payload keys, explorer, tests, docs). Ids `RF-NNN` preservados; specs nuevas
generan `SPEC-NNN`. Ver CHANGELOG `[0.20.0]`.

### v0.19.0 resumen (referencia)

**HEAD:** `67d2f14` on `main`. Tests **368 default + 3 embeddings = 371**. Schema **v10** (`agent_scratch`
table). pyproject **0.19.0**. Core menu **24** tools always visible
(incl. `import_requirements_from_markdown` + `export_explorer`); full menu
**36** after index on repo with RFs + explorer.

Lo que landeó en v0.19.0:
- **FastAPI** — HTTP route extraction, Explorer Try-it, `fastapi init`,
  runtime `enable_explorer`, autodetect on index.
- **Agent tooling** — `grep_in_indexed_files`, `agent_scratch`×2,
  `payload_warning`, optional `[agent] log_calls`.
- **Brownfield RF** — `[requirements].sync_from` / `links_seed`,
  `scripts/sync_livespec_rfs.py`, duplicate-spec warnings, pytest fixture
  filter in `find_endpoints`, `embed_chunks` install hints, Explorer
  integration-only badge.
- **CI** — `.github/workflows/livespec-pr-comment.yml` + `pr_diff_impact.py`.

**Gate:** `uv run pytest -q -m "not embeddings"` → **368 passed**.

**Post-release:** reconectar MCP (`/mcp`); battle-test PR workflow; omitido PyPI.

### v0.18.0 resumen (referencia)

Tests **342 default + 3 embeddings = 345**. Schema **v9** (sin migración nueva).
pyproject **0.18.0**. Tool surface **33** (19 core + 10 RF plugin + 4 docs) —
**menú dinámico**: ~19 visibles en `tools/list` hasta el primer `workspace=`;
tras index en repo con RFs + bundle explorer → 33 en la sesión MCP.

Lo que landeó (batch post-v0.17, sin tag previo en remoto):
- **A Plugin visibility** (`plugin_visibility.py` + `PluginVisibilityMiddleware`):
  plugins registrados al boot; `on_list_tools` / `on_call_tool` filtran por
  `detect_active_plugins` (filas `rf`/`doc`, bundle `.mcp-docs/explorer/`, o
  `LIVESPEC_PLUGINS`). Session cache del último `workspace=`.
- **B Explorer serve + FastAPI mount** (`src/livespec_mcp/explorer/`):
  `mount_explorer(app)`, `create_explorer_host_app`, autowire en `main.py`;
  CLI `livespec-mcp explorer serve` → `http://127.0.0.1:8765/explorer/`
  (`/` y `/index.html` → redirect). Router: landing Overview, tab API Swagger,
  hash fallback para `file://` y `python -m http.server` en raíz del bundle.
- **C Search hardening** (`domain/rag.py`): vector lane → FTS-only si embedder
  cae; snake_case (`index_project` → `index OR project`); `IntegrityError` en
  bm25 absorbido.

**Gate:** `uv run pytest -q -m "not embeddings"` → **342 passed**. Dogfood
livespec-mcp: explorer UI OK en `:8765/explorer/`; plugin menu 19→33 in-process;
`search("index_project")` 15 hits tras fix FTS.

**HEAD:** `fa74c08` (v0.18.0 — plugin menu + explorer serve + search FTS fix)

**Pendiente:** battle-test en repos ajenos; Cursor no refresca `tools/list` sin
reconectar MCP; tests `embeddings` dependen de ONNX/hub en esta máquina.
Epic B (C#/Kotlin/Swift, PyPI) sin cambios.

### v0.17.0 resumen (referencia)

Tests **330 default + 3 embeddings = 333**. Schema **v9** (migración
`rf_coverage_snapshot`). pyproject **0.17.0**. Tool surface **33** (sin
tools nuevos; `audit_coverage`/`export_explorer`/`index_project` ganan
campos/params). Ejecutado vía super-workflow the workflow runner
`rf-explorer-dynamic-v017-graph` con **wave de 3 agentes en paralelo**
(file-disjoint) + cola serial del explorer.

Lo que landeó (5 features):
- **A Diff→RF "Changes"**: `export_explorer(base?,head?)` + nuevo
  `compute_diff_rf_impact` (reusa `git_diff_impact` vía helper compartido).
  Vista "qué toca esta rama" + cobertura de los RFs tocados.
- **B drill-down**: `rf_coverage` gana `uncovered_symbols[]` (símbolos sin
  test); explorer los lista por RF.
- **D trend**: tabla `rf_coverage_snapshot` (mig v9) + `storage/trends.py`;
  `audit_coverage` graba snapshot **deduped-on-change** (abrir el explorer
  N veces NO infla la serie); explorer dibuja sparkline.
- **E freshness**: `index_project(explorer=)` auto-regenera el bundle si
  existe; `explorer_regenerated` en payload.
- **F links reproducibles**: `docs/requirements/livespec-rf-links.json` +
  `scripts/apply_rf_links.py`.

Paralelización: 3 agentes disjuntos (analysis+trends+db / indexing /
docs+scripts) + 1 serial (explorer.py es un solo archivo, no se parte).

**Gate:** `validate` usa solo `lint_pass`; `tests_pass` de the workflow runner falsea fuera
del venv `uv` (corrido manual: 330 passed). E2E: data.json con
changes/trend/uncovered, trend deduped a 1 pt, sin `var()` leak.

**Pendiente (histórico):** push acumulado v0.15–v0.17 — superseded por v0.18.
Epic B (extractores C#/Kotlin/Swift, PyPI) = workflow aparte.

### v0.16.0 resumen (referencia)

Tests **316 default + 3 embeddings = 319**. Schema **v8**. pyproject
**0.16.0**. Tool surface **33** (sin tools nuevos; `audit_coverage` y el
explorer ganan cobertura derivada). Ejecutado vía super-workflow the workflow runner
`rf-coverage-v016-graph` (orient→design→implement-coverage→
implement-explorer→reproducible-rfs→test→validate→commit), waves a
subagentes `general-purpose`.

Lo que landeó:
- **Cobertura de tests por RF DERIVADA del call-graph**
  (`compute_rf_test_coverage` en `tools/analysis.py`): un símbolo
  `implements` cuenta como testeado si el cono forward de un símbolo-test
  lo alcanza (depth 3) ∪ link explícito `relation='tests'`.
  `audit_coverage` gana `rf_coverage[]` + `avg_test_coverage` +
  `rfs_with_any_test_coverage` (additive; legacy
  `rf_test_coverage`/`rfs_with_test_coverage` intactos). Hace que la
  cobertura RF funcione **automática** en cualquier proyecto cuyos tests
  llamen al código directo; links explícitos = fallback para indirección
  (MCP `Client`).
- **Explorer**: meter "Test coverage %" (distinto de "Link confidence %")
  + badge `coverage_source` + KPI Avg test coverage; `dev_state=verified`
  cuando ratio>0. Una sola call a `compute_coverage`.
- **Self-RFs reproducibles**: `docs/requirements/livespec-rfs.md` (12 RFs,
  import verificado 12/12) + `livespec-rf-links.md` (nota del link-seed).
- **Explorer polish** (post-corte): fix Mermaid (classDef rechazaba
  `var()` de CSS → colores resueltos en build-time + labels escapados);
  endpoints 57→50 (fixtures pytest separados, agrupados Tools/Resources/
  Prompts estilo Swagger + copy-call por endpoint). 318 tests.

Dogfood en vivo (MCP recargado): export_explorer → dashboard **10 verified
/ 2 implemented, avg_test_coverage 0.48**, RF-001/002/003
`coverage_source: derived` (el call-graph detecta cobertura real de
extractors/resolver/indexing). Spread honesto: 2 RFs sin cobertura.

**Gate:** `validate` usa solo `lint_pass` (ruff `.`); el `tests_pass` de
the workflow runner falsea fuera del venv `uv` (corrido manual: 316 passed).

**Pendiente:** `git push origin main && git push origin v0.16.0` (sandbox
bloquea) + release. Epic B (extractores C#/Kotlin/Swift, PyPI) = workflow
aparte.

### v0.15.0 resumen (referencia)

Tests **312 default + 3 embeddings = 315**. Schema **v8**. pyproject
**0.15.0**. Tool surface real: **33 (19 core + 10 RF + 4 docs)** — nuevo
`export_explorer`. Ejecutado vía workflow the workflow runner `rf-explorer-v015-graph`
(orient→fixes→dogfood→explorer→test→validate→commit), delegando waves a
subagentes `general-purpose`/`livespec-specialist`.

Lo que landeó (Epic A, F1–F6):
- **`export_explorer`** (`tools/explorer.py` + registro en
  `plugins/docs.py`): genera `.mcp-docs/explorer/{data.json,index.html}`
  — viewer estático Swagger-like **organizado por RF** (spine +
  símbolos/firmas + endpoints + topología Mermaid + gaps). Proyección
  pura del RF graph, sin servidor, abre desde `file://`. Reusa
  `compute_endpoints`/`compute_coverage` extraídos a nivel módulo en
  `tools/analysis.py` (sin duplicar SQL). **Reframe PO-first**
  (post-corte, mismo release): dashboard de estado + `dev_state`
  derivado de evidencia (not_started→in_progress→implemented→verified)
  + lenguaje llano con detalle técnico colapsado + flag declarado-vs-
  evidencia. `coverage` etiquetado honesto como "link confidence" (no
  es cobertura de tests). "Verified" sale 0 hasta linkear tests↔RF
  (mismo gap que el caveat F6). data.json gana `dashboard` + `dev_state`.
- **F4** `find_endpoints` detecta tools del plugin RF (union de
  decorator-aliases, mismo mecanismo que `find_dead_code`).
- **F5** `propose_requirements_from_codebase` default `module_depth` 2→3
  (no colapsar paquetes profundos).
- **F6** `find_orphan_tests` payload con campo `caveat` (cuenta es cota
  superior por la indirección FastMCP `Client(mcp)`).
- **F1 dogfood**: livespec tiene sus **12 RFs propias** (59 symbol links,
  12 edges `requires`) — el dataset demo del explorer.
- Portabilidad: `__init__` guarda `version()` (PackageNotFoundError →
  `0.0.0+source`) + `pytest pythonpath=["src"]`.

**Gate del workflow (nota honesta):** el validator `tests_pass` del nodo
`validate` quedó en **falso-negativo** — corre `pytest` fuera del venv
`uv` (sin deps networkx/fastmcp), no es regresión de código. Suite real
`uv run pytest -m "not embeddings"` = **312 passed**, `ruff check .`
limpio, E2E visual del `index.html` confirmado (firefox headless render
del artefacto real: 12 RFs / 57 endpoints). Fix real del gate =
configurar el validator the workflow runner para `uv run pytest` (fuera de este repo).

**Pendiente:** `git push origin main` (sandbox bloquea — correr con `!`) +
`git tag v0.15.0` + `gh release`. Epic B (extractores C#/Kotlin/Swift,
PyPI publish) = workflow aparte (multi-día / creds del usuario).

### v0.14.0 resumen (referencia)

Tests **305 default + 3 embeddings = 308**. Schema **v8**. Tag
**v0.14.0** (incluye batch v0.13 que nunca se taggeó). pyproject
0.14.0. Tool surface real: **32 (19 core + 10 RF + 3 docs, plugins
always-on)** — conteos README/CLAUDE.md corregidos al cortar.

Sesión 2026-06-12, fases landeadas:

| Fase | Qué |
|---|---|
| P0 (`877d878`) | gitignore-aware indexing vía `pathspec` (root+nested+negations, precedencia git real, dirs podados sin descender). 7 tests |
| P1 (`b6471f4`) | `.livespec.toml` per-repo: `[index] ignore` (outranks .gitignore), `languages` allow-list, `max_file_bytes`. Carga fresh por call, malformed → ValueError accionable, payload `repo_config` echo. Dep `tomli` sólo py<3.11. 12 tests |
| P2 (`2ca24c4`) | CLI headless: `livespec-mcp index <path> [--force\|--embed]` / `status <path>` → JSON stdout, errors stderr rc=1. Mismo pipeline que el tool (`run_index_pipeline` compartido en tools/indexing.py). Sin args / `serve` = server stdio intacto. 4 tests |
| P3 (`7e4c725`) | Robustez: **fix resources rotos desde v0.12** (get_state() sin workspace lanzaba — ahora MRU fallback + mcp_error shape en JSON resources); langs sin extractor (cpp/kotlin/etc.) skipped + reportados en `languages_unsupported` en vez de filas 0-symbol silenciosas; batch INSERT..SELECT para restore de RF links manuales; watcher loggea reindex failures (`livespec.watcher`) en vez de tragar. Índices multi-col NO agregados — sin evidencia bench de necesidad. 4 tests |
| P4 (`b0e7f37`) | Closure-capture TS/JS/TSX+Rust: `_treesitter_used_nested_def_names` (mirror tree-sitter de `_used_nested_def_names`), wired al loop non-Python de find_dead_code. Go exento by design (sin nested fns nombradas). Cierra item abierto desde v0.8. 5 tests |
| P5 (`0608630`) | Embed cache persistente: fastembed default era `$TMPDIR/fastembed_cache` (tmpfs → re-download 200MB por reboot) → ahora `~/.cache/livespec-mcp/fastembed` XDG compartido, `FASTEMBED_CACHE_PATH` gana. `Settings.models_dir` muerto eliminado. README: hook PostToolUse freshness + docs cache embeddings. bench/ ruff clean (estaba fuera del lint) |
| P6 | Django re-validation (Arch box, Ryzen 4800H): **dead-code 824→514→348→344** (serie cerrada, sin regresión); cold 148s→54s, partial 7.0s→**1.4s** (targeted resolver confirmado shipped — backlog item 14 era stale), edges 1.05M→465K (machine-independent: precisión scoped), DB 124→71MB, RSS 609→294MB. Baseline `bench/results-large.json` actualizado. ROADMAP §6b: LLM sampling RF refinement DROPPED definitivo (agente caller ya tiene LLM) |

Sesión 2026-06-12: **gitignore-aware indexing** (backlog item 5, tier P1
"fricción uso personal"). `_iter_files` ahora carga `.gitignore` root +
nested vía `pathspec` (`GitIgnoreSpec`, dep nueva `pathspec>=0.12`),
encima del baseline `DEFAULT_IGNORES`. Semántica git: el `.gitignore` más
profundo con opinión gana (`check_file` tri-state para negations
cross-file); dirs ignorados se podan sin descender (re-includes adentro
no aplican — misma limitación que git documenta). Workspaces sin
`.gitignore` = comportamiento idéntico pre-v0.14. 7 tests nuevos
(`tests/test_gitignore.py`). Watcher no tocado: delega a `index_project`,
que ya filtra.

**Backlog 2026-06-11 (18 puntos, 4 tiers): CERRADO.** Items 1-12 y 14-18
shipped o resueltos (14 ya estaba implementado — stale); item 13 (LLM
sampling) DROPPED con racional en ROADMAP §6b. Copia del backlog en
memoria persistente del proyecto
(`~/.claude/projects/-home-rixmerz-Projects-mcp-livespec-mcp/memory/backlog-v013-analysis.md`).
Post-release dogfood vía the workflow runner proxy sobre livespec mismo: index 111
files/723 symbols, dead-code 0, quick_orient/who_calls/analyze_impact/
search OK en código nuevo de la sesión. Gap encontrado y cerrado:
`find_symbol` con typo devolvía `{matches: []}` pelado → ahora incluye
`did_you_mean` (2 tests).

**Pendiente próximo:** ninguno comprometido. Candidatos naturales para
v0.15: extractores C/C++/C#/Kotlin/Swift/Scala (hoy reportados como
`languages_unsupported`), battle-test de la superficie v0.14 en repos
personales reales, PyPI publish si se quiere instalación sin clone.

### v0.13 resumen (referencia)

Sesión 2026-06-11 (Arch box `<repo>`):

| Fase | Commit | Qué |
|---|---|---|
| P0 | `4046578` | Dual-decorator alias detection (`agentic_tool = mcp.tool if X else _noop`): `_entry_point_decorator_aliases` AST scan per-file, union project-wide; protege también el branch no-ganador del IfExp (`_noop_decorator`). 4 fns genuinamente muertas BORRADAS (graph.subgraph_edges + watcher get/unregister/all — huérfanas de drops v0.8). **find_dead_code sobre livespec: 22 → 0** sin trucos |
| chore | `d62ad32` | ruff clean tests/ (20 autofixes + 2 dead assignments) — `ruff check src/ tests/` = 0 |
| P1 | `84ee868` | `_ts_node_decorators`: TS/JS/TSX `decorator` nodes (en el nodo, en export_statement wrapper, y como preceding-siblings de members en class_body) + Java `annotation`/`marker_annotation` en `modifiers`. Migración v8 flaggea needs_reextract para backfill |
| P2 | `ff22791` | Spring Boot + Angular: `_ENTRY_POINT_DECORATOR_LASTSEG` += stereotypes/mappings Spring + decorators Angular; presets `find_endpoints(framework='spring'\|'angular')`; find_dead_code protege métodos de clases template-bound (Component/Directive/Pipe — HTML invisible al indexer) + lifecycle hooks ngXxx |
| P3 | `63e621e` | Hono: refs `callback_arg` extract-time (handlers nombrados pasados a get/post/.../on/use), scan TS/JS module-level en find_dead_code (mirror de `_runtime_registered_names`), `find_endpoints(framework='hono')` con method+path+handler resolution. Cubre Express-style gratis |
| P4 | `4b05c5e` | Docs sync: CLAUDE.md arch real, HANDOFF estado, README frameworks |

### v0.12 resumen (referencia)

**Tag:** `v0.12.0`. Tests **257/257** default + embeddings (suite unified). Schema v7 (sin migración nueva).

### v0.12 P2 batch 2 (banner-with-text skip + force-reindex preserves manual links — 2026-05-02)

Reportes desde sesión real post-deploy del batch 1:

- **Banner con texto interno no era atrapado.** `_is_separator_only`
  sólo cubría líneas 100% separator (`// ---`). Banners reales tipo
  `// --- Token Management ---` o `// ============= Tool Execution
  Dispatcher =============` pasaban el filtro y ganaban
  `docstring_lead` sobre el JSDoc inmediato. Fix: `_BANNER_RE`
  matchea `^[-=*#_~]{2,}.+?[-=*#_~]{2,}$` (texto wrapeado en ≥2
  separator chars a cada lado).
- **`index_project(force=True)` borra rf_symbol manuales.** El
  cascade `DELETE FROM symbol → rf_symbol` no distinguía source y
  destruía links de `bulk_link_rf_symbols` sin warning. Fix:
  snapshot pre-extract de filas `source != 'annotation'`, restore
  post-`scan_annotations` por (rf_id, symbol_qname). Anotaciones NO
  se snapshotean (se re-derivan de docstrings frescos para reflejar
  edits reales). Payload de `index_project` gana
  `manual_links_restored`.

### v0.12 P2 batch 1 (JSDoc + bulk-link agentic + audit_coverage gap — 2026-05-02, commit `962a00a`)

Triggered por feedback de sesión real sobre proyecto TS/Node con 137
archivos backend + 218 frontend, 60 RFs registrados y 34 anotaciones
in-source en JSDoc — `index_project` reportaba `rf_links_created: 0`
porque el extractor TS dejaba `docstring=None` hardcoded. Tres fixes:

- **`domain/extractors.py:_ts_leading_doc_comment`** (nuevo): para
  declaraciones JS/TS/TSX, lee el comentario inmediatamente anterior
  al nodo (subiendo a través de `export_statement` /
  `export_default_declaration`), soporta JSDoc bloque `/** ... */` y
  runs de `//` o `///`. Se invoca desde `emit_symbol`. Ahora cualquier
  `@rf:RF-NNN` arriba de una función TS lo captura
  `scan_annotations` automáticamente sin cambios al matcher.
- **`tools/requirements.py:bulk_link_rf_symbols`**: cambia
  `@mutation_tool` → `@agentic_tool`. Ya no depende del plugin
  `livespec-rf` para registrarse — siempre disponible como escape
  hatch para configs/SQL/YAML o lenguajes sin extractor de
  anotaciones. Plugin actualizado para no re-registrar.
- **`tools/analysis.py:audit_coverage`**: nuevo bucket
  `modules_unsupported_language` separa archivos cuyo lenguaje no
  tiene extractor de anotaciones (todo lo que no sea Python / JS / TS
  / TSX hoy). Se extraen de `modules_truly_orphan`. Driven por
  `domain/languages.py:ANNOTATION_SUPPORTED_LANGUAGES`.
- **Tests**: `test_ts_jsdoc_docstring_populated` cubre JSDoc bloque,
  multi-RF y `//` line comments. `test_rf_plugin_registers_mutation_tools`
  actualizado para reflejar el nuevo split (10 mutation tools en plugin,
  bulk_link en agentic).

### v0.12 P1 (RAG wire — 2026-05-01, post-v0.11.0)

La capa RAG en `domain/rag.py` (chunking AST-aware, FTS5, sqlite-vec
opcional con RRF) estaba **completamente implementada pero orphan**:
ningún tool la exponía y cero tests cubrían el extra `[embeddings]`.
Sesión wire-up end-to-end:

- **`tools/indexing.py`**: `index_project` ahora corre
  `rebuild_chunks` después del pase de symbols/edges (idempotente,
  skip cuando no cambian files y ya hay chunks). Flag nuevo
  `embed=False` dispara `embed_pending` para activar lane vectorial
  sin segunda call. Payload gana `{chunks, embeddings}`.
- **`tools/search.py`** (nuevo): expone `search(query, scope, limit)`
  sobre `hybrid_search`, más `embed_chunks()` para población explícita
  de vec0. Validación con `mcp_error()`. Capability de la lane
  reportada en respuesta (`lanes.fts5`, `lanes.vector`).
- **`server.py`**: registra el módulo nuevo.
- **`tests/test_search.py`** (nuevo, 9 tests): 6 default (chunks
  populados, FTS keyword hit, scope=code filter, empty-query error,
  no vec_chunks sin embed, skip on second index) + 3
  `@pytest.mark.embeddings` (vec0 populado, hybrid lights up
  `lanes.vector` para query semántica "authenticate credentials",
  embed_chunks idempotente).

**Sin schema migration. Sin nuevas dependencias** (fastembed +
sqlite-vec siguen opt-in via `pip install -e ".[embeddings]"`).

Commits:
- `b7fbf72` v0.12 P1: wire RAG layer
- `f161492` chore: harden .gitignore for personal + RAG artifacts
  (`.claude/` whole, `*.onnx|safetensors|gguf|bin|pt|npy|npz`,
  `local_cache/`, `models/`, `.fastembed_cache/`, `.huggingface/`,
  dumps debug, editor/OS files)

### v0.11.0 (cortado, referencia)

**Tag:** `v0.11.0`. Tests **237/237**, schema v7.

v0.11 entera ejecutada en una sesión post-v0.10.0 con **paralelización
de subagentes en worktrees aislados** (primera vez en este repo):

- **P0** (Opus, secuencial): bundler/build dir filter (`_fresh/`,
  `dist/`, `build/`, `.next/`, `out/`, `node_modules/`,
  `.svelte-kit/`, `target/`, `__pycache__/`, `.turbo/`, `.vite/`,
  `.cache/`, `.parcel-cache/`) + minified suffixes. Helper
  `_is_bundler_output_path` aplicado en `find_dead_code` +
  `compute_project_overview.top_symbols`. Bug #18 cerrado.
- **P1** (Sonnet, worktree paralelo): TS framework entry-points.
  Helpers `_ts_framework_entry_point_kind` + `_is_ts_framework_entry_point`
  detectan Fresh `islands/`, Next pages router + app router,
  SvelteKit `routes/+page.*`, Remix `app/routes/`. `find_endpoints`
  literal extendido con `nextjs`/`fresh`/`sveltekit`/`remix`. Bug #19
  cerrado. (32 tests nuevos)
- **P2** (Sonnet, worktree paralelo): JSX element refs como edges.
  `_ts_collect_calls` walks `jsx_opening_element` +
  `jsx_self_closing_element`, emite refs a componentes uppercase
  (skip lowercase HTML). Member-expression `<Form.Field />` resuelve
  a `Form` (leftmost). Bug #20 cerrado. (10 tests nuevos)
- **P3** (Sonnet, worktree paralelo): runtime registration name
  protection. Helper `_runtime_registered_names` walks AST por
  registration verbs (`register`, `register_lookup`, `connect`,
  `add_middleware`, `subscribe`, `on`, `use`, +9 más). Cierra el
  último bucket grande de Django false-positives. (13 tests nuevos)

**Wire-validation contra `SpeedRunners-landing` (Deno Fresh, 217 files /
2532 syms / 16567 edges):**
- `find_dead_code` default: **974 → 0** (−100%)
- `find_dead_code` con `include_non_python=True`: 974 → 118 (−88%)
- `find_endpoints(fresh)`: **340 entry points** detectados (era 0)
- `top_symbols` de `_fresh/` o `dist/`: **0/20** (era 18/20)

**Workflow win**: P1 + P2 + P3 implementados en paralelo por 3
sonnet subagents en worktrees aislados (~14 min concurrente vs ~20+
min secuencial en Opus). Token spend total subagents ~236k. Merge
sequential cherry-pick a main, 1 conflicto trivial en CHANGELOG
[Unreleased] resuelto a mano.

### v0.10 resumen (referencia rápida — ya cortado)

**Tag:** `v0.10.0`. Tests **179/179**, schema v7.

v0.10 entera ejecutada en una sesión post-v0.9.0:
- **P0** README lift (Django numbers above fold + 30-sec tour + AGENT_QUICKSTART link)
- **P1** `__init__.py` re-exports + `__all__` protect from dead-code
- **P2** session 05 (Deno Fresh, TS/TSX/JS) — 5/5 profiles cubiertos

**Wire-validation contra Django 5.1.4 (post-`b74e69a`):**
- `find_dead_code`: 514 → **348** (−32% additional, **−58% cumulative desde v0.8 baseline 824**)
- Classes: 251 → 164, methods: 74 → 24, functions: 189 → 160

**Bugs nuevos abiertos (TS-specific, session 05):**
- #18 `top_symbols` polluted by bundler dirs (`_fresh/`, `dist/`, `.next/`, `out/`, `build/`)
- #19 `find_dead_code` over-reports en Fresh apps (islands not entry-points)
- #20 JSX element refs no son call-graph edges

---

## 3a. Next: after virtual schema-first

To resume: `read HANDOFF.md and continue`. All three phases sit on the
branch, unpushed. They are done; the push, the tag and the `pyproject.toml`
bump wait for the owner's go-ahead (release flow in `CLAUDE.md`). Items 2-4
and 9 stayed out of phase 3 and are still open; 6 and 7 are closed; 10 comes
from the phase 3 dogfood:

1. **`analyze_impact` following schema links — closed in phase 2.**
   `analyze_impact` does not follow schema links; `schema_impact` is the
   explicit path from a field change to its readers, and `schema_link` stays
   out of `symbol_edge` (see `design.md`, "Phase 2 decisions": ingested
   non-call rows once turned 2 callers into 40).
2. **`ALTER TABLE` folding.** Apply later migrations' column changes to their
   table, in migration order, so a table spread across migrations stops
   reporting false `missing_field` findings.
3. **Cross-file bases.** Pydantic / dataclass bases, TypeScript `extends` and
   Zod `.extend` from another file; extraction has no import graph, so this
   runs after it.
4. **Comparing `ref` targets.** Today `ref` ~ `ref` matches whatever each side
   points to (`Address` vs `Location` is not reported).
5. **Schema symbols as dead-code candidates — closed by `a44cf22`.**
   `find_dead_code` skips `table` and `variable` symbols that are schema
   declarations. Measured by the phase 2 dogfood on livespec: with
   `include_non_python`, `include_public` and `include_infrastructure`, 177
   candidates and none `table` or `variable` (the phase 1 run listed all 28
   tables of `storage/schema.sql`). TS object `type_alias` schemas are not in
   that rule; none showed up on livespec.
6. **Archiving the change — closed in phase 3.** Archived in the real tree
   (`openspec/changes/archive/2026-10-25-virtual-schema-first/`) with a real
   Purpose for `schemas`; the ten `schemas-*` ids are real specs. What is left
   is the release itself, per the release flow in `CLAUDE.md`.
7. **`ruff format --check` — closed.** Clean on `main` since `a298e7b`
   (182 files); clean with phase 3 in the tree (`src tests scripts bench`).
8. **Re-extract after P6.** The SQL escape and Pydantic alias fixes change
   extraction only: a local index built before P6 (`57cd00b`) keeps the old
   tables and field keys until `index_project(force=True)`. Users upgrading
   from 0.33 get a full re-extract anyway (migration 27 is unreleased).
9. **Type-position readers (phase 3 revisit).** Only constructor calls
   (`User(...)`, `User(**d)`) reach a schema through the call graph: a TS
   `function render(u: User)` gives no reference and `User.model_validate(d)`
   references `model_validate`. In the phase 2 group dogfood every reader came
   through the Pydantic model; the SQL table and the TS interface had none of
   their own, and the zero-reader hint stayed silent because the graph channel
   did find readers through the Pydantic side. If real repositories come back
   with empty or Pydantic-only readers, revisit with type-position references
   kept out of `symbol_edge` (`design.md`, "Risks / Trade-offs").
10. ✅ *Fixed in the dogfood follow-up (see section 3):
    `import_specs_from_markdown_file` re-scans annotations.*
    **`sync_openspec` does not link existing annotations.** After
    `index_project` then `sync_openspec`, every new spec has 0 symbols, and a
    plain `index_project` does not fix it: `scan_annotations` runs only when a
    file changed, on `force=True` or after a deletion (`domain/indexer.py:366`).
    `index_project(force=True)` (or `scan_spec_annotations`) does. Either
    `sync_openspec` runs `scan_annotations` for the projects it imported into,
    or the docs say to force the next index; measured in the phase 3 dogfood
    (0 links, then 44).

## 3b. Plan v0.12 (reference)

Para reanudar: `leé HANDOFF.md y continuá`. v0.11 cerró todos los
bugs de session 05; **v0.12 P1 ya merged** (RAG wire). **Para v1.0
quedan items menores + polish + corte de tag v0.12.0**:

### Pendiente para cortar v0.12.0 — COMPLETADO 2026-05-29

- ✅ Bump `pyproject.toml` a `0.12.0`
- ✅ Promover `CHANGELOG [Unreleased]` → `[0.12.0] — 2026-05-29`
- ✅ Fix docstring bug: `index_project` f-string → `__doc__` assignment
- ✅ `ruff check src/` → 0 violations (18 auto-fixed + 7 manual)
- ✅ `fastmcp>=3` tightened in pyproject; `uv lock --upgrade` ran
- ✅ `__init__.__version__` wired via `importlib.metadata.version`
- ✅ `git tag -a v0.12.0` (local only; push when ready)
- ✅ `git push origin main` + tag `v0.12.0` en remoto (verificado 2026-06-11)

### Opciones para v0.12 (elegir 1-2 según tiempo)

0. **v0.12 P0 quick win — dual-decorator alias detection** (½ día,
   bug surfaced post-v0.11 force-reindex). El patrón
   `agentic_tool = mcp.tool if X else _noop_decorator` introducido
   en v0.8 P3.4 (plugin framework) rompe `_has_entry_point_decorator`
   porque el last-seg de `@mutation_tool(...)` no está en
   `_ENTRY_POINT_DECORATORS`. Resultado: 22 false-positives en
   `find_dead_code` sobre el propio livespec-mcp (mostly
   `tools/requirements.py register.*` fns + watcher helpers + rag
   helpers). **Fix**: extender el matcher para reconocer aliases
   asignados a `mcp.tool` (AST scan a nivel de función `register()`
   collecting `name = mcp.tool` o `name = mcp.tool if ... else _noop`
   patterns, agregar al set de entry-point decorators per-file).
   No es regresión de v0.11 — es deuda pre-existente que se
   surfaceó al hacer force re-index. Cierra a 0.

1. **v0.12 wire-validation re-run sobre Django** (½ día, alto valor
   de proof-point). v0.10 reportó 348 candidates Django. v0.11 P3
   debería bajarlo más (Field.register_lookup + signal.connect +
   middleware patterns). **Tarea**: re-correr `find_dead_code` sobre
   Django 5.1.4, comparar contra el 348 baseline, actualizar tabla
   en CHANGELOG/README. Si baja a <200, mencionarlo en headline.
   **Por qué primero**: cierra el loop de proof-points serie
   `824 → 514 → 348 → ?` y nutre la pitch de v1.0.

2. **v0.12 closure-capture detection en non-Python** (1-2 días). El
   per-file `_used_nested_def_names` Python-only se podría portar a
   TS/Rust/Go. TS arrow callbacks son el patrón más común
   (`button.on("click", _handler)` con `_handler` definido en el
   parent scope). Mirror la heurística de v0.8 P2 fix #11 para
   tree-sitter. **Riesgo bajo**: la lógica ya existe, sólo es port.

3. **v0.12 plugin auto-detect refinement** (½ día). El framework
   actual chequea `rf` y `doc` table count una vez en startup.
   Agregar `LIVESPEC_PLUGINS=` env var override más explicit en
   docstring + tests para los 4 estados (rf only / docs only /
   both / neither). Cierre menor, baja prioridad.

4. **v0.12 demo asciicast** (½ día, marketing). Grabar 60s flow:
   `index_project` → `propose_requirements_from_codebase` →
   `link_rf_symbol` → `audit_coverage`. Embed en README.

5. **v0.12 LLM-assisted RF refinement** (1-2 días, optional feature
   sobre `propose_requirements_from_codebase`). Toma los proposals
   y los pasa al cliente vía MCP sampling para mejorar título +
   descripción. **Diferido desde v0.7+** — sigue siendo opcional.

### Camino sugerido a v1.0

- v0.12: items 1 + 2 (Django re-validation + closure-capture port)
- v0.13: item 3 + 4 (plugin polish + demo)
- v1.0: docs lift + CHANGELOG resumen + tag. No nuevas features.

**Para v1.0** falta:
- Django re-validation (v0.11 effect documentado)
- Closure-capture cross-language (opcional pero alto valor)
- Demo asciicast (UX-level)
- Posible CHANGELOG resumen ejecutivo "lo que cambió desde v0.1"

### Estado previo: v0.9.0 cortado. Default surface 16 tools + 14 plugin = 30 max activos.

**Tag:** `v0.9.0`. Tests **175/175**, schema v7.

v0.9 entera ejecutada en una sesión post-v0.8.0:
- **P0** targeted resolver walk (perf, 25→12ms partial en `requests`)
- **P1** session 04 battle-test (Django, 16 calls, 5 bugs surfaceados)
- **P2** pagination en `who_calls`/`who_does_this_call`/`analyze_impact`
- **P3** `min_weight=0.6` filter en traversal tools (mute fan-out)
- **P4** Django dead-code accuracy (skip JS, dotted-strings, Meta inner)
- **P5** Django CBV detection en `find_endpoints`
- **P6** drop deprecated `get_index_status`

**Wire-validation contra Django 5.1.4 (40K syms):**
- `find_dead_code`: 824 → **514** (−38% noise)
- `find_endpoints(django)`: 20 → **162** (+8×)

### Estado previo: v0.8.0 cortado. Default surface 17 tools + 14 plugin = 31 max activos.

**Último commit antes del tag:** `<bump-commit>` (P7 release prep).
**Tag:** `v0.8.0` apunta a este commit. **Tests 157/157**, schema v7.

v0.8 entera ejecutada en una sesión: P0 quick wins → P1 instrumentation
→ P2 (3 battle-test sessions / 11 bug fixes) → P3a alias drop → P3b
prep → P3.1 plugin framework → P3.2 deprecate get_index_status → P3.3
drop 8 tier-4 tools → P3.4 RF mutation plugin → P3.5 docs plugin → P4
pitch alignment → P7 release.

Sesión 2026-05-01 ejecutó **batch completo P2**: 3 sesiones de
battle-test reales (the workflow runner + livespec-mcp + demo-app) → surfacearon
11 bugs → fixados todos → wire-validated 100% noise reduction en
`find_dead_code` sobre el propio livespec (18 → 0 false positives).

### Commits del batch v0.8 (cronológico)

| Phase | Commit | Cambio neto |
|---|---|---|
| **P0** quick wins | `0db55a8` | +4 tools agentic en `tools/analysis.py` |
| **P1** instrumentation | `bab89ba` | middleware logging + JSONL |
| **P2** prep | `fd6b39c` | analyzer + skeleton de data doc |
| **P3a** alias drop | `08315bc` | −4 aliases v0.6 deprecated (breaking) |
| **P3b prep** | `770be36` | resource paridad + helpers compartidos |
| **P2 session 01** | `f7384e0` | the workflow runner exploration → bugs #1-3 surfaced |
| **P2 fixes #1-3** | `bc8ba1d` | resolver fan-out + entry-point flag + structural-noise |
| **P2 session 02** | `44a0dc4` | livespec refactor → bugs #4-7 surfaced |
| **P2 session 03** | `af4f3db` | demo-app RF flow → bugs #8-10 surfaced |
| **P2 fixes #4-10** | `c14e8d4` | find_dead_code accuracy + audit_coverage + git_diff filter + propose tests-skip |
| **P2 fix #6 cross-file** | `a8daf0d` | middleware classes registered cross-file |
| **P2 wire validation** | `e40a693` | 18→1 dead-code false positives doc |
| **P2 fix #11 closures** | `2956bcc` | nested-fn closure callback detection |
| **HANDOFF P2 closeout** | `b564c70` | doc update post P2 |
| **P3.1** plugin framework | `db05bde` | tools/plugins/ + auto-detect, no-breaking |
| **P3.2** deprecate get_index_status | `9278eb2` | payload marker + once-stderr warning |
| **P3.3** drop 8 tier-4 tools | `590a52b` | search/watcher trio/list_files/get_symbol_info/get_call_graph/rebuild_chunks |
| **P3.4** RF mutation plugin | `cdca0e9` | 11 tools moved to livespec-rf plugin |
| **P3.5** docs plugin | `bac0af6` | 3 tools moved to livespec-docs plugin |
| **P4** pitch alignment | `ea171f5` | README rewrite + AGENT_QUICKSTART.md |

### P0 — quick wins (4 tools)

Vivo en `tools/analysis.py` después de `get_symbol_info`. Construidas
ANTES del battle-test para que aparezcan en el log de P2.

- **`get_symbol_source(qname)`** — slice del body sin el payload
  pesado de `get_symbol_info(detail='full')`.
- **`who_calls(qname, max_depth=1)`** — alias slim del backward
  cone de `analyze_impact`. Sólo callers, sin RF rollup.
- **`who_does_this_call(qname, max_depth=1)`** — contraparte forward.
- **`quick_orient(qname)`** — composite: metadata + 1ª línea de
  docstring + top-5 callers/callees por PageRank + RFs vinculados.
  Reemplaza `find_symbol → get_symbol_info → analyze_impact →
  get_requirement_implementation` con 1 sola call.

Tests: `tests/test_quick_wins.py` con 9 cases (happy path + edge
cases + did_you_mean para qname inválido).

### P1 — instrumentation middleware

Archivo nuevo `src/livespec_mcp/instrumentation.py` con
`AgentLogMiddleware`. Registrado en `server.py` antes de los tool
register calls.

- Schema por línea (JSONL): `{ts, tool_name, args_redacted,
  latency_ms, result_chars, error, session_id, workspace}`.
- Output: `<workspace>/.mcp-docs/agent_log.jsonl`. La carpeta
  `.mcp-docs/` ya está gitignored.
- Args redactados: cualquier string que contenga el path absoluto
  del workspace se reescribe a `<workspace>/...`. Logs compartibles
  sin filtrar `$HOME`.
- Opt-out: `LIVESPEC_AGENT_LOG=0`.
- Errores de write se tragan en silencio. La middleware NUNCA debe
  romper dispatch.
- `result_cited_in_final_answer` (mencionado en HANDOFF original NO
  lo escribe la middleware. Es post-hoc — annotation manual o
  heurística que cruza qnames del result vs el texto final del agent.

Tests: `tests/test_instrumentation.py` con 5 cases (schema completo,
multi-call orden, redaction, mcp_error semantics donde error=None,
opt-out por env var).

### P2 — battle-test harness (prep, no ejecución)

P2 mismo es trabajo de campo (correr sesiones reales contra Django/
Next.js/a large Rust monorepo/etc.) y no se puede automatizar sin perder el signal.
Esta sub-phase preparó las herramientas para ejecutarlo después.

- **`bench/agent_log_analyze.py`** — agrega N streams JSONL.
  Output:
  - Tabla por tool: calls, errors, p50/p95 latency, p50/max chars.
  - Top 20 follow-up pairs `A→B` dentro de session_id (cross-session
    no cuenta — sería ruido).
  - Silent tools: registradas pero nunca llamadas → drop candidates.
  - Markdown por defecto, `--json` para diffs entre runs.
- **`docs/AGENT_USAGE_DATA.md`** — esqueleto con tabla de codebases
  objetivo (Django/Next.js/a large Rust monorepo + 2 TBD), notas de metodología,
  secciones de Findings vacías a llenar después.

Tests: `tests/test_agent_log_analyze.py` con 8 cases (malformed-line
skip, workspace-dir resolution, totals, per-tool stats, follow-up
pairs containment within sessions, silent-tools diff, Markdown
render smoke, empty input).

### P3a — drop v0.6 aliases (breaking)

Promesa de v0.7 cumplida. ROADMAP §4 item 1 lo flageaba como "no data
needed". Removidos 4 `@mcp.tool` blocks de `tools/requirements.py`:

| Removido | Usar en su lugar |
|---|---|
| `link_requirement_to_code` | `link_rf_symbol` |
| `link_requirements` | `link_rf_dependency` |
| `unlink_requirements` | `unlink_rf_dependency` |
| `get_requirement_dependencies` | `get_rf_dependency_graph` |

Cambios en tests: 1 test alias-compat removido (`test_v0_5_aliases_still_work`),
3 sites renombrados a canonical en `test_did_you_mean.py`,
`test_indexing.py`, `test_phase456.py`.

### P3b prep — resource paridad (no-data, no-breaking-tools)

Prep mecánico para la conversión tool→resource pendiente en P3 main.
ZERO data necesaria — solo refactor estructural. Tools mantienen su
contrato; resources ahora devuelven el mismo payload que sus tools
homónimos. Cuando llegue data de P2 y se decida deprecar los tool
wrappers, el corte es de una línea.

- **`compute_index_status(st)`** extraído a module-level en
  `tools/indexing.py`. Tool `get_index_status` y resource
  `project://index/status` lo comparten. Resource ahora devuelve
  `{workspace, project_id, files, symbols, edges, requirements,
  last_run}` (antes solo `{last_run}`). Backward compatible —
  solo añade fields.
- **`compute_project_overview(st, include_infrastructure=False)`**
  extraído a module-level en `tools/analysis.py`. Tool
  `get_project_overview` y resource `project://overview` lo
  comparten. Resource ahora devuelve `{workspace, languages,
  top_symbols (con PageRank), requirements_total,
  requirements_linked}` (antes `{workspace, files, symbols,
  requirements}`). **Breaking en resource shape** — el tool no
  cambia.

Tests: `tests/test_indexing.py` actualizado (test viejo asserts el
nuevo shape) + 2 tests nuevos de paridad explícita
(`test_resource_overview_parity_with_tool`,
`test_resource_index_status_parity_with_tool`) que invocan tool y
resource y comparan output exacto.

### P2 sesiones de battle-test (ejecutadas, 40 calls / 3 workspaces)

Toda la data en `docs/AGENT_USAGE_DATA.md`. Usar `bench/agent_log_analyze.py`
para re-correr el agregado.

| # | Codebase | Profile | Calls | Bugs surfaced |
|---|---|---|---:|---|
| 01 | the workflow runner (130 files / 1173 syms) | exploration | 11 | #1 resolver fan-out, #2 entry-point flag, #3 structural noise |
| 02 | livespec-mcp itself (84 files / 495 syms) | refactor | 11 | #4 `__main__` guards, #5 list-stored fns, #6 middleware, #7 fixtures-as-tests |
| 03 | demo-app (4 files / 23 syms / 6 RFs) | RF flow | 7 | #8 `__init__.py` orphan, #9 missing test-coverage signal, #10 propose tests/ |

Tier-1 data-validated: **14/39 tools** (8 code intel + 4 RF agentic +
2 P0 wins overlap). Plugin candidates: **11 livespec-rf + 3 livespec-docs**.
Drop / resource-only: **8 tools**. Detalle completo en
`docs/AGENT_USAGE_DATA.md` § "Updated tier signal".

### P2 bugs surfaced + fixed (11/11 cerrados)

| # | Tool | Síntoma | Fix |
|---|---|---|---|
| 1 | `_resolve_refs` (indexer) | 7 callees en `embed_cache.search`, 4 false positives por short-name fan-out | Same-file fallback weight 0.7 cuando scope no desambigua |
| 2 | `quick_orient` | `@mcp.tool` con 0 callers reportado como "dead" implícitamente | Output `is_entry_point` + `framework_decorators` |
| 3 | `get_project_overview` | top_symbols dominado por `.get`/`add_parser`/`run` (patrones estructurales) | Filter names en ≥3 files, opt-out via `include_structural_patterns=True` |
| 4 | `find_dead_code` | `bench.run.main`, `server.main` flagged dead pero llamados desde `__main__` guard | AST-walk de top-level statements colecta refs |
| 5 | `find_dead_code` | `_m001_drop_dead_tables` etc. flagged pero referenciados en `MIGRATIONS = [...]` list | Idem: list/tuple literal refs caen en module-level walk |
| 6 | `find_dead_code` | `AgentLogMiddleware.on_call_tool` flagged, registrada cross-file en `server.py` | Cross-file: union de module-level refs + protected_class_qnames con `add_middleware` arg-position |
| 7 | `git_diff_impact` | `tests/fixtures/python/same_name_fanout/embed_cache.py` listado como suggested_test | `_looks_like_test_file()` excluye fixtures/, data/, __fixtures__/ |
| 8 | `audit_coverage` | `__init__.py` flagged en `modules_truly_orphan` | Filter package-marker basenames (init.py, mod.rs, package-info.java, lib.rs, index.{ts,js}) |
| 9 | `audit_coverage` | Test files orphan, no se acreditaba `relation='tests'` | Nuevo field `rf_test_coverage` + count `rfs_with_test_coverage` |
| 10 | `propose_requirements` | RF-009 "Test Shortener" propuesto agrupando 5 test fns | Skip path bajo `tests/`, `test/`, `__tests__/`, `fixtures/` |
| 11 | `find_dead_code` | `start_watcher._do_reindex` (nested fn passed como callback) flagged | `_used_nested_def_names` per-file: nested def names referenciados en parent body |

Wire-validated final state contra livespec-mcp: `find_dead_code` count
**0** (vs 18 pre-fixes).

### Métricas netas v0.8

- **Wire-count tools**: 35+4 (v0.7) → 39+0. Misma superficie, sin deprecated.
- **Tests**: 118 (v0.7) → **150**. +32 net (+33 nuevos −1 alias-compat).
  `uv run pytest -q -m "not embeddings"`.
- **Schema**: v7 sin migration nueva.
- **Edge graph precision livespec-mcp**: 969 → 752 edges (~22% drop = false positives eliminados por resolver fix #1).
- **find_dead_code precision livespec-mcp**: 18 → 0 false positives (100%).

### Lo que queda de v0.8 (P3 main pass — todo desbloqueado)

Data limpia, tier signal data-validated. Próximas fases NO requieren más
sesiones — pueden arrancar con confianza. **Items 1-2 son non-breaking,
items 3-5 son breaking changes que requieren OK explícito.**

- **P3.1 (no-breaking) Plugin auto-detect framework**:
  - At server startup: `SELECT COUNT(*) FROM rf > 0` → registrar `livespec-rf`.
  - Idem `SELECT COUNT(*) FROM doc > 0` → registrar `livespec-docs`.
  - `LIVESPEC_PLUGINS=rf,docs` env var override.
  - Crear `tools/plugins/rf.py` y `tools/plugins/docs.py` (vacíos por ahora).
  - server.py: `if state.has_rfs: from .plugins.rf import register; register(mcp)`.
  - Tests: 2 nuevos verifying conditional registration.
  - **Sin breaking** porque las tools siguen registradas por default igual.
- **P3.2 (no-breaking) Tool→resource conversion `get_index_status`**:
  - Resource `project://index/status` ya paritético (P3b prep landed).
  - Marcar tool como deprecado en docstring + log warning una vez por session.
  - Mantener tool 1 release más antes de drop. (Drop in v0.9.)
- **P3.3 (BREAKING) Drops tier-4** (8 tools):
  - `list_files`, `start_watcher`, `stop_watcher`, `watcher_status`,
    `rebuild_chunks`, `get_call_graph`, `get_symbol_info`, `search`.
  - Justificación: silent en 3 sessions, 3 profiles distintos. Stakeholder
    posture en CLAUDE.md auto-corrige tier basado en data.
  - Tests: cleanup tests que invocan estas tools. Algunas pruebas de
    happy-path solo, fácil de borrar.
  - CHANGELOG entry "Removed".
- **P3.4 (BREAKING) Move RF mutation tools → `plugins/rf.py`** (11 tools):
  - `link_rf_symbol`, `bulk_link_rf_symbols`, `link_rf_dependency`,
    `unlink_rf_dependency`, `get_rf_dependency_graph`,
    `scan_rf_annotations`, `scan_docstrings_for_rf_hints`,
    `create_requirement`, `update_requirement`, `delete_requirement`,
    `import_requirements_from_markdown`.
  - Si `livespec-rf` plugin auto-loads (DB state), agente sigue viendo
    las tools. Si no, no. **Para repos sin RFs, surface se reduce.**
- **P3.5 (BREAKING) Move docs tools → `plugins/docs.py`** (3 tools):
  - `generate_docs`, `list_docs`, `export_documentation`.
  - Idem auto-load por `doc` table count.

- **P4 pitch alignment (no-breaking, post-P3)**:
  - README headline → mover "local-first" del lead a feature bullet,
    liderar con "code intelligence for AI agents — built around RF↔code
    traceability".
  - Crear `docs/AGENT_QUICKSTART.md` con el flow brownfield canónico
    (de `docs/AGENT_USAGE_DATA.md` § "Common follow-up patterns").
  - Sección perf en README con números reales: livespec-mcp (505 syms,
    ~50ms p95), the workflow runner (1173 syms, ~80ms), demo-app (23 syms).

- **P7 cortar v0.8.0** (post-P3+P4):
  - CHANGELOG promote [Unreleased] → [0.8.0] dated.
  - `pyproject.toml` version bump.
  - README tool count actualizado (39 → 17 default + 14 plugins?).
  - Update HANDOFF §3.
  - `git tag -a v0.8.0 -m "..."` + `gh release create v0.8.0`.

### Bugs deferidos a v0.9

Ninguno bloqueante. Posibles items:
- Cross-language version del module-level ref scanner (TS/Rust/Go
  patterns: `if (require.main === module)`, `module.exports`, etc.).
- Closure-capture detection en otros lenguajes (TS arrow callbacks).
- `_resolve_refs` targeted re-walk (Django partial 7s → 1s) —
  desde v0.7, sigue diferido.
- LLM-assisted RF refinement opcional sobre `propose_requirements_from_codebase`.

---

## 3a. Estado previo: pre-v0.8 — doc alignment cerrado, listo para P0

**Commit:** `b6a3e8b docs: align CLAUDE.md + ROADMAP.md on RF tier-1 placement for v0.8`

Sesión previa cerró una discrepancia interna en los docs antes de
arrancar v0.8. ZERO código tocado, sólo CLAUDE.md + ROADMAP.md.

**Qué se resolvió:** Discrepancia entre **CLAUDE.md "Stakeholder
posture"** ("RF traceability es el diferenciador defensible") y la
tier-vision original que ponía sólo 2 RF tools en tier-1
(`audit_coverage`, `propose_requirements_from_codebase`). Trigger:
README línea 8 lidera con "¿Qué código implementa el RF-042?" —
pregunta contestada por `get_requirement_implementation`, que estaba
en tier-2 plugin. Bug de la tier list, no de la stakeholder posture.

Cambios concretos en `b6a3e8b`: tier-1 default a 14-16 tools (8 code
intel + 4 RF agentic + 4 quick wins por construir, ahora hechos en P0);
plugin auto-detect por DB state (decidido pero no implementado todavía
— es P3 main); 5 drops tier-4 decididos; 2 ex-tools → resources
(decidido); plan v0.8 reordenado A→B→C a A.0→B→A→C; ROADMAP §6
self-correction sobre under-counting + biases del autor.

---

## 3b. Estado previo: v0.7 listo — brownfield onboarding

**v0.7.0** (2026-05-01): cierra el gap entre "proyecto fresco con livespec
día 1" y "monorepo Rust de 50K símbolos al que adopto livespec un martes".
- **B5**: `find_symbol` matchea separator-agnostic (`Type::method` ↔ `Type.method`).
- **B3**: pagination + summary_only en aggregator tools (audit_coverage, find_dead_code, find_orphan_tests, find_endpoints, git_diff_impact). Causa: a large Rust monorepo generaba payloads de 286K-7.3M chars.
- **B4**: schema migration v7 con `symbol.visibility`. find_dead_code skipea Rust `pub` por default (a large Rust monorepo pasaba 23K dead → manageable).
- **B1**: `bulk_link_rf_symbols(mappings)` — batch-link N pairs en una sola transacción.
- **B6**: `scan_docstrings_for_rf_hints` — extrae primera oración + verbo de docstrings sin RF link, returns verb_histogram_top.
- **B2** (game changer): `propose_requirements_from_codebase` — heuristic RF discovery agrupando símbolos por módulo + ranking por PageRank, propone RFs con título humanizado + descripción + suggested_symbols.

35 tools (+ 4 aliases v0.6 todavía retenidos), 118 tests, schema v7.

**Flow brownfield end-to-end:**
```
proposals = propose_requirements_from_codebase()
for p in proposals.proposals[:N]:
    create_requirement(p.proposed_rf_id, p.title, p.description)
    bulk_link_rf_symbols([{rf_id: p.proposed_rf_id,
                           symbol_qname: s.qualified_name}
                          for s in p.suggested_symbols])
```

**Diferido a v0.8:**
- Drop aliases v0.6 (`link_requirement_to_code`, `link_requirements`, etc.)
- `_resolve_refs` targeted re-walk (Django partial 7s → 1s)
- LLM-assisted RF refinement opcional sobre B2

---

## 3b. Estado previo: v0.6 listo, hardening release

**v0.6.0** (2026-05-01): hardening / debt-paydown release. No new features
significativas; foco en sanear lo que se acumuló.
- **P0**: borré `use_workspace` (deprecated desde v0.2). Breaking.
- **P1**: renames clarificadores en RF tools — `link_rf_symbol` (RF→code) vs `link_rf_dependency` (RF→RF). Aliases viejos quedan hasta v0.7.
- **P2**: migration framework explícito con `schema_migrations` table. Se acabaron los try/except OperationalError dispersos.
- **P3**: Django stress test (40K símbolos, 1M edges). Documentado en bench/. Hot fix: dedup de symbols por (qname, start_line) para shims tipo `if/else def x:`. Graph cache por (db, project, run_id) — load_graph cuesta ~4s en Django, ahora se cachea.
- **P4**: helper `mcp_error` unificado. Todos los errors ahora `{error, isError, did_you_mean?, hint?}`. Hints actionables agregados.
- **P5**: README pitch honesto — "living traceability + on-demand docs", no "living documentation". Tabla explícita de qué vive y qué no.

32 tools (+ 4 aliases deprecated), 97 tests, schema migrations v6.

**Diferido a v0.7:**
- `_resolve_refs` targeted re-walk (partial reindex Django: 7s → ~1s)
- Auto-doc-on-drift watcher mode (gap conocido, requiere UX care)
- Drop aliases v0.6
- Multi-tenant memory pressure (LRU por RSS, no por count)

---

## 3a. Estado previo: v0.5 listo, mergeado a main, taggeado

**v0.5.0 release** (2026-05-01): self-improvement desde feedback real.
- **P0 (bugs reales en demo):** audit_coverage direct/transitive, git_diff_impact error limpio, body_hash AST normalize.
- **P1 (decorators first-class):** schema migration v3 con `symbol.decorators`, `find_endpoints` tool, `find_dead_code` skip framework handlers.
- **P2 (RF deps):** `rf_dependency` table, link_requirements / unlink_requirements / get_requirement_dependencies, analyze_impact cascade.
- **P3 (matcher harden):** multi-RF, confidence override `@rf:RF-001:0.85`, negación `@not_rf:RF-001`, golden dataset 35 cases.
- **P4-A3 (Rust):** `use crate::module::Item` scoped resolution. Cierra el último gap de scoping multilang.

33 tools, 83 tests, 9 langs con extractors testeados (8 con scoped resolution; PHP partial).

**Workflow desde v0.5:** commits directos a `main` (memoria saved). NO PRs.

---

## 3a. Estado previo: v0.4 mergeado, v0.3 taggeado

**Tag + Release v0.3.0** — pushed, GitHub Release publicado en
https://github.com/Rixmerz/livespec/releases/tag/v0.3.0 (apunta al
commit `40a2cfc`).

**Branch v0.4-p0-release-hygiene** (PR #1) tiene P0 + P1 + P2 + P3 cocinados:
- P0: CHANGELOG.md retroactivo + fix CI (uv venv en vez de --system, era
  PEP 668 sobre `/usr` en Ubuntu)
- P1: scoped resolution para TS/JS/Go/Ruby/PHP. `call_target_and_leftmost`
  ahora lee `receiver`/`scope`/`object`. Edge weight=1.0 cross-file en 5
  lenguajes nuevos.
- P2: `find_dead_code`, `audit_coverage`, `find_orphan_tests` (+3 tools, 26
  → 29). `did_you_mean` en errores Symbol-not-found (5 sites). Watcher
  atexit cleanup.
- P3: README + CHANGELOG actualizados.

Tests: 51 → 69 default. CI verde en HEAD del branch.

---

## 3a. Estado previo: v0.3 cerrado

**Commits en main (top-down, más reciente primero):**
```
40a2cfc v0.3 P2: markdown RF import + Ruby/PHP + property tests + memory bench + CI + code://
c848d7b v0.3 P1: git_diff_impact + embeddings smoke + delete_requirement + watch flag
2d557fb v0.3 P0: close 4 agent-loop friction gaps
9abc6ff Batch C: large fixture + bench suite + file watcher; revert P1.3 to persistent refs
9ebf8b0 Batch B: stateless multi-tenant + tool consolidation 25 -> 20
3d28759 Batch A: regression tests + indexer + matcher + signature drift
21ba9d1 P0: correctness + honesty pass for v0.2
48e9c14 feat: use_workspace tool for runtime workspace switching
df55874 fix: incremental re-index lost edges from unchanged files
6d0b91c feat(docs): dual-mode doc generation (caller_supplied | sampling)
2d3287e fix: edges wiped on idempotent re-index; FTS5 scores broken
0275563 feat: complete Phases 4-6 (RAG, doc generation, polish)
b465fa7 feat: bootstrap livespec-mcp (Phases 0-3)
```

**Métricas:**
- 26 tools MCP (lista completa en README sección "Tools (26)")
- 53 tests (51 default + 2 con marker `embeddings`)
- 8 lenguajes con extractor probado: Python, Go, Java, JS, TS, Rust, Ruby, PHP
- 8 lenguajes declarados pero sin tests: C, C++, C#, Kotlin, Swift, Scala, Ruby+PHP **YA testeados** ✅
- bench/results-baseline.json con perf real de `requests` repo (745 sym, 2092 edges, 356ms cold, 5ms warm, 25ms partial)

**Footguns G1-G4 cerrados:**
- G1 auto-scan dentro de `index_project` → traza no se cae sola
- G2 migration consume `_migration_state.needs_reextract` → stats correctos post-upgrade
- G3 `_is_infrastructure` heurística → `get_state`/`register`/dunders/1-line wrappers fuera del top de PageRank por default (opt-in con `include_infrastructure=True`)
- G4 `symbol_ref.scope_module` para Python → edges weight 1.0 cuando target en imports, 0.5 sólo fallback

**Killer feature entregada:** `git_diff_impact(base_ref, head_ref)` → changed files → callers → RFs → suggested tests. Smoke contra HEAD~1 de este repo: 7 archivos / 60 símbolos / 46 callers / 3 test files sugeridos. **Esta es la herramienta a destacar en cualquier demo.**

---

## 4. Pendiente: v0.8 phases (orden A.0 → B → A → C, decidido)

**Trigger:** ROADMAP §4 + commit `b6a3e8b`. Battle-test ANTES de curation
porque tier list es opinion-based (ROADMAP §6 self-admit).

### v0.8 P0 — Quick wins (½-1 día)

Construir antes del battle-test para que entren en el log. Todos viven
en `tools/analysis.py` (alias semánticos sobre `analyze_impact`) y
`tools/requirements.py` (composite tools).

- **`get_symbol_source(qname, workspace=None)`** — body extraction sin
  pasar por `get_symbol_info(detail='full')`. Devuelve `{qname, source,
  start_line, end_line, file}`. Cache hit si symbol no cambió por
  body_hash.
- **`who_calls(qname, max_depth=1, workspace=None)`** — alias agentic
  de `analyze_impact(target_type='symbol', target=qname, direction='backward', max_depth)`.
  Devuelve sólo callers, no el payload completo de impact.
- **`who_does_this_call(qname, max_depth=1, workspace=None)`** — idem
  forward direction.
- **`quick_orient(qname, workspace=None)`** — composite: símbolo +
  5 top callers + 5 top callees + linked RFs + first-line docstring.
  Reemplaza 3-4 calls separadas con 1.

Tests: agregar `tests/test_quick_wins.py` con 4 happy paths + 4 edge
cases (qname no existe → `did_you_mean`, symbol sin body, etc.).

### v0.8 P1 — Battle-test instrumentation (½-1 día)

Middleware en `server.py` que envuelve cada tool dispatch:

```python
{
    "tool_name": str,
    "args_redacted": dict,  # paths/secrets stripped
    "result_chars": int,
    "latency_ms": int,
    "agent_followed_up_with": str | None,  # next tool call name
    "result_cited_in_final_answer": bool,  # filled post-session
    "session_id": str,
    "workspace": str,
    "ts": ISO8601,
}
```

Output a `.mcp-docs/agent_log.jsonl`. `result_cited_in_final_answer`
se llena vía side-channel (manual annotation post-session, o heurística
por overlap de qnames entre tool result y agent's text output).

Tests: invariante "todo dispatch produce ≥1 log line", redacción de
paths absolutos, no logs de calls fallidos antes del middleware.

### v0.8 P2 — Battle-test execution (1-2 días)

5 codebases medium-sized + 3-5 sessions cada uno = 15-25 logs.

| Codebase | Lang | Tasks |
|----------|------|-------|
| Django (subset) | Python | feature, bugfix, refactor |
| Next.js boilerplate | TS | feature, bugfix, refactor |
| a large Rust monorepo (subset) | Rust | feature, bugfix, refactor |
| ? | ? | elegir en sesión |
| ? | ? | elegir en sesión |

Output: `docs/AGENT_USAGE_DATA.md` con números reales reemplazando las
especulaciones de ROADMAP §2.

### v0.8 P3 — Curation pass data-driven (½-1 día)

Cuando el log dice qué se usó y qué no:

1. **Drop deprecated v0.6 aliases** (`link_requirement_to_code`,
   `link_requirements`, `unlink_requirements`,
   `get_requirement_dependencies`). Sin necesidad de data — promesa.
2. **Drop tier-4 decididos** (5 tools): `list_files`, `rebuild_chunks`,
   `start_watcher`, `stop_watcher`, `watcher_status`.
3. **`get_index_status` + `get_project_overview` → resources**
   (`project://index/status`, `project://overview`).
4. **Plugin auto-detect en `server.py`**:
   - At startup, query `SELECT COUNT(*) FROM rf` y `... FROM doc`.
   - Si > 0, register plugin tools dinámicamente.
   - `LIVESPEC_PLUGINS` env var override.
5. **Move RF mutación tools to `tools/plugins/rf.py`** (10 tools).
6. **Move docs management to `tools/plugins/docs.py`** (3 tools).
7. **Validar contra log**: cualquier tool nunca llamada en 15+ sessions
   se marca como candidato a drop o plugin. Opt-in para v0.9.

### v0.8 P4 — Pitch alignment (½ día)

1. **README headline** → "local-first code intelligence for AI agents
   — call graph, impact analysis, RF↔code traceability". RF como
   diferenciador, NO "(optional)".
2. **`docs/AGENT_QUICKSTART.md`** — primer flow de un agente cold:
   ```
   index_project()
   propose_requirements_from_codebase()
   find_symbol("MyThing")
   get_symbol_info("module.MyThing", detail="full")
   get_requirement_implementation("RF-042")
   analyze_impact(target_type="symbol", target="...")
   git_diff_impact()
   ```
3. **Performance section** del README con números Django and large Rust monorepos/the workflow runner +
   guidance "para repos > 30K símbolos, summary_only=True default".
4. **Sección "agent vs human user"** explícita.

### v0.8 P7 — Cut v0.8.0

- CHANGELOG promote [Unreleased] → [0.8.0]
- pyproject.toml version bump
- README tool count + roadmap row
- HANDOFF.md §3 update
- `git tag -a v0.8.0 -m "..."` + push
- `gh release create v0.8.0`

**Total estimado v0.8: 4-6 días enfocados.**

---

## 5. Convenciones de la sesión

### Caveman ultra mode
Activado al inicio de sesión vía hook. Drop articles/filler/pleasantries. Fragmentos OK. Patrón: `[thing] [action] [reason]. [next step].` Code/commits/security en lenguaje normal.

### Commits
Formato (ver commits anteriores):
```
v0.X PN: short-summary

Detailed multi-paragraph body explaining each subtask, what changed,
why, and any tradeoffs. Test counts at the bottom.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
```
- Pasar el mensaje vía HEREDOC (multilinea correcto)
- Push después de cada batch (P0/P1/P2)
- Pre-commit hook valida (no skipear con `--no-verify`)

### Tests
- `uv run pytest -q` corre 51 tests (sin embeddings)
- `uv run pytest -m embeddings` corre 2 más (necesita extras instalados; ya están en este venv)
- `uv run pytest -m "not embeddings"` para skipear explícito
- Property tests: `uv run pytest tests/test_properties.py -v`
- Test debe pasar antes de commit. Si falla, fix before commit, NO commit con `--no-verify`.

### Auto mode
Si el flag está activo, ejecutar continuamente sin pedir confirmación para cosas reversibles. Pausar para acciones destructivas (force push, drop tables, rm -rf).

### Plan mode
Sólo si el usuario lo pide explícitamente o es una tarea de research. Para implementación incremental, ir al código directo.

### Memoria persistente
Sin entradas relevantes para este proyecto. Si hace falta guardar algo entre sesiones, usar `~/.claude/projects/-Users-juanpablodiaz-my-projects-livespec-mcp/memory/`.

---

## 6. Cómo continuar — receta paso a paso

```bash
cd <repo>

# 1. Ver estado actual
git status
git log --oneline -5
# Esperado: HEAD = b6a3e8b "docs: align CLAUDE.md + ROADMAP.md..."

# 2. Verificar que tests siguen verdes
uv run pytest -q -m "not embeddings"      # 118 tests
uv run pytest -m embeddings                # 2 tests (~30s primera vez)

# 3. Próxima fase: v0.8 P0 (quick wins). Ver §4 arriba.

# 4. Crear tasks via TaskCreate, marcarlos in_progress al empezar

# 5. Para cada tarea:
#    - leer archivo objetivo
#    - hacer cambio mínimo
#    - correr test específico
#    - si pasa: marcar completed, seguir
#    - si falla: fix antes de avanzar

# 6. Cada batch coherente -> 1 commit
git add -A
git commit -m "$(cat <<'EOF'
v0.8 Pn: short-summary

Detailed body...

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
git push

# 7. Si tocás MCP server code, el cliente Claude Code necesita /mcp reconnect
#    para cargar los cambios (proceso largo-running, no auto-reload).
```

---

## 7. Mapa de archivos críticos

```
livespec-mcp/
├── HANDOFF.md                                    # (este archivo)
├── README.md                                     # 26 tools, 8 langs, migration table v0.1→v0.2
├── pyproject.toml                                # deps: fastmcp, tree-sitter, networkx, xxhash
│                                                 # extras: [dev]=pytest+hypothesis+psutil, [embeddings]
├── fastmcp.json                                  # MCP entrypoint declaration
├── .github/workflows/ci.yml                      # GitHub Actions: matrix py3.10/11/12 + embeddings job
├── bench/
│   ├── run.py                                    # subprocess clone + index + RSS sampling
│   ├── README.md
│   └── results-baseline.json                     # requests repo baseline
├── src/livespec_mcp/
│   ├── server.py                                 # FastMCP() + register all
│   ├── config.py                                 # Settings dataclass
│   ├── state.py                                  # multi-tenant LRU cache + use_workspace
│   ├── prompts.py                                # 7 user-facing slash-commands
│   ├── resources.py                              # project://, doc://, code://
│   ├── domain/
│   │   ├── languages.py                          # EXT_LANGUAGE map + parser cache
│   │   ├── extractors.py                         # _py_extract (ast) + _ts_extract (tree-sitter)
│   │   ├── indexer.py                            # walk + xxh3 cache + symbol_ref + resolve
│   │   ├── graph.py                              # NetworkX load + PageRank pure-fallback
│   │   ├── matcher.py                            # 2-level @rf: parser with negation guard
│   │   ├── md_rfs.py                             # markdown spec parser
│   │   ├── rag.py                                # AST chunking + FTS5 + sqlite-vec + RRF
│   │   └── watcher.py                            # watchdog wrapper + per-workspace registry
│   ├── storage/
│   │   ├── schema.sql                            # current schema (project, file, symbol, edge,
│   │   │                                         #   symbol_ref with scope_module, rf, rf_symbol,
│   │   │                                         #   doc with sig+body hashes, chunk + FTS5 +
│   │   │                                         #   vec0 virtual tables, _migration_state)
│   │   └── db.py                                 # connect + _migrate_v1_to_v2 + reextract flag
│   └── tools/
│       ├── indexing.py                           # use_workspace, index_project (force, watch),
│       │                                         #   get_index_status, list_files
│       ├── analysis.py                           # find_symbol, get_symbol_info, get_call_graph,
│       │                                         #   analyze_impact, get_project_overview,
│       │                                         #   git_diff_impact, _is_infrastructure
│       ├── requirements.py                       # CRUD + link + scan + import_md + delete
│       ├── search.py                             # search (hybrid) + rebuild_chunks (embed flag)
│       ├── docs.py                               # generate_docs (3 modes) + list_docs (only_stale)
│       │                                         #   + export_documentation
│       └── watcher.py                            # start/stop/status
└── tests/
    ├── conftest.py                               # sample_repo fixture (4 files Python)
    ├── fixtures/                                 # python, javascript, typescript, go, java,
    │                                             #   rust, ruby, php — 8 langs
    ├── test_indexing.py                          # baseline integration tests
    ├── test_phase456.py                          # RAG + docs + search
    ├── test_extractors.py                        # 8 langs parametrized
    ├── test_regressions.py                       # 4 prior bugs locked in
    ├── test_large_repo.py                        # 100+ symbol procedural fixture
    ├── test_watcher.py                           # filesystem watcher
    ├── test_git_diff.py                          # P1.1
    ├── test_md_import.py                         # P2.1
    ├── test_properties.py                        # 4 hypothesis properties
    └── test_embeddings.py                        # marker `embeddings`, skip if extras missing
```

---

## 8. Estado completo v0.8 + lo que sigue

P0 + P1 + P2 (3 sessions + 11 fixes + wire validation) + P3a + P3b-prep
**HECHOS y mergeados a main**. P3 main pass desbloqueado.

1. ✅ **P0 quick wins** — `0db55a8`. 4 tools + 9 tests.
2. ✅ **P1 instrumentation** — `bab89ba`. Middleware + 5 tests.
3. ✅ **P2 prep** — `fd6b39c`. Analyzer + skeleton.
4. ✅ **P3a alias drop** — `08315bc`. −4 aliases v0.6 (breaking).
5. ✅ **P3b prep** — `770be36`. Resource paridad + helpers compartidos.
6. ✅ **P2 sesiones 01-03** — `f7384e0` + `44a0dc4` + `af4f3db`. 40 calls,
   3 codebases, surfacearon 11 bugs.
7. ✅ **P2 fixes #1-11** — `bc8ba1d` + `c14e8d4` + `a8daf0d` + `2956bcc`.
   Todos los bugs de battle-test cerrados.
8. ✅ **P2 wire validation** — `e40a693`. find_dead_code 18→0 false
   positives en livespec-mcp.
9. 🟢 **P3 main pass** — desbloqueado. Detalle item-by-item en §3
   ("Lo que queda de v0.8"). Items 1-2 son non-breaking, items 3-5
   son breaking changes que requieren OK explícito.
10. ⏳ **P4 pitch alignment** — README headline + AGENT_QUICKSTART.md
    + sección perf. Detalle en §3.
11. ⏳ **P7 cut v0.8.0** — CHANGELOG promote, pyproject bump, tag,
    release. Detalle en §3.

**Lo que NO va en v0.8:**

- Features nuevas (incluso `pre-flight token budget` y `search_by_signature`).
- HTTP transport (compromete local-first).
- LLM-assisted RF refinement sobre B2 (deferred desde v0.7, sigue deferred).
- `_resolve_refs` targeted re-walk (deferred desde v0.7, sigue deferred).
- mkdocs site (deferred desde v0.5).

---

## 9. Estado de la sesión actual al momento de escribir esto

- Working tree: clean (todo committed y pushed)
- Branch: main, sincronizado con origin/main en `2956bcc`
- Último commit: `v0.8 P2 fix #11: nested-fn closure callback detection`
- Tests: **150/150** default (sin embeddings).
  `uv run pytest -q -m "not embeddings"`.
- Wire-count tools: 39 (39 canonical, sin deprecated).
- Schema: v7 (sin migration nueva en v0.8 a este punto).
- MCP server local: si pasaste el último ciclo `/mcp` reconnect, está
  corriendo `2956bcc`. Para confirmar: `mcp__livespec__find_dead_code({})`
  contra livespec-mcp debería dar `count: 0`. Si da más, el proceso
  está corriendo binario viejo — `/mcp` reconnect.
- Archivos nuevos en v0.8 (todos commiteados):
  - `src/livespec_mcp/instrumentation.py` (middleware)
  - `bench/agent_log_analyze.py` (P2 analyzer)
  - `docs/AGENT_USAGE_DATA.md` (P2 data — 40 calls / 3 sessions / tier signal)
  - `tests/test_quick_wins.py`, `test_instrumentation.py`,
    `test_agent_log_analyze.py`
  - `tests/fixtures/python/same_name_fanout/` (resolver fix #1 fixture)
- Memoria persistente (sin cambios):
  - `feedback_workflow_main_direct.md` (push directo a main, no PRs)
  - `project_stakeholder_posture.md` (RFs first-class, agent UX es el producto)
- Logs JSONL acumulados (P2 data):
  - `<third-party-repo>/.mcp-docs/agent_log.jsonl` (sesión 01)
  - `<repo>/.mcp-docs/agent_log.jsonl` (sesión 02 + validaciones)
  - `<demo-repo>/.mcp-docs/agent_log.jsonl` (sesión 03)
  - Re-correr aggregate: `uv run python bench/agent_log_analyze.py <ws1> <ws2> <ws3>`

---

## 10. Cuando reanude el agente

1. **Confirmar contexto** leyendo este archivo + `git log --oneline -5`.
   Esperado: HEAD = `2956bcc v0.8 P2 fix #11: nested-fn closure callback detection`.
2. **Verificar tests verdes** con `uv run pytest -q -m "not embeddings"` (150).
3. **Si MCP no está corriendo `2956bcc`**: pedir al user `/mcp` reconnect
   antes de testear. Sanity check: `find_dead_code` debe dar `count: 0`
   sobre livespec-mcp.
4. **Default next step**: iniciar **P3 main pass**. La data de P2 ya
   validó las decisiones de tier — ver §3 "Lo que queda de v0.8".
   Orden recomendado:
   - **P3.1 Plugin auto-detect** (no-breaking, framework primero) →
     crea `tools/plugins/rf.py` y `tools/plugins/docs.py`, queda vacíos,
     server.py registra condicional por DB state. Tests verifying
     conditional registration. **Implementar este primero ANTES de mover
     tools** porque sin plugin framework, mover tools rompe agentes
     existentes.
   - **P3.2 Tool→resource deprecation** (no-breaking) — marcar
     `get_index_status` deprecado, NO drop hasta v0.9.
   - **P3.3 Drops tier-4** (BREAKING, requiere OK del user) — 8 tools:
     `list_files`, `start_watcher`, `stop_watcher`, `watcher_status`,
     `rebuild_chunks`, `get_call_graph`, `get_symbol_info`, `search`.
   - **P3.4 Move RF mutation** (BREAKING, requiere OK) — 11 tools a
     `plugins/rf.py`.
   - **P3.5 Move docs tools** (BREAKING, requiere OK) — 3 tools a
     `plugins/docs.py`.
5. **Si el user pide saltarse P3 y avanzar a P4/P7 directo**:
   factible — la data ya validó que los items P3.3-P3.5 son drops/moves
   correctos. Pero es 1 release de breaking changes en lugar de 2
   (v0.8 = curation, v0.9 = drop deprecated). Decisión del user.
6. Si user pide nuevas features, declinar — v0.8 es ciclo de curación,
   no de adición. Excepción: bug fixes correctness (P2 fixes #1-11
   fueron exactamente eso).

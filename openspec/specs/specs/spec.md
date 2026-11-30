# Specs Specification

## Purpose

The `specs` capability of livespec (dogfood OpenSpec SSoT).

## Requirements

### Requirement: Spec↔code traceability

The livespec MCP server SHALL ensure that the system SHALL parse `@spec:` annotations, support Spec CRUD and Spec↔symbol links, and maintain a Spec→Spec dependency graph.

#### Scenario: Annotation scan

- **WHEN** code contains `@spec:auth-user-login` and that Spec exists
- **THEN** `scan_spec_annotations` creates or refreshes Spec↔symbol links

#### Scenario: Several annotations on one line

- **WHEN** one comment line carries more than one `@spec:<id>` token
- **THEN** every token that names a Spec is linked, each with its own verb and confidence

#### Scenario: Annotated top-level const or route registration

- **WHEN** a TS/JS comment with an `@spec:` annotation sits above a module-level `const`, or above a `x.get/post/put/patch/delete/use(...)` registration
- **THEN** the const, or the registration (named `<receiver> <VERB> <path>`), is a symbol the Spec links to

#### Scenario: Registered slug id in the verb scan

- **WHEN** `scan_annotation_verbs` meets `@spec:<id>` and `<id>` is a registered Spec id of the workspace
- **THEN** it is not reported as `token_shape`

### Requirement: OpenSpec (Fission-AI) interoperability

The livespec MCP server SHALL ensure that the system SHALL import/export OpenSpec trees (`sync_openspec` / `export_openspec`), model scenarios and change deltas, validate with `validate_openspec`, and support apply/archive change lifecycle.

#### Scenario: Strict validate on dogfood tree

- **WHEN** the repo has an `openspec/` directory with requirements and scenarios
- **THEN** `validate_openspec(strict=True)` reports valid with zero requirement/scenario errors

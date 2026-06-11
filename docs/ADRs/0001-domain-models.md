# ADR 0001 — Domain Model

**Date:** 2026-05-08
**Updated:** 2026-06-09
**Status:** Accepted

---

## Context

PIPES needs a stable vocabulary of entities, their relationships, and an identifier scheme
that is human-readable across the API, web UI, and CLI.

---

## Decision

### Concepts & Entities

> **Note:** "PIPES project" (lowercase) refers to the full set of entities together created in PIPES, not just the `project` entity kind.

All domain entities are stored as rows in `Entity` + `EntityVersion` in `pipes/domain`. The `kind`
field on `Entity` identifies the concept; the `family` field identifies which contrib package
defines its schema and validator (see ADR 0006).

**Default family entity kinds (`family="default"`):**

| Kind | Description |
|------|-------------|
| `project` | Top organizing entity of a PIPES project |
| `project_run` | Subdivision of a project (a phase of work) |
| `model` | Simulation model configured under a project run |
| `dataset` | Output produced by a model |
| `task` | Operation defined on one or more datasets |
| `cosimulation` | Multi-model scenario grouping models with execution dependencies |

**Ingestion records:**

| Model | Description |
|-------|-------------|
| `ConfigRecord` | Config file (TOML, JSON, or YAML) — one of two ingestion paths into the entity graph |
| `DiagramRecord` | ReactFlow diagram drawn by user — second ingestion path via drag-and-drop |

**Catalog:**

| Model | Description |
|-------|-------------|
| `CatalogEntry` | Versioned, immutable snapshot of a specific `EntityVersion` at publication time. Any entity kind can be published to the catalog. |

**Access control:**

| Model | Description |
|-------|-------------|
| `AccessRole` | Permission level — Viewer (1), Contributor (2), Editor (3), Admin (4) |
| `AccessGroup` | Named, reusable group of users bound to resources |
| `GroupMembership` | Through model for group membership; assigns a role to each member within the group |
| `GroupResourceBinding` | Binds a group (and its members' roles) to a specific resource via GenericFK |
| `UserResourceBinding` | Direct user-to-resource binding; used only for creator auto-binding on resource creation |

**User:**

| Model | Description |
|-------|-------------|
| `User` | Django user registered via the web interface |

### Topology & Relationships

| From | Cardinality | To | Notes |
|------|-------------|-----|-------|
| `User` | creates | `ConfigRecord` or `DiagramRecord` | Two ingestion paths to create entities |
| `User` | member of (with role) | `AccessGroup` | via `GroupMembership`; role applies to all resources the group is bound to |
| `AccessGroup` | bound to | any resource | via `GroupResourceBinding`; one group may be bound to multiple resources |
| `ConfigRecord` | creates (M2M) | `Entity` | `ConfigRecord.entities` tracks all entities created on submit |
| `DiagramRecord` | shows (M2M) | `Entity` | `DiagramRecord.entities` tracks all entities on the canvas |
| `Entity` | 1 → 1+ | `EntityVersion` | All metadata stored in versioned snapshots |
| `Entity` | source → target | `Entity` | via `EntityRelationship`; forms a DAG |
| `EntityVersion` | 0 → 1+ | `CatalogEntry` | Specific version snapshots published to catalog |
| `project` | 1 → 0+ | `project_run` | via `EntityRelationship` |
| `project_run` | 1 → 0+ | `model` | via `EntityRelationship` |
| `model` | 1 → 0+ | `dataset` | via `EntityRelationship` |

### Domain Layers

**User Interaction** — Web (Django templates), REST API, CLI
- Config file ingestion via `ConfigRecord` (TOML, JSON, or YAML)
- ReactFlow diagram editing via `DiagramRecord` (drag-and-drop entity creation)

**Application Backend** — Django
- Authentication and authorization
- Input validation via Pydantic v2 schemas in `pipes/family/contrib/<family>/schemas/`
- ReactFlow JSON serialization and validation before save
- Business logic validation (e.g. entity date ranges)

**Data Storage** — PostgreSQL
- All domain entity data in `Entity`, `EntityVersion`, `EntityRelationship` tables
- `EntityVersion.metadata` is a `JSONField` validated against Pydantic schemas
- `schema_version` field routes to the correct Pydantic schema class for re-validation

PIPES does not execute models or interact with external tools. Modelers run their models in their
own environments and report results back to PIPES as metadata records.

---

## Consequences

- `Entity`, `EntityVersion`, `EntityRelationship` in `pipes/domain` are the core domain models. All domain data lives in these three tables.
- `Entity.kind` (e.g. `"project"`, `"project_run"`, `"model"`) and `Entity.family` (e.g. `"default"`) together drive schema and validator lookup.
- `CatalogEntry` in `pipes/catalog` is the catalog mechanism. Any entity kind can be published to the catalog.
- `Person` and `Team` are descriptive metadata stored in `EntityVersion.metadata` JSON, not queryable Django models.

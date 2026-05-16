# ADR 0001 — Domain Model

**Date:** 2026-05-08
**Status:** Accepted

---

## Context

PIPES needs a stable vocabulary of entities, their relationships, and an identifier scheme
that is human-readable across the API, web UI, and CLI.

---

## Decision

### Concepts & Entities

> **Note:** "PIPES project" (lowercase) refers to the full set of entities together created in PIPES, not just the `Project` entity.

| Entity | Description | Catalog Counterpart |
|--------|-------------|-------------------|
| `ConfigRecord` | Project config file (JSON, TOML, or YAML) — one of two ingestion paths | — |
| `DiagramRecord` | ReactFlow diagram drawn by user — second ingestion path via drag-and-drop | — |
| `Project` | Top organizing entity of a PIPES project; carries a full hierarchy | `CatalogProject` |
| `IntakeRecord` | Links a `ConfigRecord` or `DiagramRecord` to a created PIPES resource for provenance tracking (lives in `pipes/intake`) | — |
| `Phase` | Subdivision of a Project; one default Phase is created with each Project | — |
| `Model` | Simulation model configured under a Phase | `CatalogModel` |
| `Cosimulation` | Multi-model scenario grouping Models with execution dependencies | — |
| `ModelRun` | Execution record of a given Model | — |
| `CosimulationRun` | Execution record of a given Cosimulation | — |
| `Dataset` | Output produced by a ModelRun | `CatalogDataset` |
| `Task` | Operation defined on one or more Datasets (transform, visualize, QA) | — |
| `User` | Django user registered via the web interface | — |
| `Organization` | Group of Users under an org unit | — |
| `AccessRole` | Permission level (Viewer/Contributor/Editor/Admin) assigned per group membership or direct binding | — |
| `AccessGroup` | Named, reusable group of users bound to resources | — |
| `GroupMembership` | Through model for `AccessGroup.users`; assigns a role to each member within the group | — |

Catalog entities (`CatalogProject`, `CatalogModel`, `CatalogDataset`) are user-submitted, flat
reference records — they carry a subset of their live counterpart's attributes and have no
downstream hierarchy. They are kept as separate Django apps because their schema shape is
fundamentally different from the live entities. Creators control visibility (public or private).
Importing copies the catalog record's attributes into the live entity as a one-time snapshot;
the two records are independent after that.

### Topology & Relationships

| From | Cardinality | To | Notes |
|------|-------------|-----|-------|
| `User` | 1 → 1+ | `Project` | User owns one or more Projects |
| `User` | ingest via | `ConfigRecord` or `DiagramRecord` | Two paths to create a Project |
| `User` | many ↔ many | `Organization` | |
| `User` | member of (with role) | `AccessGroup` | via `GroupMembership`; role applies to all resources the group is bound to |
| `AccessGroup` | 1 → 1+ | any resource | via `GroupResourceBinding`; one group may be bound to multiple resources |
| `Project` | 1 → 1+ | `Phase` | One default Phase created on Project creation |
| `Phase` | 1 → 1+ | `Model` | |
| `Cosimulation` | 1 → 1+ | `Model` | Groups Models with execution dependencies |
| `Cosimulation` | 1 → 1+ | `CosimulationRun` | |
| `Model` | 1 → 1+ | `ModelRun` | |
| `ModelRun` | 1 → 0+ | `Dataset` | May also produce a set of parameters |
| `Task` | operates on | `Dataset` | Task types: transform, visualize, QA |
| `CatalogProject` | importable into | `Project` | |
| `CatalogModel` | importable into | `Model` | |
| `CatalogDataset` | importable into | `Dataset` | |

### Domain Layers

**User Interaction** — Web (Django templates), REST API, CLI
- Config file ingestion via `ConfigRecord` (JSON, TOML, or YAML)
- ReactFlow diagram editing via `DiagramRecord` (drag-and-drop project creation)

**Application Backend** — Django
- Authentication and authorization
- Input validation via Pydantic v2 schemas
- ReactFlow JSON serialization and validation before save
- Business logic validation (e.g. ModelRun dates must fall within the parent Model's date range)

**Data Storage** — PostgreSQL
- Validated domain data persisted in Django `JSONField`
- Each record carries a `schema_version` field used to route to the correct Pydantic schema class

PIPES does not execute models or interact with external tools. Modelers run their models in their
own environments and report results (ModelRuns, Datasets) back to PIPES as metadata records.

### Entity Abbreviation

All domain models use a human-readable abbreviation.

| Prefix | Entity |
|--------|--------|
| `CS` | ConfigRecord (Config Source) |
| `DS` | DiagramRecord (Diagram Source) |
| `CP` | Catalog Project |
| `CM` | Catalog Model |
| `CD` | Catalog Dataset |
| `P` | Project |
| `p` | Phase |
| `M` | Model |
| `m` | ModelRun |
| `C` | Cosimulation |
| `c` | CosimulationRun |
| `H` | Handoff |
| `D` | Dataset |
| `t` | Task |
| `U` | User |
| `AG` | Access Group |
| `AR` | Access Role |
| `GM` | Group Membership |
| `GB` | Group Resource Binding |

---

## Consequences

- `Person` and `Team` are descriptive metadata stored in `Project.metadata` JSON, not queryable Django apps.
- Catalog apps remain separate from live entity apps due to fundamentally different schema shapes.

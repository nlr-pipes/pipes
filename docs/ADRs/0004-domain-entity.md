# ADR 0004 — Domain Entity Graph

**Date:** 2026-05-20
**Updated:** 2026-05-21, 2026-06-09, 2026-06-11, 2026-06-30, 2026-10-07, 2026-11-06
**Status:** Accepted

---

## Context

PIPES defines domain concepts as a generic entity graph, making the application
concept-agnostic at the storage layer. All domain concepts — whether from the `default`
family or a contributed family (e.g. `ifac`) — are rows in `Entity`, `EntityVersion`, and
`EntityRelationship`. Both `config` and `diagram` interact with these tables as their
shared source of domain truth.

Key design goals:

1. **Family-agnostic storage.** Teams using a different vocabulary (e.g. IFAC: "Use Case",
   "Tool", "Dataset") use the same domain tables with a different `family` value on `Entity`.
   No forking or name-mapping required.

2. **Config and diagram share domain state.** `ConfigRecord` and `DiagramRecord` are both
   interfaces into the same entity graph — a change made via config is immediately visible
   in the diagram and vice versa.

3. **Unified catalog.** Any entity kind can be published to the catalog as a versioned,
   immutable `CatalogItem` snapshot.

---

## Decision

### 1. New `pipes/domain` App

A new Django app `pipes/domain` owns all core domain models. It is a pure data layer —
models, migrations, and traversal queries. No views, no templates.
Both `config` and `diagram` depend on it; it depends on neither.

```
pipes/
└── domain/
    ├── models.py       # Entity, EntityVersion, EntityRelationship
    ├── admin.py
    ├── migrations/
    └── queries.py      # downstream(), upstream(), reachability_check()
```

ReactFlow serialization (`serialize_diagram`) lives in `pipes/diagram/utils.py` — it is
diagram app logic that happens to read domain models, not domain logic itself.

### 2. Core Domain Models

```python
class Entity(models.Model):
    family  = CharField(max_length=100)
    # Validator family that owns this entity's schema and validation logic.
    # e.g. "default", "ifac"
    # Must match a directory under pipes/family/contrib/<family>/

    kind    = CharField(max_length=100)
    # Concept name within the family.
    # e.g. "project", "project_run", "model" (default family)
    # e.g. "use_case", "tool", "dataset" (ifac family)

    name    = CharField(max_length=255)
    # Denormalised from EntityVersion.metadata["name"].
    # Updated whenever metadata["name"] is changed (on save, not only on version publish).
    # Used for listings and diagram node labels without requiring a JOIN to EntityVersion.

    created_at  = DateTimeField(auto_now_add=True)
    created_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        indexes = [
            models.Index(fields=['family', 'kind']),
        ]

    @property
    def current_version(self):
        return self.versions.filter(is_current=True).first()


class EntityVersion(models.Model):
    entity      = ForeignKey(Entity, on_delete=models.CASCADE, related_name='versions')
    version     = PositiveIntegerField()
    # Monotonically increasing per entity. v1 is the first version.

    schema_version = CharField(max_length=20, default='v1')
    # Version string shared by both the schema and validator used to create this snapshot.
    # e.g. "v1", "v2"
    # Combined with entity.family and entity.kind, identifies the Pydantic schema used.
    # Schema and validator always share the same version string — they are not versioned
    # independently. A new schema_version means both schema and validator changed together.

    metadata    = JSONField()
    # Validated against the schema at schema_version.
    # Mutable — saved directly on diagram edit or config re-submission.
    # A new EntityVersion row is created only on explicit user publish action.

    is_current  = BooleanField(default=True)
    # Exactly one EntityVersion per Entity has is_current=True at any time.
    # Creating a new version sets is_current=True on the new row and
    # False on all previous rows for that entity.

    created_at  = DateTimeField(auto_now_add=True)
    created_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    note        = TextField(blank=True)
    # Describes what changed in this version.

    class Meta:
        unique_together = [('entity', 'version')]
        indexes = [
            models.Index(fields=['entity', 'is_current']),
        ]


class EntityRelationship(models.Model):
    source  = ForeignKey(Entity, on_delete=models.PROTECT, related_name='outgoing_relationships')
    target  = ForeignKey(Entity, on_delete=models.PROTECT, related_name='incoming_relationships')
    label   = CharField(max_length=100, blank=True, default='')
    # Describes the semantic relationship between source and target.
    # Config-created relationships use the controlled vocabulary in §5a.
    # Diagram-created relationships may use any string set by the user.
    # Relationships point to Entity, not EntityVersion — they are version-agnostic.
    # An entity stays in the same graph position across all its versions.

    created_at  = DateTimeField(auto_now_add=True)
    created_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        unique_together = [('source', 'target')]
        # One relationship per source→target pair. Label is a property of that edge, not a discriminator.
        indexes = [
            models.Index(fields=['source', 'label']),
            models.Index(fields=['target', 'label']),
        ]
```

### 3. EntityVersion Versioning

Versioning on `EntityVersion` is **explicit and user-initiated**. A new `EntityVersion` is a
deliberate user action — "publish v2" — not triggered automatically by saves.
Graph structure (relationships) is version-agnostic — all versions of an entity share
the same position in the graph.

**Version lifecycle:**
- Creating an entity creates `EntityVersion(version=1, is_current=True)`.
- **Saving metadata** (via diagram edit, config submission, or pipeline attribute panel Apply
  per ADR 0015) mutates `EntityVersion.metadata` directly on the current version. No new row
  is created on save. A future versioning ADR will introduce new-row-on-Apply behavior.
- **Publishing a new version** (explicit user action on the entity detail page): sets
  `is_current=False` on all existing `EntityVersion` rows for that entity, creates
  `EntityVersion(version=N+1, is_current=True)` with a copy of the current metadata as a
  starting point. The user may add a `note` describing what changed.
- The diagram always renders `is_current=True` versions by default. Viewing a specific
  historical version is a future feature.

**What versioning is not:** versioning is not an audit log of every save. It is a
deliberate publication of a named state — "v2 of this model, with updated date ranges."
Automatic change history is out of scope for this ADR.

### 4. Graph Is a DAG

The entity graph is a **directed acyclic graph (DAG)**. Cycles are not expected and must
not be introduced. The application enforces this at write time: before creating an
`EntityRelationship`, a reachability check confirms that `target` cannot already reach
`source` through any existing path. PostgreSQL recursive CTEs are used for this check
and for all traversal queries.

```sql
-- Downstream traversal (find all descendants of a root entity)
WITH RECURSIVE downstream AS (
    SELECT target_id AS entity_id
    FROM domain_entityrelationship
    WHERE source_id = %(root)s
    UNION ALL
    SELECT er.target_id
    FROM domain_entityrelationship er
    JOIN downstream d ON er.source_id = d.entity_id
)
SELECT * FROM domain_entity WHERE id IN (SELECT entity_id FROM downstream);

-- Upstream traversal (find all ancestors of a root entity)
WITH RECURSIVE upstream AS (
    SELECT source_id AS entity_id
    FROM domain_entityrelationship
    WHERE target_id = %(root)s
    UNION ALL
    SELECT er.source_id
    FROM domain_entityrelationship er
    JOIN upstream u ON er.target_id = u.entity_id
)
SELECT * FROM domain_entity WHERE id IN (SELECT entity_id FROM upstream);
```

These traversals underpin impact analysis during update validation (deferred to a future
ADR) and diagram subgraph queries.

**`queries.py` API:**

```python
def downstream(entity: Entity) -> QuerySet[Entity]:
    # Returns all entities reachable from entity via outgoing relationships.
    # Used by: diagram (subgraph render), access control (inherited permissions).

def upstream(entity: Entity) -> QuerySet[Entity]:
    # Returns all entities that can reach entity via outgoing relationships.
    # Used by: access control (resolve inherited permissions from ancestors).

def reachability_check(source: Entity, target: Entity) -> bool:
    # Returns True if target can already reach source through any existing path.
    # Used by: config and diagram before creating a new EntityRelationship,
    # to enforce the DAG invariant (reject if True — would introduce a cycle).

def ancestors_with_bindings(entity: Entity, user: User) -> QuerySet[Entity]:
    # Returns all ancestor entities (via upstream()) that have a GroupResourceBinding
    # or UserResourceBinding for the given user.
    # Used by: access control to resolve inherited permissions.
```

All functions use PostgreSQL recursive CTEs. Results are QuerySets — lazy and chainable by callers.

### 5. Config and Diagram as Dual Interfaces

`ConfigRecord` and `DiagramRecord` are both interfaces into the domain entity graph —
neither owns domain data.

```
ConfigRecord (raw text)        DiagramRecord (layout JSON)
      ↓ parse + validate               ↓ decompose
      ↓                                ↓
  Entity + EntityVersion                      ↓
  + EntityRelationship  ←──── single source of truth
      ↑                                ↑
      ↑ generate skeleton              ↑ serialize nodes + edges
ConfigRecord (read)            DiagramRecord (read)
```

**Write path — Config → Domain:**
1. `ConfigRecord` stores raw TOML/JSON/YAML text (audit + re-validation).
   `ConfigRecord.family` is selected by the user in the UI at creation time (e.g. `"default"`, `"ifac"`)
   and stored on the record. It determines which family's schema and validator are used on submit.
   This mirrors `DiagramRecord.family`.
2. Submit is only allowed when `ConfigRecord.status` is not `submitted` — re-submission of an already-submitted config is rejected. Update via config is deferred to a future ADR.
3. On submit, `config` parses and validates via `registry/<family>`.
4. `ValidationResult.resources` contains the validated entity tree.
5. The submit path creates `Entity` + `EntityVersion(v1)` + `EntityRelationship` rows.
6. Every `Entity` created by the submit is added to `ConfigRecord.entities` (M2M). This
   covers all entities in the submitted tree — root and all downstream. Navigation from
   config → entities and entity → configs goes through this M2M.

**Write path — Diagram → Domain:**
1. User edits the ReactFlow diagram (add/remove nodes, draw edges, edit metadata).
2. New nodes added to the canvas are not persisted immediately — they exist only in frontend
   state until the user saves (lazy write).
3. New nodes carry a prefixed temporary ID (e.g. `"new_<uuid>"`) generated by the frontend.
   Existing entities carry their real `Entity` PK as the node ID.
4. On save, the frontend posts the full ReactFlow JSON to the `diagram` save endpoint.
5. The backend reconciles the payload:
   - Nodes with a real PK → existing entities: update layout, sync metadata if changed
   - Nodes with `"new_"` prefix → create `Entity` + `EntityVersion(v1)`, assign real PK
6. The backend response returns a mapping of temporary IDs → real PKs so the frontend
   can replace temporary IDs in its local state.
7. Nodes present in the previous save but absent from the new payload are permanently deleted —
   the `Entity` and all its `EntityVersion` rows are removed from the domain. This is subject
   to the PROTECT rules in §12: if the entity has downstream entities or a `CatalogItem`,
   deletion is blocked and the backend returns an error identifying which nodes could not be
   removed. The diagram save is otherwise committed; only the blocked deletions are reported.
8. Layout (positions, styles) is stored in `DiagramRecord.layout`. No domain data in `DiagramRecord`.
9. Every `Entity` on the canvas is tracked in `DiagramRecord.entities` (M2M). Navigation from
   entity → diagrams and diagram → entities goes through this M2M. This is the same pattern
   as `ConfigRecord.entities` — no separate provenance table is needed.

**Read path — Domain → Diagram:**
1. Query `Entity` + current `EntityVersion` (`is_current=True`) + `EntityRelationship`
   for the subgraph in scope.
2. Join with `DiagramRecord.layout` for visual props.
3. Serialize to ReactFlow JSON: entities → nodes, relationships → edges.

**Read path — Domain → Config skeleton:**
Skeleton generation introspects Pydantic schemas in `pipes/family/contrib/<family>/schemas/`
to produce a starter config file for the user.

### 5a. Default Family — Relationship Vocabulary

The `default` family uses a controlled vocabulary for `EntityRelationship.label`. These
labels are set by the config submission path; the diagram editor may also use them when
drawing edges between entities of known kinds.

| Source kind | Label | Target kind | Meaning |
|-------------|-------|-------------|---------|
| `project` | `_contains` | any | Generic direct ownership — project directly owns this entity (system edge, see §5b) |
| `project` | `runs` | `project_run` | A project executes one or more project runs (phases of work) |
| `project_run` | `requires` | `model` | A project run involves one or more models |
| `team` | `affiliated` | `model` | A modeling team is affiliated with a model |
| `model` | `performs` | `model_run` | A model executes one or more model runs |
| `model_run` | `produced` | `dataset` | A model run produces output datasets |
| `dataset` | `used` | `task` | A dataset is consumed/processed by a task (QAQC, transformation, visualization) |
| `person` | `member` | `team` | A person is a member of a modeling team *(planned — requires `person` Entity kind)* |
| `person` | `owns` | `project` | A person is the owner/POC of a project *(planned — requires `person` Entity kind)* |

**Notes:**

- `_contains` and labels 2–7 are created by the config submission path (both web and API). Labels 8–9
  (`person` relationships) are planned — `person` is currently embedded metadata in
  `TeamSchema.members` and `ProjectSchema.owner`, not an Entity kind. When `person`
  is introduced as an Entity kind in a future ADR, these two relationship types will be
  created by the submission path alongside the others.
- The label vocabulary is a convention, not enforced by a DB constraint. Unknown labels
  from diagram edges are stored as-is.
- Direction follows the semantic: `project runs project_run` means the project is the
  source and the run is the target.

### 5b. System Edge Label Convention

Labels prefixed with `_` are **system/infrastructure edges** — written by application code, not by users. They carry no domain semantic meaning and serve as generic graph primitives.

| Label | Meaning |
|-------|---------|
| `_contains` | Direct ownership: source entity directly owns the target entity. Used to scope child entities (e.g. teams, datasets, tasks) under a project without implying any operational relationship. Query pattern: `downstream(project).filter(kind='team')` finds all teams directly owned by a project. |

System edges coexist with semantic edges in `EntityRelationship` — they are traversed by `downstream()` and `upstream()` CTEs identically to semantic edges. The `_` prefix is a naming convention, not a DB-level distinction.

**Rationale for `_contains`:** Entities like `team`, `dataset`, and `task` may be created directly under a project before any operational lineage (models, runs) exists. A direct ownership edge allows `downstream()` traversal to find all project-scoped entities regardless of whether they have semantic relationships yet. This pattern is canonical in graph databases (Neo4j uses `CONTAINS`, Gremlin uses `contains`) and avoids a parallel ownership mechanism (e.g. a FK on `Entity`). Adding new entity kinds under a project requires no schema changes — only writing a `_contains` edge on creation.

### 6. DiagramRecord Revised

`DiagramRecord` stays in `pipes/diagram`. It stores the full serialized ReactFlow JSON
from `useReactFlow().toObject()` in its `data` field. Domain data (entities, relationships)
is read from `Entity`/`EntityVersion`/`EntityRelationship`; `data` stores the complete
ReactFlow state including node positions, edge styles, and viewport.

```python
class DiagramRecord(models.Model):
    name     = CharField(max_length=255)
    family   = CharField(max_length=100)
    # Required. The validator family this diagram belongs to. e.g. "default", "ifac".
    # No default — must be set explicitly on creation.

    entities = ManyToManyField("domain.Entity", blank=True)
    # Explicit set of entities on this canvas. Managed by the diagram save endpoint:
    # added when a node is saved, removed when a node is deleted from the canvas.

    data = JSONField(default=dict)
    # Full serialized ReactFlow JSON from useReactFlow().toObject():
    # {
    #   "nodes": [...],      ← node positions, types, and data
    #   "edges": [...],      ← edge connections and styles
    #   "viewport": {...}    ← zoom and pan state
    # }
    # On first visit (data empty): backend assembles initial nodes/edges from domain
    # tables; frontend runs elkjs layout and saves result via toObject().
    # On subsequent visits: data is loaded directly into ReactFlow via
    # setNodes/setEdges/setViewport.

    created_at  = DateTimeField(auto_now_add=True)
    created_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    updated_at  = DateTimeField(auto_now=True)
    updated_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
```

**Node palette:** The diagram editor dynamically loads the available node kinds for the diagram's `family` from the `FamilyKind` table at open time. This gives the frontend the list of `kind` values to offer in the palette (e.g. `"project"`, `"project_run"`, `"model"` for `family="default"`). No palette config is baked into the frontend.

The ReactFlow serialization assembles the initial diagram on first load (when `data` is empty):

```python
# pipes/diagram/utils.py

def serialize_diagram(diagram: DiagramRecord) -> dict:
    # Always use current versions; entity scope derived from diagram.entities M2M
    entity_ids = list(diagram.entities.values_list('id', flat=True))
    versions = EntityVersion.objects.filter(
        entity_id__in=entity_ids,
        is_current=True,
    ).select_related('entity')
    relationships = EntityRelationship.objects.filter(
        source_id__in=entity_ids,
        target_id__in=entity_ids,
    ).values()
    stored = diagram.data
    nodes_layout = stored.get('nodes', {}) if stored else {}
    edges_layout = stored.get('edges', {}) if stored else {}

    nodes = [
        {
            "id": str(v.entity_id),
            "type": v.entity.kind,
            "position": {
                "x": nodes_layout.get(str(v.entity_id), {}).get("x", 0),
                "y": nodes_layout.get(str(v.entity_id), {}).get("y", 0),
            },
            "data": {**v.metadata, "_version": v.version},
        }
        for v in versions
    ]
    edges = [
        {
            "id": str(r["id"]),
            "source": str(r["source_id"]),
            "target": str(r["target_id"]),
            "label": r["label"],
            **edges_layout.get(str(r["id"]), {}),
        }
        for r in relationships
    ]
    return {"nodes": nodes, "edges": edges}
```

### 7. Family + Kind → Schema + Validator Lookup

The `(family, kind)` pair on `Entity` (plus `schema_version` on `EntityVersion`) identifies
the Pydantic schema and validator class. All schemas and validators live under
`pipes/family/contrib/<family>/` (see ADR 0006).

**Directory structure:**

```
pipes/family/contrib/default/
    schemas/
        project.py       # ProjectSchema
        project_run.py   # ProjectRunSchema
        model.py         # ModelSchema
        model_run.py     # ModelRunSchema
        dataset.py       # DatasetSchema
        team.py          # TeamSchema
    validators/
        DefaultValidator.py      # orchestrator (not a BaseValidator subclass)
        ProjectValidator.py
        ProjectRunValidator.py
        ModelValidator.py
        TeamValidator.py
```

**Import path:**
```python
# entity.family="default", entity.kind="project"
from pipes.family.contrib.default.schemas.project import ProjectSchema
from pipes.family.contrib.default.schemas.project_run import ProjectRunSchema

# entity.family="ifac", entity.kind="use_case"
from pipes.family.contrib.ifac.schemas.usecase import UseCaseSchema
```

The `Family.validator` field on the `Family` DB model stores the Python dotted path to the
top-level validator class (e.g. `"pipes.family.contrib.default.validators.DefaultValidator"`).
`get_validator_class(family)` in `pipes/family/utils.py` loads it dynamically at runtime.

An `EntityVersion` always records which `schema_version` was used, so historical records
can be re-validated against the exact schema they were created with even after newer versions
have been introduced.

### 8. Concept Mapping (Default ↔ IFAC Example)

Different families use different names for equivalent concepts. The mapping is
documentation, not enforced by PIPES:

| PIPES Default | IFAC | Role in graph |
|---|---|---|
| `project` | `use_case` | Root entity |
| `project_run` | — | Phase/stage of a project |
| `model` | `tool` | Computational unit |
| `model_run` | — | A single execution of a model |
| `dataset` | `dataset` | Data artifact produced by a model run |
| `task` | — | Operation defined on one or more datasets |
| `team` | — | Modeling team affiliated with a model |
| `person` | — | Individual person *(planned)* |

IFAC entities have `family="ifac"` and `kind="use_case"`, `"tool"`, etc.
They coexist in the same tables as default entities with no conflict.

### 9. Catalog — Versioned Snapshots of EntityVersion

Catalog entries are versioned, immutable snapshots of a specific `EntityVersion` at the
moment of publication. They live in `pipes/catalog`.

```python
class CatalogItem(models.Model):
    entity_version = ForeignKey(
        "domain.EntityVersion",
        on_delete=models.PROTECT,
        related_name="catalog_entries",
    )
    # The specific myproject version being published.
    # e.g. publishing EntityVersion(entity=model_A, version=2) as catalog v1.

    entity = ForeignKey(
        "domain.Entity",
        on_delete=models.CASCADE,
        related_name="catalog_entries",
    )
    # Denormalised from entity_version.entity for use in unique_together and ordering.
    # Must always equal entity_version.entity — enforced in save().

    catalog_version = PositiveIntegerField()
    # Monotonically increasing per entity. Independent of EntityVersion.version.
    # e.g. entity myproject v3 published as catalog v2.

    published_at = DateTimeField(auto_now_add=True)
    published_by = ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='+'
    )
    note         = TextField(blank=True)
    # Release notes for this catalog publication.

    class Meta:
        unique_together = [('entity', 'catalog_version')]
        ordering = ['entity', '-catalog_version']
```

**Publication rules:**
- Publishing snapshots a specific `EntityVersion` — the `Entity` and `EntityVersion`
  rows are never modified.
- `CatalogItem` rows are immutable after creation.
- Deleting an `EntityVersion` is blocked (`PROTECT`) if a `CatalogItem` references it.
- Catalog listing filters by `entity_version__entity__family` and
  `entity_version__entity__kind`. Latest catalog version per entity is the default view.

### 10. Provenance via M2M

Provenance is tracked directly on the source records:

```python
# ConfigRecord gains an entities M2M (all entities created by this config)
class ConfigRecord(models.Model):
    ...
    entities = ManyToManyField("domain.Entity", blank=True, related_name="config_records")

# DiagramRecord already has entities M2M (all entities on this canvas) — unchanged
class DiagramRecord(models.Model):
    ...
    entities = ManyToManyField("domain.Entity", blank=True, related_name="diagrams")
```

Both M2M relationships use auto-created through tables (no extra fields needed on the
association). The M2M covers all entities — root and all downstream — so no traversal
from a root is required to discover what a config or diagram produced.

When an `Entity` is deleted, Django auto-removes it from all M2M relationships. A
`post_delete` signal on `Entity` checks each affected `ConfigRecord`/`DiagramRecord`:
if `entities.count() == 0` after the deletion, it writes a deletion note to the record's
`note` field (e.g. `"Last ingested entity deleted on 2026-05-21"`). This note gates
deletion of `SUBMITTED` records — see ADR 0005 §10.

### 11. Access Control on Domain Entities

`GroupResourceBinding` (ContentType + GenericFK) supports three bindable resource types:

| Resource | Semantics |
|---|---|
| `Entity` | Covers all `EntityVersion` rows for that entity; access automatically extends to all downstream entities (phases, models, datasets) via downstream CTE traversal |
| `ConfigRecord` | Covers that specific config record |
| `DiagramRecord` | Covers that specific diagram |

**Per-entity access:** Access is bound to any `Entity` row regardless of `kind`. A group can be bound at the project level, phase level, or any other entity. Each entity gets its own explicit group bindings — there is no standing "access all entities of a kind" scope.

**Auto-binding on submit:** When a `ConfigRecord` is submitted and creates new `Entity` rows, the submitter is automatically bound as Admin via `UserResourceBinding` on each created entity. The submitter then explicitly adds `GroupResourceBinding` rows to share with others.

**Downstream inheritance:** Access bound to an `Entity` automatically covers all entities reachable via downstream CTE traversal from that entity. The access check for any entity is: "does the caller have a binding on this entity, or on any ancestor entity reachable upstream?"

**Independent binding scopes:** `ConfigRecord` and `DiagramRecord` bindings are independent of `Entity` bindings. A user may have access to a config but not yet the entity it created (before submission), or access to an entity but not the diagram that rendered it. The one exception: for a `catalog_model`/`catalog_dataset` `ConfigRecord`, a `GroupResourceBinding` added or revoked on the record mirrors onto every `Entity` in `record.entities`, and vice versa — see ADR 0012 §7a.

### 12. Entity Deletion Rules

Deletion of an `Entity` is blocked in two cases:

- **Related entities exist** — `EntityRelationship.source` and `EntityRelationship.target` are both `PROTECT`. Deletion is blocked if the entity appears as either a source or target in any relationship. All relationships involving the entity must be removed first.
- **CatalogItem exists** — if any `CatalogItem` references an `EntityVersion` of this entity, deletion is blocked (`PROTECT`). Published catalog entries are immutable anchors.

When an `Entity` is deleted (after all blocks are cleared), Django auto-removes it from
`ConfigRecord.entities` and `DiagramRecord.entities` M2M. A `post_delete` signal then
checks each affected source record: if `entities.count() == 0`, the deletion note is
written. The source record remains as a historical artifact.

---

## Consequences

- `pipes/domain` is a Django app added to `INSTALLED_APPS` with no views or templates.
- `Entity`, `EntityVersion`, `EntityRelationship` are the core domain models.
  All domain data lives in these three tables.
- `Entity.kind` names the concept — e.g. `"project"`, `"project_run"`, `"use_case"`.
- `EntityRelationship` uses `source`/`target`/`label` — neutral naming covers both
  hierarchical and lateral flow edges. Config-created relationships use the controlled
  vocabulary defined in §5a. Diagram-created relationships use any user-supplied label.
  Relationships are version-agnostic: all versions of an entity share the same graph position.
- `DiagramRecord` stores layout only; domain data is read from `domain` tables.
  Diagram always renders `is_current=True` `EntityVersion` by default.
- `config` writes to `Entity`/`EntityVersion`/`EntityRelationship` on submit.
- Both `config` and `diagram` import from `pipes.domain`.
- Changes via config are immediately visible in the diagram and vice versa.
- Traversal queries use PostgreSQL recursive CTEs. The graph is a DAG — cycles rejected
  at write time.
- New domain concepts require no Django model changes — only a new family directory under
  `pipes/family/contrib/` (see ADR 0006).
- Provenance is tracked via `ConfigRecord.entities` M2M and `DiagramRecord.entities` M2M.
- `pipes/catalog` holds `CatalogItem` which links to a specific `EntityVersion`.
- Update validation (DAG traversal for impact analysis, ReactFlow highlighting) is
  deferred to a future ADR.

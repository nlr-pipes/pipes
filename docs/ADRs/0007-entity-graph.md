# ADR 0007 — Domain Entity Graph

**Date:** 2026-05-20
**Updated:** 2026-05-20 (added EntityVersion for explicit workspace versioning;
Entity.kind replaces Entity.entity_type; CatalogEntry links to EntityVersion;
DiagramRecord renders is_current=True version by default;
catalogproject/catalogmodel/catalogdataset apps retired;
schema_version on EntityVersion; schema+validator share same version string;
versioned schema/validator directory structure in intake/contrib;
EntityRelationship.parent/child/role renamed to source/target/label)
**Status:** Accepted

---

## Context

PIPES currently defines domain concepts as separate Django apps — `project`, `phase`,
`model`, `modelrun`, `dataset`, `task`, etc. Each app has its own Django model whose
`metadata` JSONField holds the structured domain data validated by a Pydantic schema.
Parent-child relationships are expressed as hard-coded FKs between those models.

This design has three problems:

1. **It is PIPES-specific.** A team using a different vocabulary (e.g. IFAC: "Use Case",
   "Tool", "Dataset") cannot reuse the domain apps. They must either fork PIPES or map
   their concepts to PIPES names — an artificial constraint.

2. **Config and diagram are disconnected.** `ConfigRecord` stores raw text;
   `DiagramRecord` stores a ReactFlow JSON blob. There is no shared representation —
   a change made via config is not reflected in the diagram, and vice versa.

3. **Catalog is fragmented.** `catalogproject`, `catalogmodel`, `catalogdataset` are
   separate tables for one concept — a published reference entry. Any entity can be
   published to the catalog as a versioned, immutable snapshot.

This ADR redesigns the domain layer around a generic entity graph, making PIPES
concept-agnostic at the storage layer. All domain concepts — whether PIPES default or
contributed (IFAC, etc.) — become rows in `Entity`, `EntityVersion`, and
`EntityRelationship`. Both `configloader` and `diagrambuilder` interact with these tables
as their shared source of domain truth.

---

## Decision

### 1. New `pipes/domain` App

A new Django app `pipes/domain` owns all core domain models. It is a pure data layer —
models, migrations, traversal queries, and serializers. No views, no templates.
Both `configloader` and `diagrambuilder` depend on it; it depends on neither.

```
pipes/
└── domain/
    ├── models.py       # Entity, EntityVersion, EntityRelationship
    ├── admin.py
    ├── migrations/
    ├── queries.py      # downstream(), upstream(), reachability_check()
    └── serializers.py  # to/from ReactFlow JSON, to/from config dict
```

### 2. Core Domain Models

```python
class Entity(models.Model):
    family  = CharField(max_length=100)
    # Validator family that owns this entity's schema and validation logic.
    # e.g. "default", "ifac"
    # Must match a directory under pipes/intake/contrib/<family>/

    kind    = CharField(max_length=100)
    # Concept name within the family.
    # e.g. "project", "phase", "model" (default family)
    # e.g. "use_case", "tool", "dataset" (ifac family)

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
    # Combined with entity.family and entity.kind, gives the full lookup path:
    #   Schema:    pipes.intake.contrib.{family}.schemas.{kind}.{schema_version}
    #   Validator: pipes.intake.contrib.{family}.validators.{kind}.{schema_version}
    # Schema and validator always share the same version string — they are not versioned
    # independently. A new schema_version means both schema and validator changed together.

    metadata    = JSONField()
    # Validated against the schema at schema_version.
    # Immutable after creation.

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
    source  = ForeignKey(Entity, on_delete=models.CASCADE, related_name='outgoing_relationships')
    target  = ForeignKey(Entity, on_delete=models.CASCADE, related_name='incoming_relationships')
    label   = CharField(max_length=100)
    # Semantic meaning of the connection.
    # e.g. "phase_of", "model_of", "data_flows_to", "depends_on"
    # Relationships point to Entity, not EntityVersion — they are version-agnostic.
    # An entity stays in the same graph position across all its versions.

    created_at  = DateTimeField(auto_now_add=True)
    created_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        unique_together = [('source', 'target', 'label')]
        indexes = [
            models.Index(fields=['source', 'label']),
            models.Index(fields=['target', 'label']),
        ]
```

### 3. Entity Versioning

Versioning on `Entity` is **explicit and metadata-only**. A new version is a deliberate
user action — it snapshots the current metadata and increments the version number.
Graph structure (relationships) is version-agnostic — all versions of an entity share
the same position in the graph.

**Version lifecycle:**
- Creating an entity creates `EntityVersion(version=1, is_current=True)`.
- Creating a new version: sets `is_current=False` on all existing versions for that
  entity, creates `EntityVersion(version=N+1, is_current=True)`.
- `metadata` on an `EntityVersion` is immutable after creation.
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

### 5. Config and Diagram as Dual Interfaces

`ConfigRecord` and `DiagramRecord` are both interfaces into the domain entity graph —
neither owns domain data.

```
ConfigRecord (raw text)        DiagramRecord (layout JSON)
      ↓ parse + validate               ↓ decompose
      ↓                                ↓
  Entity + EntityVersion               ↓
  + EntityRelationship  ←──── single source of truth
      ↑                                ↑
      ↑ generate skeleton              ↑ serialize nodes + edges
ConfigRecord (read)            DiagramRecord (read)
```

**Write path — Config → Domain:**
1. `ConfigRecord` stores raw TOML/JSON/YAML text (audit + re-validation).
2. On submit, `configloader` parses and validates via `intake/contrib/<family>`.
3. `ValidationResult.resources` contains the validated entity tree.
4. The submit path creates `Entity` + `EntityVersion(v1)` + `EntityRelationship` rows.
5. `IntakeRecord` links the `ConfigRecord` to the root `Entity` created.

**Write path — Diagram → Domain:**
1. User edits the ReactFlow diagram (add/remove nodes, draw edges, edit metadata).
2. On save, the frontend posts the ReactFlow JSON to the `diagrambuilder` save endpoint.
3. The endpoint decomposes JSON into `Entity`/`EntityVersion`/`EntityRelationship` upserts
   and stores only visual layout (positions, styles) in `DiagramRecord.layout`.
4. `DiagramRecord` stores no domain data — only `x`, `y`, and visual props per node/edge.

**Read path — Domain → Diagram:**
1. Query `Entity` + current `EntityVersion` (`is_current=True`) + `EntityRelationship`
   for the subgraph in scope.
2. Join with `DiagramRecord.layout` for visual props.
3. Serialize to ReactFlow JSON: entities → nodes, relationships → edges.

**Read path — Domain → Config skeleton:**
`SkeletonView` (in `intake`) introspects Pydantic schemas to generate a config skeleton
from a `ConfigTemplate`. See ADR 0006 §13.

### 6. DiagramRecord Revised

`DiagramRecord` stays in `pipes/diagrambuilder` but is revised — it stores only the
visual layout overlay. Domain data is read from `Entity`/`EntityVersion`/`EntityRelationship`.

```python
class DiagramRecord(models.Model):
    name    = CharField(max_length=255)
    layout  = JSONField(default=dict)
    # Structure:
    # {
    #   "nodes": {"<entity_id>": {"x": 0, "y": 0, "width": 200, ...}},
    #   "edges": {"<relationship_id>": {"animated": false, "style": {}, ...}}
    # }
    # Keys are entity/relationship PKs. Domain data is read from domain app tables.
    # Diagram always renders is_current=True EntityVersion for each entity.

    created_at  = DateTimeField(auto_now_add=True)
    created_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
    updated_at  = DateTimeField(auto_now=True)
    updated_by  = ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name='+')
```

The ReactFlow serialization assembles the full diagram on read:

```python
# pipes/domain/serializers.py

def serialize_diagram(diagram: DiagramRecord, entity_ids: list[int]) -> dict:
    # Always use current versions
    versions = EntityVersion.objects.filter(
        entity_id__in=entity_ids,
        is_current=True,
    ).select_related('entity')
    relationships = EntityRelationship.objects.filter(
        source_id__in=entity_ids,
        target_id__in=entity_ids,
    ).values()
    layout = diagram.layout

    nodes = [
        {
            "id": str(v.entity_id),
            "type": v.entity.kind,
            "position": {
                "x": layout.get("nodes", {}).get(str(v.entity_id), {}).get("x", 0),
                "y": layout.get("nodes", {}).get(str(v.entity_id), {}).get("y", 0),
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
            **layout.get("edges", {}).get(str(r["id"]), {}),
        }
        for r in relationships
    ]
    return {"nodes": nodes, "edges": edges}
```

### 7. Family + Kind + Schema Version → Schema + Validator Lookup

The `(family, kind, schema_version)` tuple on `EntityVersion` is the full key used to
look up the Pydantic schema and validator class in `intake/contrib`. Schema and validator
always share the same version string — they are not versioned independently.

**Directory structure** (versioned by subdirectory):

```
pipes/intake/contrib/default/
    schemas/
        project/
            v1.py    # ProjectSchemaV1
            v2.py    # ProjectSchemaV2 — added when schema evolves
        phase/
            v1.py
        model/
            v1.py
    validators/
        project/
            v1.py    # ProjectValidatorV1
            v2.py    # ProjectValidatorV2
        phase/
            v1.py
        model/
            v1.py
```

**Lookup path:**
```python
# Schema:    pipes.intake.contrib.{family}.schemas.{kind}.{schema_version}
# Validator: pipes.intake.contrib.{family}.validators.{kind}.{schema_version}

# Examples:
# entity.family="default", entity.kind="project", schema_version="v1"
from pipes.intake.contrib.default.schemas.project.v1 import ProjectSchemaV1
from pipes.intake.contrib.default.validators.project.v1 import ProjectValidatorV1

# entity.family="ifac", entity.kind="use_case", schema_version="v1"
from pipes.intake.contrib.ifac.schemas.use_case.v1 import UseCaseSchemaV1
```

An `EntityVersion` always records which `schema_version` was used, so historical records
can be re-validated or re-interpreted against the exact schema they were created with —
even after newer versions have been introduced.

### 8. Concept Mapping (Default ↔ IFAC Example)

Different families use different names for equivalent concepts. The mapping is
documentation, not enforced by PIPES:

| PIPES Default | IFAC | Role in graph |
|---|---|---|
| project | use_case | root entity |
| phase | — | (no equivalent) |
| model | tool | computational unit |
| dataset | dataset | data artifact |
| task | — | (no equivalent) |

IFAC entities have `family="ifac"` and `kind="use_case"`, `"tool"`, etc.
They coexist in the same tables as default entities with no conflict.

### 9. Catalog — Versioned Snapshots of EntityVersion

Catalog entries are versioned, immutable snapshots of a specific `EntityVersion` at the
moment of publication. They live in `pipes/catalog`, replacing `catalogproject`,
`catalogmodel`, and `catalogdataset`.

```python
class CatalogEntry(models.Model):
    entity_version = ForeignKey(
        "domain.EntityVersion",
        on_delete=models.PROTECT,
        related_name="catalog_entries",
    )
    # The specific workspace version being published.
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
    # e.g. entity workspace v3 published as catalog v2.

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
- `CatalogEntry` rows are immutable after creation.
- Deleting an `EntityVersion` is blocked (`PROTECT`) if a `CatalogEntry` references it.
- Catalog listing filters by `entity_version__entity__family` and
  `entity_version__entity__kind`. Latest catalog version per entity is the default view.

### 10. `IntakeRecord` Target Updated

`IntakeRecord` in `pipes/intake` currently links a `ConfigRecord` to a `Project`.
The target becomes `Entity`:

```python
# Before: IntakeRecord → target: Project (via ContentType)
# After:  IntakeRecord → target: Entity (direct FK)

class IntakeRecord(models.Model):
    ...
    target_entity = ForeignKey(
        "domain.Entity",
        on_delete=models.SET_NULL,
        null=True,
        related_name="intake_records",
    )
```

### 11. Migration Strategy

Existing domain apps are not deleted immediately. Migration happens in phases:

**Phase 1 — Additive:** `pipes/domain` is added. Existing domain apps remain unchanged.
New config submissions dual-write to both old tables and new `Entity`/`EntityVersion` rows.

**Phase 2 — Cutover:** All reads switch to `Entity`/`EntityVersion`/`EntityRelationship`.
Old domain app tables become read-only legacy.

**Phase 3 — Cleanup:** Old domain app models and tables are removed. Domain apps
(`project`, `phase`, `model`, etc.) become views/templates/URLs only, or are consolidated.

---

## Consequences

- `pipes/domain` is a new Django app added to `INSTALLED_APPS` with no views or templates.
- `Entity`, `EntityVersion`, `EntityRelationship` replace per-concept domain models.
  All domain data lives in three tables instead of many.
- `Entity.kind` names the concept — e.g. `"project"`, `"phase"`, `"use_case"`.
- `EntityRelationship` uses `source`/`target`/`label` (not `parent`/`child`/`role`) —
  neutral naming covers both hierarchical edges (`phase_of`) and lateral flow edges
  (`data_flows_to`). Relationships are version-agnostic: all versions of an entity
  share the same graph position.
- `DiagramRecord` is revised to store layout only; domain data read from `domain` tables.
  Diagram always renders `is_current=True` `EntityVersion` by default.
- `configloader` writes to `Entity`/`EntityVersion`/`EntityRelationship` on submit.
- Both `configloader` and `diagrambuilder` import from `pipes.domain`.
- Changes via config are immediately visible in the diagram and vice versa.
- Traversal queries use PostgreSQL recursive CTEs. The graph is a DAG — cycles rejected
  at write time.
- New domain concepts require no Django model changes — only a new family directory under
  `pipes/intake/contrib/`.
- `IntakeRecord` target changes from `Project` to `Entity`.
- `pipes/catalog` is revised — `catalogproject`, `catalogmodel`, `catalogdataset` retired;
  replaced by `CatalogEntry` which links to a specific `EntityVersion`.
- Existing domain app models are migrated in phases — see §11.
- Update validation (DAG traversal for impact analysis, ReactFlow highlighting) is
  deferred to a future ADR.

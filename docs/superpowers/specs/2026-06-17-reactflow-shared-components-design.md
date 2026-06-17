# ReactFlow Shared Components Refactor

**Date:** 2026-06-17
**Status:** Approved

## Problem

`project-run-pipeline/ProjectRunPipelineViewer.jsx` currently imports `AttributePanel` and `ModelNode` directly from `../project-pipeline/`, creating a cross-bundle dependency. Additionally, `ELK_OPTIONS`, `ARROW_MARKER`, `EDGE_DEFAULTS`, and `applyElkLayout` are duplicated verbatim in both viewer files.

## Goal

Move all shared code into `src/common/` so neither viewer imports from the other's directory. No behavioral changes — pure structural refactor.

## New Directory Structure

```
reactflow/src/
  common/
    AttributePanel.jsx         ← moved from project-pipeline/
    layout.js                  ← new: shared ELK constants + applyElkLayout
    nodes/
      BaseNode.jsx             ← moved from project-pipeline/nodes/
      DatasetNode.jsx          ← moved
      ModelNode.jsx            ← moved
      ModelRunNode.jsx         ← moved
      ProjectNode.jsx          ← moved
      ProjectRunNode.jsx       ← moved
      TaskNode.jsx             ← moved
      TeamNode.jsx             ← moved
  project-pipeline/
    index.jsx                  ← unchanged
    ProjectPipelineViewer.jsx  ← update imports to ../common/...
  project-run-pipeline/
    index.jsx                  ← unchanged
    ProjectRunPipelineViewer.jsx ← update imports to ../common/...
```

## Files Changed

| File | Action |
|------|--------|
| `project-pipeline/AttributePanel.jsx` | Move → `common/AttributePanel.jsx` |
| `project-pipeline/nodes/BaseNode.jsx` | Move → `common/nodes/BaseNode.jsx` |
| `project-pipeline/nodes/DatasetNode.jsx` | Move → `common/nodes/` |
| `project-pipeline/nodes/ModelNode.jsx` | Move → `common/nodes/` |
| `project-pipeline/nodes/ModelRunNode.jsx` | Move → `common/nodes/` |
| `project-pipeline/nodes/ProjectNode.jsx` | Move → `common/nodes/` |
| `project-pipeline/nodes/ProjectRunNode.jsx` | Move → `common/nodes/` |
| `project-pipeline/nodes/TaskNode.jsx` | Move → `common/nodes/` |
| `project-pipeline/nodes/TeamNode.jsx` | Move → `common/nodes/` |
| `common/layout.js` | New — exports `ELK_OPTIONS`, `ARROW_MARKER`, `EDGE_DEFAULTS`, `applyElkLayout` |
| `project-pipeline/ProjectPipelineViewer.jsx` | Update imports, remove duplicated ELK code |
| `project-run-pipeline/ProjectRunPipelineViewer.jsx` | Update imports, remove duplicated ELK code |

## `common/layout.js` Interface

```js
export const ELK_OPTIONS = { ... };
export const ARROW_MARKER = { ... };
export const EDGE_DEFAULTS = { ... };
export async function applyElkLayout(nodes, edges) { ... }
```

Both viewers import: `import { ELK_OPTIONS, ARROW_MARKER, EDGE_DEFAULTS, applyElkLayout } from '../common/layout';`

## Constraints

- No behavioral changes — logic is identical, only file locations change.
- No webpack config changes — entry points (`projectPipeline`, `projectRunPipeline`) stay the same.
- All nodes live together in `common/nodes/` regardless of which viewer uses them.
- `project-pipeline/nodes/` directory is removed entirely after the move.

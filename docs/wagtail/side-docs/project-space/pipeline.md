# SideDoc — Pipeline

- **Page type:** SideDoc
- **Title:** Pipeline
- **Slug:** `help-pipeline`
- **Attach to URL names:** `entity_pipeline`
- **Reached from:** a project's left sidebar → **Pipeline**

---

The **Pipeline** page draws the whole project as a diagram: the project, its runs, models, model runs, datasets, tasks, and teams, connected by their relationships. PIPES lays it out automatically the first time.

## Reading the diagram

- Each **node** is a record, colored by kind, with a stage badge (**Planning**, **In Progress**, or **Complete**).
- Each **arrow** is a relationship: a project *runs* a run, a run *requires* a model, a model *performs* a model run, a model run *produced* a dataset, and a dataset is *used* by a task.
- Pan by dragging the background. Zoom with the scroll wheel or the on-canvas controls.

## The details panel

| You click | The panel shows |
|---|---|
| Nothing, or empty canvas | The project's own details |
| A node | That record's kind, name, and fields |
| An arrow between models | The **Handoff** list: what data passes between them, or *No handoffs defined for this edge.* |

## Editing from the pipeline

When you select a node you're allowed to edit (**Editor** or higher), an **Edit** button appears in the panel. It opens a drawer with that record's full update form:

1. Change fields, then **Review changes**.
2. Check the **Changes** and **Impacts**. Tick **I have reviewed these impacts** if there are warnings.
3. Click **Apply** and confirm. The drawer shows *Saved.*, and the node updates in place.

Close the drawer with **×** or **Esc**. Selecting a different node also closes it.

## Saving the layout

Drag nodes to arrange them. The toolbar button above the canvas shows the layout's state:

| Button | Meaning |
|---|---|
| **Saved** | Nothing to save |
| **· Unsaved** (amber) | You moved nodes. Click it to save the layout for everyone. |
| **Saving…** | Saving in progress |

> [!INFO]
> Saving the layout only stores node positions. Record changes are saved through **Edit** → **Apply**.

**Learn more:** [Project Space Guide](doc:project-space)

# SideDoc — Project Run Detail

- **Page type:** SideDoc
- **Title:** Project Run Detail
- **Slug:** `help-project-run-detail`
- **Attach to URL names:** `project_run_detail`
- **Reached from:** a project's **Runs** list → a run name

---

This page shows one project run: a scenario or study case and the models it requires. The header shows **Run:** *name*, its stage badge, and its description.

## The run pipeline

The diagram shows each **model** in the run as a node, with arrows for **handoffs**: data that one model passes to the next.

| You click | The panel shows |
|---|---|
| Nothing, or empty canvas | The run's **Overview**: **Description**, **Start**, **End**, **Notes** |
| A model node | That model's details. Users who can edit also get an **Edit** button. |
| An arrow | The **Handoff** list between the two models, or *No handoffs defined for this edge.* |

Drag nodes to rearrange them, then click **· Unsaved** to save the layout.

## Actions

| Action | Where | Minimum role |
|---|---|---|
| Add models to this run | **Add Models** → **From Config** | Contributor |
| Edit the run | **Actions** → **Update Run** | Editor |
| Delete the run | **Actions** → **Danger Zone** → **Delete Run** | Admin |

Adding models opens a new config already anchored to this run. Its **Config Context** box shows *Project → Run*.

> [!WARNING]
> **Delete Run** also deletes everything below the run. The dialog lists each kind and name under *The following downstream entities will also be deleted*. If there's nothing below the run, it says *No downstream entities — only this run will be deleted.*

**Learn more:** [Project Space Guide](doc:project-space)

# SideDoc — Model Run Detail

- **Page type:** SideDoc
- **Title:** Model Run Detail
- **Slug:** `help-model-run-detail`
- **Attach to URL names:** `project_model_run_detail`

---

A **model run** records one execution of a model. This page shows its details and the **Datasets** it produced.

The **Datasets** table shows each dataset's **Version**, **Format**, and **Description**. Click a name to open it.

## Actions

| Action | Where | Minimum role |
|---|---|---|
| Register a dataset this run produced | **Add Dataset** → **From Config** | Contributor |
| Edit the model run | **Actions** → **Edit Model Run** | Editor |
| Delete the model run | **Actions** → **Danger Zone** → **Delete Model Run** | Admin |

> [!INFO]
> A model run is **In Progress** until someone marks it **Complete** from its Edit page. It never shows *Planning*, because it records a run that already happened.

**Learn more:** [Project Space Guide](doc:project-space)

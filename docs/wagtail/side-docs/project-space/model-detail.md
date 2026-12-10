# SideDoc — Model Detail

- **Page type:** SideDoc
- **Title:** Model Detail
- **Slug:** `help-model-detail`
- **Attach to URL names:** `project_model_detail`

---

This page shows one model: its metadata, its **Affiliated Team**, and its **Model Runs**.

The **Model Runs** table lists each run of this model with its **Version**, **#Datasets** produced, and **Description**. Click a name to open it.

## Actions

| Action | Where | Minimum role |
|---|---|---|
| Record a new model run | **Model Run** → **From Config** | Contributor |
| Edit the model's details | **Actions** → **Edit Model** | Editor |
| Delete the model | **Actions** → **Danger Zone** → **Delete Model** | Admin |

> [!WARNING]
> Deleting a model deletes the model **and all its downstream records**: model runs, the datasets they produced, and the tasks that use those datasets.

> [!TIP]
> Adding the first model run moves the model's stage from **Planning** to **In Progress**.

**Learn more:** [Project Space Guide](doc:project-space)

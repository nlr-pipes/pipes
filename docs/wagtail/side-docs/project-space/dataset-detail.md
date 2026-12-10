# SideDoc — Dataset Detail

- **Page type:** SideDoc
- **Title:** Dataset Detail
- **Slug:** `help-dataset-detail`
- **Attach to URL names:** `project_dataset_detail`

---

This page shows one dataset's metadata, where it came from, and the tasks that use it.

- **Context** shows the **Project Run**, **Model**, and **Model Run** that produced this dataset. Each one is a link.
- **Tasks** lists the tasks that use this dataset, with their **Label** and **Status** (**PENDING**, **RUNNING**, **SUCCESS**, or **FAILURE**).

## Actions

| Action | Where | Minimum role |
|---|---|---|
| Add tasks that use this dataset | **Add Tasks** → **From Config** | Contributor |
| Edit the dataset | **Actions** → **Edit Dataset** | Editor |
| Delete the dataset | **Actions** → **Danger Zone** → **Delete Dataset** | Admin |

> [!WARNING]
> Deleting a dataset also deletes the tasks that use it.

**Learn more:** [Project Space Guide](doc:project-space)

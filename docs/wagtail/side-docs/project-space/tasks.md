# SideDoc — Tasks

- **Page type:** SideDoc
- **Title:** Tasks
- **Slug:** `help-tasks`
- **Attach to URL names:** `project_task_list`, `project_task_detail`

---

**Tasks** are units of work that use a dataset, such as a check-in, quality review, or transform. They sit at the end of the project chain, so no other records depend on them.

## Task list

Shows every task in the project with its **Label**, **Status**, and the **Dataset → Model Run → Model → Project Run** chain it belongs to.

## Task detail

Shows the task's metadata and a **Context** card linking to its dataset and the records above it.

| Action | Where | Minimum role |
|---|---|---|
| Edit the task | **Actions** → **Edit Task** | Editor |
| Delete the task | **Actions** → **Danger Zone** → **Delete Task** | Editor |

## Status and stage

A task's stage follows its **status**:

| Status | Stage |
|---|---|
| **PENDING** (or missing) | Planning |
| **RUNNING** or **FAILURE** | In Progress |
| **SUCCESS** | Complete |

> [!INFO]
> Once a task's status is **SUCCESS**, its key fields are locked. To edit them, change the status first.

**Learn more:** [Project Space Guide](doc:project-space)

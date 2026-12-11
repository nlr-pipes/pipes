# FullDoc — Project Space Guide

- **Page type:** FullDoc
- **Title:** Project Space Guide
- **Slug:** `project-space`
- **Docs menu name:** Project Space

---

**Project Space** is where integrated modeling projects are planned and tracked. Each project is a connected set of records, from the project itself down to the tasks that check its data.

## How a project is organized

```
Project
 └─ Project Run          (a scenario or study case; "runs")
     └─ Model            (a model the run requires; "requires")
         └─ Model Run    (one execution of the model; "performs")
             └─ Dataset  (data the model run produced; "produced")
                 └─ Task (work that uses the dataset; "used")

Team  — people who build/run models; a model names its affiliated team
```

| Record | What it represents |
|---|---|
| **Project** | The overall study, with its owner, schedule, milestones, assumptions, requirements, scenarios, and sensitivities |
| **Project Run** | One run of the study's pipeline, for example one scenario |
| **Model** | A model used in a run, with the handoffs (data passed) between models |
| **Model Run** | A specific execution of a model, with its version and settings |
| **Dataset** | An output of a model run, with its format, location, and description |
| **Task** | A unit of work on a dataset, with a status of **PENDING**, **RUNNING**, **SUCCESS**, or **FAILURE** |
| **Team** | A team with members; models can name their affiliated team |

> [!INFO]
> In the GSC family these are *Use Case*, *Scenario*, *Tool*, *Tool Run*, and *Dataset*.

## Creating records

Most records are created from **config files** (see [Config Records](doc:config-records)):

1. Start a config from the right place: **From Config** on the parent record's page.
2. Write or upload it, **Validate**, then **Submit**.
3. PIPES creates the records and links them to the parent.

One project config can describe the project together with its runs, models, handoffs, and teams. **Teams** can also be added with a form: **Teams** → **New Team**.

## Stages

Every project, run, model, model run, dataset, and task has a **stage**, shown as a colored badge:

| Kind | **Planning** | **In Progress** | **Complete** |
|---|---|---|---|
| Project | Default | A run is in progress or complete | Marked complete |
| Project Run | Default | A model is in progress or complete | Marked complete |
| Model | No model runs yet | Has a model run | Marked complete |
| Model Run, Dataset | — | Default | Marked complete |
| Task | Status **PENDING** | Status **RUNNING** or **FAILURE** | Status **SUCCESS** |

*Planning* and *In Progress* are worked out automatically. *Complete* is a decision someone makes: on the record's **Update** page, tick **Mark as Complete** and apply. While a record is Complete most of its fields are locked; to reopen it, clear the box and apply. For a task, set its status to **SUCCESS**.

## Viewing a project

Open a project from **Projects**. The project's left sidebar offers:

- **Overview:** description, owner, schedule, milestones, assumptions, requirements, scenarios, sensitivities, collaborators, and the record log
- **Runs:** the project's runs. Each run page draws its models and the handoffs between them.
- **Pipeline:** an interactive, automatically laid-out diagram of the whole project. Click a node to see or edit its details.
- **Timeline:** a Gantt chart of project, run, model, and milestone dates (**Week** / **Month** / **Year**)
- **Teams**, **Models**, **Datasets**, **Tasks:** project-wide lists, each with stage and parent chain
- **Access Groups**, **Access Roles:** who can access the project

Across all projects, **Milestones** lists upcoming and completed milestones.

## Updating a record

Open the record and choose **Actions** → **Update…** or **Edit…**. You need the **Editor** role.

1. Change the fields and click **Review changes**.
2. PIPES lists the **Changes** and their **Impacts** on related records:
   - **info:** nothing to do.
   - **warning:** tick **I have reviewed these impacts** to proceed.
   - **conflict:** not allowed. Go **Back to edit** and adjust.
3. Click **Apply** and confirm in the **Apply changes** dialog.

You can do the same from the **Pipeline** page: select a node and edit it in the side panel.

> [!TIP]
> The review protects work in progress. For example, moving a model's dates outside its tasks' dates, or changing a record that is already **Complete**, raises a warning or a conflict.

## Deleting

| Record | Who can delete | What else is deleted |
|---|---|---|
| Project | Admin | Everything in the project |
| Project Run | Admin | Its models, model runs, datasets, and tasks |
| Model | Admin | Its model runs, datasets, and tasks |
| Model Run | Admin | Its datasets and their tasks |
| Dataset | Admin | Its tasks |
| Task | Editor | Nothing else |
| Team | Admin, after its members are removed | Nothing; models keep the team name |

The confirmation dialog lists every record that will be removed.

> [!DANGER]
> Deletes cannot be undone.

## Who can do what

| Action | Minimum role on the project |
|---|---|
| View the project and its records | Viewer |
| Add models, model runs, datasets, tasks (from config) | Contributor |
| Add runs and teams; edit any record; delete tasks | Editor |
| Delete other records; manage collaborators | Admin |

# SideDoc — Configs of My Projects

- **Page type:** SideDoc
- **Title:** Configs of My Projects
- **Slug:** `help-project-config-list`
- **Attach to URL names:** `myproject_config_record_list`
- **Reached from:** Project Space left sidebar → **Configs** → **Records**

---

A **config record** is a TOML, JSON, or YAML file that describes project records: a whole project, or runs, models, model runs, datasets, or tasks to add under an existing record. This page lists every Project Space config you can access.

> [!INFO]
> Catalog model and dataset configs are **not** listed here. Find them in **Catalog Space** → **Configs** → **Models** or **Datasets**.

## Columns

| Column | Meaning |
|---|---|
| **Top Kind** | What the config creates at its top level: *Project* for a new project, or *Project Run*, *Model*, *Model Run*, *Dataset*, or *Task* for one anchored under an existing record |
| **Name** | Click to open the config |
| **Family** | The family the config validates against |
| **Format** | TOML, JSON, or YAML |
| **Status** | **Draft**, **Validated**, or **Submitted** (see below) |
| **Created By**, **Created** | Who started it, and when |

Use the search box (*Search name, config content…*) to find a config by name or by text inside it. **Clear** resets the search.

## Statuses

| Status | Meaning |
|---|---|
| **Draft** | Saved but not checked, or changed since it was last checked |
| **Validated** | Checked against the family's schema and rules, ready to submit |
| **Submitted** | The records it describes were created. The config is now read only. |

## Starting a config

There's no "new" button on this list, because a config should start from the place its records will go:

| To create… | Start from |
|---|---|
| A new project | **Projects** → **Project** → **Create Project** → **From Config** |
| Runs | The project's **Runs** page → **Run** → **From Config** |
| Models | A run's page → **Add Models** → **From Config** |
| A model run | A model's page → **Model Run** → **From Config** |
| Datasets | A model run's page → **Add Dataset** → **From Config** |
| Tasks | A dataset's page → **Add Tasks** → **From Config** |

**Learn more:** [Config Records](doc:config-records)

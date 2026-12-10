# SideDoc — New Project Config

- **Page type:** SideDoc
- **Title:** New Project Config
- **Slug:** `help-project-new-config`
- **Attach to URL names:** `myproject_config_record_create`
- **Reached from:** any **From Config** / **From Config File** / **Create Config** button in Project Space

---

Start a new config. The grey **Config Context** box at the top shows where the new records will go. Check it before you start.

## Config Context

| Box says | Meaning |
|---|---|
| **Config Context for Project** — *This config will create a new project and its entities. No parent context — this is a top-level config.* | Submitting creates a brand-new project, plus any runs, models, and teams the file describes. |
| **Config Context for** *Run / Model / Model Run / Dataset / Task*, followed by a chain such as *Project → Run → Model* | The new records are added **under the highlighted (blue) record**. The rows above it are that record's parents. |

The context comes from the button you clicked. To change it, go back and start from the right record's page.

## Fill in

1. **Name** (required): must be unique in PIPES, for example *Solar Integration Study*.
2. **Format**: **TOML**, **JSON**, or **YAML**.
3. **Content:** type in the editor, or click **Upload config file** (`.toml`, `.json`, `.yaml`, `.yml`). Uploading replaces the editor content, sets **Format** from the file extension, and fills an empty **Name** from the file name.
4. Click **Save**.

Saving creates the config as a **Draft** and opens it. Then **Validate** and **Submit** it.

**Cancel** returns to the list. If you've typed anything, PIPES asks *Discard unsaved changes?* Choose **Keep editing** or **Discard & leave**.

## Example: new project (TOML)

```toml
[project]
name = "solar_integration_study"
title = "Western Grid Solar Integration Study"
description = "Impact of high solar penetration on western grid stability."
scheduled_start = "2024-01-01"
scheduled_end = "2026-12-31"

[project.owner]
first_name = "Maria"
last_name = "Chen"
email = "maria.chen@nlr.gov"
organization = "NLR"

[[project.milestones]]
name = "Final Report"
date = "2026-11-30"
```

> [!INFO]
> The config validates against the family selected **when you create it**. Check the family selector at the top right first.

> [!TIP]
> The [Schema Reference](/docs/schemas/) lists every field for each record type and family. More in [Config Records](doc:config-records).

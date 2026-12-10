# FullDoc — Working with Config Records

- **Page type:** FullDoc
- **Title:** Working with Config Records
- **Slug:** `config-records`
- **Docs menu name:** Config Records

---

A **config record** is a structured text file, in **TOML**, **JSON**, or **YAML**, that describes records you want PIPES to create. Configs are the main way data enters PIPES, both for projects and for catalogs.

## The config lifecycle

```
Draft ──Validate──▶ Validated ──Submit──▶ Submitted
```

| Status | Meaning |
|---|---|
| **Draft** | Saved, not yet checked. You can keep editing. |
| **Validated** | PIPES checked it against the family's schema and rules, and it passed. |
| **Submitted** | PIPES created the records. The config now serves as their source. |

## Where configs come from

### Project Space

| To create… | Start from |
|---|---|
| A new project (and everything in the file) | **Projects** → **Project** → **From Config**, or **Project Space** → **From Config File** |
| Runs in an existing project | Project → **Runs** → **Run** → **From Config** |
| Models in a run | Run page → **Add Models** → **From Config** |
| A model run | Model page → **Model Run** → **From Config** |
| Datasets from a model run | Model run page → **Add Dataset** → **From Config** |
| Tasks that use a dataset | Dataset page → **Add Tasks** → **From Config** |

Starting from a record's page **anchors** the config to that record. The new records are created underneath it, and the **Config Context** box shows exactly where.

All Project Space configs are listed in **Configs** → **Records**.

### Catalog Space

| To create… | Start from |
|---|---|
| Catalog models | **Models** → **+ Model Config** (or **Add Catalog Model** on the Catalog Space page) |
| Catalog datasets | **Datasets** → **+ Dataset Config** (or **Add Catalog Dataset**) |

Catalog configs need no project context. Each catalog entry is standalone. In-progress catalog configs appear under **Draft Configs** on the Models or Datasets page.

## Writing a config

1. Open **New Config** from one of the places above.
2. Enter a **Name** and choose a **Format**.
3. Type or paste the content, or click **Upload config file…** (`.toml`, `.json`, `.yaml`, or `.yml`).
4. Click **Save**.

### Example: a project (TOML)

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
name = "Baseline Model Calibration"
description = "Calibrate baseline grid model against historical data"
date = "2024-03-31"
```

### Example: a catalog model (TOML)

```toml
[[catalog_models]]
catalog_schema = "default_catalog_model"
schema_version = "1.0"
name = "reeds"
display_name = "ReEDS Capacity Expansion Model"
type = "Capacity Expansion"
description = "Long-term capacity expansion model for the contiguous United States."

[[catalog_models.authors]]
first_name = "Pat"
last_name = "Sullivan"
email = "reeds-support@nlr.gov"
organization = "NLR"
```

One catalog config can list several `[[catalog_models]]` (or `[[catalog_datasets]]`) entries. Submitting it creates one master for each.

> [!TIP]
> The [Schema Reference](/docs/schemas/) pages, listed under **Documentation**, cover every record type in each family. They list every field, its type, and its default. Start from one of the files in the project's `example-data` folder, or ask your project coordinator for a template.

## Validating

Click **Validate**. PIPES checks:

1. **Structure:** required fields, field types, and allowed values, from the family's schema.
2. **Rules:** for example, a run's dates must fall inside its project's schedule, and names must be unique where required.

Errors appear at the top of the page under *Please fix the following errors*. Fix them and validate again. When the config passes, the status changes to **Validated**.

## Submitting

Click **Submit**. It is only enabled after a successful validation.

- **Project configs** create the project, or the records under the anchor.
- **Catalog configs** create **masters** in Catalog Space. Submitting does **not** add them to any catalog. See [Publishing to a Catalog](doc:publishing-to-a-catalog) for the next step.

After submission, change the records through their own **Edit** / **Update** pages, or **Edit master version** for catalog items. Don't change them by editing the config.

## Permissions

| Action | Minimum role on the config |
|---|---|
| View | Viewer |
| **Save**, **Validate**, **Submit**, comment | Contributor |
| Manage **Collaborators**, delete an unsubmitted config | Admin |

The person who creates a config is its Admin.

## Collaborating on a config

- **Collaborators:** Admins click **Manage** to attach an access group, so teammates can review or edit the config.
- **Comments:** discuss the config in place. Contributors and above can post, authors can edit their own comments, and Admins can delete comments. To quote part of the config in a comment, select the text in the editor and click the quote button that appears.

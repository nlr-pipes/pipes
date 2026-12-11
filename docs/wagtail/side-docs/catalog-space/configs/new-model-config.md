# SideDoc — New Model Config

- **Page type:** SideDoc
- **Title:** New Model Config
- **Slug:** `help-catalog-new-model-config`
- **Attach to URL names:** `mycatalog_model_config_record_create`
- **Reached from:** **Models** page → **+ Model Config**, or Catalog Space → **Add Catalog Model**

---

Start a config that describes one or more catalog **models** (or **Tools** in the GSC family). The banner reads **Config for Model Catalog**. Catalog entries are standalone, so no project is needed.

## Fill in

1. **Name:** a name for this config. It must be unique in PIPES, and it's how you'll find the config under **Draft Configs**.
2. **Format:** **TOML**, **JSON**, or **YAML**.
3. **Content:** type or paste in the editor, or click **Upload config file** (`.toml`, `.json`, `.yaml`, `.yml`). Uploading replaces the editor content, sets **Format** from the file extension, and fills **Name** from the file name if it's empty.
4. Click **Save**.

Saving creates the config as a **Draft** and opens it. There you can **Validate** and **Submit** it. **Cancel** leaves without saving. If you have unsaved changes, PIPES asks *Discard unsaved changes?* (**Keep editing** or **Discard & leave**).

## Minimal example (TOML)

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

Repeat the `[[catalog_models]]` block to describe several models in one config.

> [!INFO]
> The config is validated against the family selected when you **create** it. The GSC family uses a stricter tool schema (`catalog_schema = "gsc_catalog_model"`) with fields such as `prime_organization`, `use_cases`, `license_type`, and `software_type`. Check the family selector before you start.

> [!TIP]
> See the [Schema Reference](/docs/schemas/) for every allowed field, and [Publishing to a Catalog](doc:publishing-to-a-catalog) for the full walkthrough.

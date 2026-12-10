# SideDoc — New Dataset Config

- **Page type:** SideDoc
- **Title:** New Dataset Config
- **Slug:** `help-catalog-new-dataset-config`
- **Attach to URL names:** `mycatalog_dataset_config_record_create`
- **Reached from:** **Datasets** page → **+ Dataset Config**, or Catalog Space → **Add Catalog Dataset**

---

Start a config that describes one or more catalog **datasets**. The banner reads **Config for Dataset Catalog**. Catalog entries are standalone, so no project is needed.

## Fill in

1. **Name:** a unique name for this config.
2. **Format:** **TOML**, **JSON**, or **YAML**.
3. **Content:** type or paste, or use **Upload config file**. Uploading replaces the editor content, sets **Format** from the extension, and fills an empty **Name**.
4. Click **Save**. The config is created as a **Draft** and opens, ready to **Validate** and **Submit**.

**Cancel** leaves without saving. PIPES warns you before discarding unsaved changes.

## Minimal example (TOML)

```toml
[[catalog_datasets]]
name = "wecc_capacity_portfolio_2030"
display_name = "WECC Capacity Portfolio 2030 — High Solar Scenario"
description = "Optimized generation and storage capacity portfolio for WECC in 2030."
version = "2.1.0"
data_format = "csv"
model_years = [2030]
resource_url = "https://data.openei.org/submissions/wecc-capacity-2030"

[[catalog_datasets.authors]]
first_name = "Pat"
last_name = "Sullivan"
email = "reeds-support@nlr.gov"
organization = "NLR"

[catalog_datasets.location]
system = "nrel_hpc"
path = "/projects/pipes/catalog/reeds/wecc_capacity_portfolio_2030"
```

Repeat the `[[catalog_datasets]]` block to describe several datasets in one config.

> [!INFO]
> The config validates against the family that is active when you create it. Check the family selector first.

**Learn more:** [Publishing to a Catalog](doc:publishing-to-a-catalog)

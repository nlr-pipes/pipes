# SideDoc — Catalog Space

- **Page type:** SideDoc
- **Title:** Catalog Space
- **Slug:** `help-catalog-space`
- **Attach to URL names:** `catalog_space`
- **Reached from:** top navigation → **Catalog Space**

---

**Catalog Space** is a shared registry of models and datasets. Models are called **Tools** in the GSC family. Each one is described once by its owner, then published to one or more **catalogs**, where Curators review it before release.

## Counts

The cards across the top show how many **Models**, **Datasets**, and **Catalogs** you can see.

## Workflow

The **Workflow** strip shows how a submission moves from a draft config to a published, curated catalog entry:

| Stage | Steps | Who | Where |
|---|---|---|---|
| **Config** | **Draft** → **Validate** → **Submit** | Owner (Contributor+) | **Configs** → **Models** / **Datasets** |
| **Items** | **View** → **Edit** → **Publish** | Owner (Editor+ on the master) | The master page: **Edit master version**, **Publish to Catalog** |
| **Catalog** | **Publication** → **Curation** → **Public Approval** | Catalog Admins and Curators | The catalog's **Manage** page and item pages |

## Recent activity

- **Recent Catalogs:** the newest catalogs you can see, with **Public**/**Private** badges. **View all** opens the full list.
- **Recent Models** / **Recent Datasets:** the newest curated entries. If they're empty, nothing has been published to a catalog you can see yet.

## Add Catalog Item

- **Models from Config** → **Add Catalog Model**
- **Datasets from Config** → **Add Catalog Dataset**

Each opens a new config where you describe one or more items in TOML, JSON, or YAML.

## Left sidebar

| Link | Use it to |
|---|---|
| **Catalogs** | Browse public catalogs and your own; create a catalog |
| **Configs** → **Models** / **Datasets** | Your draft configs, plus the models and datasets they created |
| **Settings** → **Access Groups** / **Access Roles** | Manage your groups and see your catalog roles |

**Learn more:** [Catalog Space Guide](doc:catalog-space)

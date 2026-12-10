# SideDoc — Models in Catalog Space (Configs)

- **Page type:** SideDoc
- **Title:** Models in Catalog Space
- **Slug:** `help-catalog-models-list`
- **Attach to URL names:** `mycatalog_model_list`
- **Reached from:** Catalog Space left sidebar → **Configs** → **Models** (labeled **Tools** in the GSC family)

---

This is your working list of catalog **models**. The page has two parts:

- **Draft Configs:** model configs still being written or checked.
- **Submitted Configs:** the models those configs created, and which catalogs hold them.

The count under the heading (for example *12 models submitted*) is the number of submitted models you can see.

## Toolbar

| Control | What it does |
|---|---|
| Search box | Matches name, type, description, and other metadata. **Clear** resets it. |
| **List** / **Grid** buttons | Switch the **Submitted Configs** view between a table and cards. |
| **+ Model Config** | Starts a new model config. |
| **Type** filter | Shows only models of one type. The heading then reads *N models matching Type*; click **clear filter** to reset. |

## Draft Configs

Configs with status **Draft** or **Validated** that you can access. Each **model** inside a config gets its own row. A config that describes three models shows three rows, with the shared config columns spanning them.

| Column | Meaning |
|---|---|
| **Model Name** | The `display_name` (or `name`) of each model in the config. **Unable to parse** means the content has a syntax error. |
| **Config** | The config's name. Click it to open the config. |
| **Status** | **Draft** (saved, not yet checked) or **Validated** (checked and ready to submit) |
| **Family** | The family the config validates against |
| **Created By**, **Created** | Who started the config, and when |
| **Edit / Submit →** | Opens the config. It appears only if you have **Contributor** or higher on it. |

*No draft configs.* means you have nothing in progress.

## Submitted Configs

One row (or card) per **model** created by a submitted config.

| Column | Meaning |
|---|---|
| *(logo)* | The model's logo, if it has one |
| **Name** | Opens the model's **master** page. If you can see only one catalog copy and don't have access to the master, it opens that copy instead. |
| **Type** | The model type |
| **Public** | **Public** if any catalog has released it to the public |
| **Curation Status** | One line per catalog holding a copy: its status (**Curation Required**, **In Curation**, or **Version Curated**), plus **Public** / **Update pending** where applicable |
| **Catalogs** | The catalogs holding a copy, in the same order; click one to open that copy. *Not added to any catalog yet* means it isn't in any catalog. |
| **Created** | When the model was created |

Click a column header to sort by it. Results show 25 per page.

> [!TIP]
> A newly submitted model is **not** in any catalog yet. Open it and choose **Actions** → **Publish to Catalog**, or ask a catalog Admin to add it.

**Learn more:** [Publishing to a Catalog](doc:publishing-to-a-catalog)

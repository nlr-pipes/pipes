# SideDoc — Datasets in Catalog Space (Configs)

- **Page type:** SideDoc
- **Title:** Datasets in Catalog Space
- **Slug:** `help-catalog-datasets-list`
- **Attach to URL names:** `mycatalog_dataset_list`
- **Reached from:** Catalog Space left sidebar → **Configs** → **Datasets**

---

This is your working list of catalog **datasets**. The page has two parts:

- **Draft Configs:** dataset configs still being written or checked.
- **Submitted Configs:** the datasets those configs created, and which catalogs hold them.

## Toolbar

| Control | What it does |
|---|---|
| Search box | Matches name, format, description, and other metadata. **Clear** resets it. |
| **List** / **Grid** buttons | Switch the **Submitted Configs** view between a table and cards. |
| **+ Dataset Config** | Starts a new dataset config. |
| **Format** filter | Shows only datasets in one data format (for example CSV or Parquet). Click **clear filter** to reset. |

## Draft Configs

Configs with status **Draft** or **Validated** that you can access. Each **dataset** inside a config gets its own row.

| Column | Meaning |
|---|---|
| **Model Name** | The name of each dataset in the config. **Unable to parse** means the content has a syntax error. |
| **Config** | Click to open the config |
| **Status** | **Draft** or **Validated** |
| **Family**, **Created By**, **Created** | Family, author, and date |
| **Edit / Submit →** | Opens the config. It appears only if you have **Contributor** or higher on it. |

## Submitted Configs

One row (or card) per **dataset** created by a submitted config.

| Column | Meaning |
|---|---|
| *(logo)* | The dataset's logo, if it has one |
| **Name** | Opens the dataset's **master** page, or its only visible catalog copy if you can't access the master |
| **Format** | The data format |
| **Version** | The dataset's own version, for example *v2.1.0* |
| **Public** | **Public** if any catalog has released it publicly |
| **Curation Status** | One line per catalog holding a copy, with its status and **Public** / **Update pending** badges |
| **Catalogs** | The catalogs holding a copy; click one to open that copy, or *Not added to any catalog yet* |
| **Created** | When it was created |

Click a column header to sort. Results show 25 per page.

> [!TIP]
> After submitting, open the dataset and choose **Actions** → **Publish to Catalog** to send it to a catalog for curation.

**Learn more:** [Publishing to a Catalog](doc:publishing-to-a-catalog)

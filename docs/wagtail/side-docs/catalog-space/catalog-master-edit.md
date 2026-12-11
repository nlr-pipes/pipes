# SideDoc — Editing a Master

- **Page type:** SideDoc
- **Title:** Editing a Master
- **Slug:** `help-catalog-master-edit`
- **Attach to URL names:** `mycatalog_model_master_edit`, `mycatalog_dataset_master_edit`
- **Reached from:** master page → **Actions** → **Edit master version**

---

Edit the master's metadata directly. Use this when you, the owner, need to correct or update an entry after its config was submitted.

> [!INFO]
> **Changes here update the master only. Each catalog keeps its own copy until a curator pulls the change in.** After you save, each catalog's Curators see a *"The master changed"* notice with a field-by-field diff, and they decide when to pull your changes in.

## The form

- Every field in the family's schema is listed, **including empty ones**. Required fields are marked.
- Nested sections are grouped, for example authors, requirements, or inputs/outputs.
- Lists of items have add and remove controls for each row.
- Free-form key/value sections let you add rows of your own.
- **Logo URL:** if you change it, catalogs pick up the new logo when they pull in your changes.

## Saving

- **Save master** validates the form against the schema and saves it. If something is wrong, the errors appear at the top, and nothing is saved until you fix them.
- **Cancel** or **Back to master** leaves without saving.

You need **Editor** or higher on the master. A retired master can't be edited.

> [!TIP]
> After saving, let the catalog's Curators know your update is ready. Your change only reaches viewers once they pull it in and publish a new curated version.

**Learn more:** [Publishing to a Catalog](doc:publishing-to-a-catalog)

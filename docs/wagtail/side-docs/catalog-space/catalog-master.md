# SideDoc — Master Version

- **Page type:** SideDoc
- **Title:** Master Version
- **Slug:** `help-catalog-master`
- **Attach to URL names:** `mycatalog_model_master`, `mycatalog_dataset_master`
- **Reached from:** **Configs** → **Models** / **Datasets** → **Submitted Configs** → a name, or a catalog item page → **Actions** → **View master version**

---

When a catalog config is submitted, each model or dataset in it becomes a **master**: the owner's canonical description. Every catalog that publishes it keeps its **own copy**, which that catalog's Curators review. Editing the master never changes a catalog's copy directly.

## Header

- **[Model]** or **[Dataset]** plus the name. **Master retired** appears if the master has been retired.
- **Master version vN:** the master's internal version number, plus the `version` value from its metadata if it has one.
- **Last updated:** when the master was last saved.
- **Go back** and **Actions** (see below).

## Versions

The first row is the master itself. Below it is one row for each **catalog copy** you can see, most recently updated first.

| Column | Meaning |
|---|---|
| **Version name** | The master row shows the metadata `version` value, or *Master version*. A catalog row shows the name its Curators gave it, or *Unnamed*. |
| **In catalogs** | The catalog (click to open that copy) with its status: **Curation Required**, **In Curation**, or **Version Curated**. Badges also show **Public**, **Archived**, and **Update pending**. |
| **Last updated** | When that copy last changed |

*No catalog holds a copy of this item.* means it hasn't been published anywhere yet.

## Metadata

The master's full content: **Logo**, Team, Authors & Contacts, description, and every field that has a value. Empty fields are hidden here; the edit page shows them all.

If you don't have access to the master, you'll see: *Only people with access to the master can see its content. Open a catalog copy above to see what you can view.*

## Right column (people with access to the master)

- **Collaborators:** who can see and edit the master. Admins can **Add a Group** → **Grant Group Access**, or revoke one.
- **Record Logs:** **Source** (the config it came from), **Ingested by/at**, **Created by/at**, **Updated by/at**, **Published by/at**.

## Actions menu

| Action | Who | What it does |
|---|---|---|
| **Edit master version** | Editor+ on the master | Opens the edit form. Catalog copies don't change until a Curator pulls the edits in. |
| **Publish to Catalog** | Editor+ on the master | Sends it to a catalog where you hold a role (see below) |
| **Delete master** / **Retire master** | Admin on the master | See below |

None of these appear for a retired master.

## Publish to Catalog

*Submitting starts a curation review.* The item is published to the catalog automatically once curation is complete.

1. **Catalog:** choose one, from catalogs where you hold a role. A catalog that is only public is not listed.
2. **Group (optional):** a section inside it.
3. **Visibility**, meaning how it should appear once it's published:
   - In a **private** catalog it's always **Private**, visible only to people with access to that catalog. It can't be made public from here.
   - In a **public** catalog, choose **Private** (*catalog access required*; a Curator can make it public later on request) or **Public** (*everyone on the internet*). **Public** requires ticking *I agree to the [Publication Disclaimers](/publication-disclaimers/) and want this record to be public once it is curated*. If the Curator curates it **unchanged**, it's published as public automatically. Any change made during curation cancels this and keeps it private.
4. Click **Submit for Publication to Catalog**.

The new catalog copy starts at **Curation Required** and appears in **Versions**. You can't publish to a catalog that already holds this master.

## Delete or retire

- **No catalog holds a copy:** **Delete master** permanently deletes it and all its versions.
- **Any catalog holds a copy**, including archived copies or ones you can't see: the master is **retired** instead. Catalogs keep their copies, but the master can no longer be edited or pulled in.

**Learn more:** [Publishing to a Catalog](doc:publishing-to-a-catalog)

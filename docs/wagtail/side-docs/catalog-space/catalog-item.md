# SideDoc — Catalog Item & Curation

- **Page type:** SideDoc
- **Title:** Catalog Item & Curation
- **Slug:** `help-catalog-item`
- **Attach to URL names:** `mycatalog_model_detail`, `mycatalog_dataset_detail`
- **Reached from:** a catalog's **Browse** or **Manage** page, a catalog link in the **Catalogs** column of the Models / Datasets lists, or the master's **Versions** table
- **Note:** visitors who aren't logged in see a simplified public page without the help panel, so this SideDoc is written for logged-in users.

---

This page shows one model or dataset **as it appears in one catalog**. Each catalog keeps its own copy, its own review status, and its own public approval.

## Item summary

Under the title:

| Field | Meaning |
|---|---|
| **Version** | This catalog's name for the version, for example *2026.1*. Curators can edit it inline: **Version name for this catalog** → **Save**. Leave it empty to clear it. |
| **Catalog** | The catalog, and its section (group), if any |
| **Status** | What viewers get: **Version Curated** once a curated version exists, otherwise the review stage. *Pending update · …* means a newer version is under review. **Archived** and **Master retired** badges also appear here. |
| **Public** | **Public** (with who approved it and when), or **Private**: visible only to people with access to this catalog |

**Actions** menu: **View master version** (if you have access to the master); **Remove from catalog** or **Restore to catalog** (catalog Admins).

## Metadata

- **Team, Authors & Contacts**, then the description and every field.
- If both a curated and a newer pending version exist, and you're allowed to see the pending one, they appear in tabs:
  - **Curated version:** what viewers see.
  - **Pending version:** under review, not visible to viewers.
  - **Changes (N):** each field that differs, side by side.
- If nothing has been curated yet, the heading reads **Metadata – Pending version (under review, not visible to viewers)**. People without curation access see *This item has no curated version yet, so its metadata is not available to you.*

## Your access

Lists every role you hold on this catalog, this item's section, and the master, with the group that grants each (or **Direct**). Then it lists what those roles let you do, for example:

- *Curate this item: edit the pending version, change its status, approve it for public*
- *See the pending version and the curation history*
- *Add, archive or remove items in this catalog*
- *Edit the model master version*

With no roles, it says you can view the item, and that curating or editing needs a role on the catalog, its section, or the master.

## Curation: Progress

| Step | Meaning |
|---|---|
| **Version Initialized** | The master was created from a config (*Created by / at*). |
| **Curation Required** | Added to this catalog and waiting for a Curator (*Added by / at*). |
| **In Curation** | A Curator is reviewing it (*Started by / at*). |
| **Version Curated** | Released to logged-in catalog viewers (*Curated by / at*). |
| **Approved Public** | Optional. Released to the public too. |

Each step shows **Done**, **Current**, or **Not started**. **What's next** sits on the current step and tells you, based on your role, what happens next. For example, a Curator sees *Your move: start the review*, and the owner sees *With the catalog's Curators. Master edits appear here only when a Curator pulls them in.*

## Curation: History

*Curators and catalog Admins only.* A permanent log of every action on this copy: who, when, the status change, and any note.

## For Curators

1. **Start curation** (in the **In Curation** step) unlocks the pending version. Until then the form shows *Read only until curation starts.*
2. Edit the fields in the pending version form. Add a **Note for the history (optional)** if useful, and use **Save changes** to save without changing the status.
3. **Publish Curated Version** releases the version to logged-in catalog viewers. **Back to Curation Required** returns it to the queue. Both buttons also save your form edits.
4. **Withdraw curation** (folded under the **Version Curated** step) takes a released version back from viewers and clears **Approved Public**.

If the master changed, a notice offers **View diff** and **Pull in master**. Pulling in replaces the pending version and returns the item to **Curation Required**. **Discard pending changes** (only when a curated version exists) drops an unwanted update. It requires a note.

Blocked actions stay visible but disabled, with the reason: for example *Available after curation starts* or *Available after the version is curated*.

## Approval for Public Release

The purple card shows **Approved**, **Pre-approved**, or **Not approved**.

- To approve: tick **I agree to the Publication Disclaimers**, click **Approve for Public Release**, and confirm. It's enabled only once the version is **Version Curated**.
- **Clear Approved Public** hides the item from the public immediately. Logged-in catalog viewers keep access.
- **Pre-approved** means the owner agreed when publishing. If you curate it unchanged, it goes public automatically. If you changed it, tick both confirmation boxes in the pending form to keep it public.
- When you re-curate an item that is already public, tick the disclaimer box in the pending form, or the new version goes to logged-in viewers only.

Public visitors can see the item only when it is **Approved Public** *and* the catalog is **Public**.

## Removing from a catalog (Admin)

**Actions** → **Remove from catalog**:

- **Never curated:** deletes the copy; nothing is lost.
- **Has curation work:** choose **Archive** (recommended; hides everything and keeps it, and **Restore** brings it back), or **Delete permanently** by typing the item's name.

Removing never affects the master or other catalogs.

**Learn more:** [Curator Guide](doc:curator-guide)

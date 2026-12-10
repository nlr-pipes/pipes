# SideDoc — Managing a Catalog

- **Page type:** SideDoc
- **Title:** Managing a Catalog
- **Slug:** `help-catalog-manage`
- **Attach to URL names:** `catalog_detail`
- **Reached from:** a catalog's **Browse** page → **Manage** (Admins) or **Curate** (Curators)

---

This is the catalog's workspace. What you see depends on your role:

| You are | You see |
|---|---|
| **Admin** on the catalog | Everything, with every control |
| **Curator** (whole catalog or one section) | The sections you curate and their items, including in-review and archived ones. You can't change catalog settings. |
| Member with a lower role | A read-only view of the catalog's items and catalog-level collaborators |

## Header

- The catalog's name, **Public**/**Private** badge, item count, and archived count.
- **Browse:** the read-only catalog view.
- **Datasets:** every dataset and example dataset in the catalog.
- **Actions** (Admin): **Change Visibility**, **Delete Catalog**.

## Catalog Info

**Name**, **Description**, **Logo**, **Visibility**, **Created**, and **Last updated**.

- Admins can edit **Name** and **Description** directly. Changes save automatically.
- **Logo**: **Upload file** (SVG, PNG, JPEG, WebP, or GIF, up to 2 MB) or **Image URL**, then **Save**. **Remove logo** clears it.
- **Make Public** / **Make Private** opens a confirmation that explains what changes.

**Catalog-level Collaborators** lists the groups with a role on the **whole** catalog. Click **Manage** (Admin) to change them; see *Access* below.

## Curation Overview

Counts for **Curation Required**, **In Curation**, **Version Curated**, **Approved Public**, and **Archived**, plus *N items have master changes waiting*.

- Click a count to show only those items. The banner reads *Showing only … items*. Click **Show all stages** to clear it.
- **Section** jumps to one group's section.

## Grouped Items and Ungrouped Items

One block per **Catalog Group**, then **Ungrouped Items** for everything not in a group. Each item card shows:

- its status (**Curation Required**, **In Curation**, or **Version Curated**, plus *Pending update · …* if a newer version is under review)
- **Public**, or **Private** (visible only to people with access to this catalog)
- **Master changed**, **Archived**, or **Master retired** markers

Click a card to open the item.

| Control | Who | What it does |
|---|---|---|
| **Add Items** | Admin | Opens a picker of masters you can access that aren't in this catalog. Tick them and click **Add Selected**. Each starts at **Curation Required**. |
| Group name field | Admin | Rename the group; it saves automatically. |
| **Remove Group** | Admin | Deletes the section. Its items move to **Ungrouped Items**. |
| **Add Catalog Group** | Admin | Type a name to create a new section. |
| **Move to group** → **Move** | Curator or Admin over the item's current section | Moves the item without changing its status or approval. |
| Remove (trash icon) | Admin | Removes the item from this catalog: archive, or delete permanently. |

### Section access

Each group has **Group-level Access**, and **Ungrouped Items** has **Ungrouped-level Access**. These control who curates **that section only**. With no group attached, the panel reads *No access group attached, so only catalog-wide curators can curate this group*.

## Managing access (the **Manage** panels)

- **Create New Group:** type a **Group name**, then **Create & Attach**. You become its Admin member.
- **Attach Existing Group:** pick one of the groups you belong to, then click **Attach Existing**.
- Each attached group shows its full member list. Admins can change roles, remove members, add members by exact email, and **Invite Someone** by email. An invitation must be **Sent** after it's created.
- **Detach group:** after confirmation, the group's members lose this access.
- **Send curation reminder email** (Admin, per section): shows how many Curators and items it covers, then **Send Reminder** emails each Curator a list of their items waiting for review.

> [!WARNING]
> A group can be attached to several resources. Changing its members changes their access **everywhere** the group is attached.

## Archived

Removed items that were archived instead of deleted. They are hidden from every list, Browse, search, and public page. **Restore** (Admin) brings one back exactly as it was.

## Comments

Discussion about the catalog. Contributors and above can post, authors can edit their own comments, and Admins can delete comments.

**Learn more:** [Catalog Administrator Guide](doc:catalog-admin-guide)

# FullDoc — Catalog Administrator Guide

- **Page type:** FullDoc
- **Title:** Catalog Administrator Guide
- **Slug:** `catalog-admin-guide`
- **Docs menu name:** Catalog Admin

---

This guide is for catalog **Admins**: the people who set up a catalog, organize it, decide who can curate it, and decide when it goes public.

## Creating a catalog

1. **Catalog Space** → **Catalogs** → **New Catalog**.
2. Enter a **Name** and **Description** and click **Create**.

You are the catalog's Admin, and the catalog starts **Private**. Everything below happens on the catalog's **Manage** page. Open the catalog and click **Manage**.

## Catalog information and logo

In **Catalog Info**, edit the **Name** and **Description**. To add a **Logo**, use **Upload file** (SVG, PNG, JPEG, WebP, or GIF, up to 2 MB) or **Image URL**, then click **Save**. Groups can have their own logos too.

## Organizing with groups

- **Add Catalog Group:** type a name to create a section, such as "Capacity Expansion Models".
- Rename a group by editing its name.
- **Remove Group:** deletes the section. Its items move to **Ungrouped Items**; nothing else is deleted.

## Adding items

1. Click **Add Items** in the section where the items belong.
2. The picker lists the **masters you can access** that aren't in this catalog yet. Search, tick the ones you want, and click **Add selected items**. Each item's contacts are notified that it was added.

Each added item starts at **Uncurated**. Owners can also add their own masters with **Publish to Catalog**, if they hold a role on the catalog.

To move an item between sections later, choose a section in **Move to group** on its card and click **Move**. Curators of the item's current section can move it too.

## Deciding who can do what

The Manage page has three access areas. Each one has a **Manage** button.

| Access area | Members' roles apply to |
|---|---|
| **Catalog-level Collaborators** | The whole catalog |
| **Group-level Access** (one per group) | That group's items only |
| **Ungrouped-level Access** | Items not in any group |

Typical setup:

- Catalog-level **Admin** for the catalog's managers.
- Catalog-level **Viewer** for people who should see curated private content.
- Group-level **Curator** for each team that reviews one section, for example each lab's own tools.

> [!INFO]
> If no group is attached to a section, only catalog-wide Curators and Admins can curate its items.

In each **Manage** panel you can:

- **Create New Group:** type a name, then **Create & Attach**. You become its Admin member.
- **Attach Existing Group:** attach one of the groups you belong to.
- Edit the group's members and roles inline, and invite people by email. Invitations must be **Sent** after they're created; see [Invite people who don't have an account yet](doc:roles-and-access#invite-people-who-dont-have-an-account-yet).
- **Detach group:** its members lose the access it gave them.

> [!WARNING]
> A group can be attached to several resources. Changing its members or roles changes their access **everywhere** the group is attached. PIPES won't let you remove the last Admin from a resource.

## Reminding Curators

In a section's access panel, click **Send curation reminder email**. A summary shows how many Curators and items will be included. Click **Send Reminder** to email each Curator a list of their items in **Uncurated** or **In Curation**, plus items whose master changed. Curators who cover several sections get one combined email.

## Making the catalog public

**Actions** → **Change Visibility** → **Make Public**.

> [!DANGER]
> When the catalog is public, every item that is **Published** and **Approved Public** becomes visible to anyone on the internet, without logging in. Items that are curated but not approved stay visible to logged-in viewers only.

To hide everything from the public again, choose **Make Private**.

## Removing items

Use **Remove** on an item card:

- **Never curated:** a simple confirmation deletes it from the catalog.
- **Has curation work:** the dialog shows who curated it and who approved it for public, and offers:
  - **Archive** (recommended): hides it everywhere and keeps everything. It's listed under **Archived** and can be brought back exactly as it was with **Restore**.
  - **Delete permanently:** type the item's name to confirm. Adding it again starts over at **Uncurated**.

To hide an item from anonymous visitors only, ask a Curator to **Clear Approved Public** instead.

Removing an item never deletes the owner's master.

## Deleting the catalog

**Actions** → **Delete Catalog** deletes the catalog and its groups. Owners' masters are not deleted. This cannot be undone.

## Curating as an Admin

Catalog Admins can also curate. Everything in the [Curator Guide](doc:curator-guide) applies to you.

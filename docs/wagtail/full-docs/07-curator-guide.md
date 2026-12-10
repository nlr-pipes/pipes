# FullDoc — Curator Guide

- **Page type:** FullDoc
- **Title:** Curator Guide
- **Slug:** `curator-guide`
- **Docs menu name:** Curation

---

**Curation** is the quality review a catalog gives each model or dataset before releasing it. Curators check that the metadata is accurate, complete, and consistent with the catalog's standards. They correct it where needed and decide when it is released, and whether it goes public.

> [!INFO]
> Curation is collaborative, not a rejection process. PIPES has no "Rejected" state. An entry that isn't ready simply stays in review until it is.

## Who can curate

You can curate an item if you hold the **Curator** or **Admin** role through an access group attached to:

| Scope | Covers |
|---|---|
| The whole **catalog** (Catalog-level Collaborators) | Every item in the catalog |
| One **Catalog Group** (Group-level Access) | Only items in that group |
| **Ungrouped items** (Ungrouped-level Access) | Only items not in any group |

**Editors cannot curate.** Check the **Your access** card on any item page to see exactly what you're allowed to do there.

## Finding your work

1. Open the catalog (**Catalogs** → the catalog) and click **Curate** (or **Manage** if you're an Admin).
2. In the **curation overview**, click **Curation Required** or **In Curation** to filter the sections.
3. Click an item card to open it.

Catalog Admins can also email you a reminder listing the items waiting in your sections.

## The four steps

The item page's **Curation** card shows each step, its status (**Done** / **Current** / **Not started**), and who did it and when:

1. **Version Initialized:** the owner created the master from a config.
2. **Curation Required:** the item was added to this catalog and is waiting for you.
3. **In Curation:** you are reviewing and editing it.
4. **Version Curated:** the reviewed version is released to logged-in catalog viewers.

**What's next** in the current step tells you the next action.

## Reviewing an item

### 1. Start curation

In the **In Curation** step, click **Start curation**. Until you do, the pending version is read-only.

### 2. Review and edit

The **Pending version** is now an editable form showing every field in the schema.

- Correct, complete, or standardize fields as needed.
- Add an optional **Note for the history**, such as *"Checked units and links."*
- Click **Save changes** to keep your edits without changing the status. Save as often as you like.

If the item already has a curated version, use the **Curated version**, **Pending version**, and **Changes** tabs to compare them.

### 3. Release it, or step back

In the **Version Curated** step:

- **Publish Curated Version** releases the pending version. It replaces anything viewers saw before, and the item becomes **Version Curated**. Any unsaved edits in the form are saved first.
- **Back to Curation Required** returns the item to the queue, for example to hand it to another Curator.

> [!TIP]
> If someone else changed the item while you had it open, PIPES refuses your action with *"This item changed since you opened it. Reload and try again."* Nothing is lost. Reload and redo the step.

## Approving for public release

Public approval is separate from curation and happens per catalog. In the **Approval for Public Release** card:

1. Make sure the version is **Version Curated**. The button is disabled until then.
2. Read the [Publication Disclaimers](/publication-disclaimers/), then tick **I agree to the Publication Disclaimers**.
3. Click **Approve for Public Release** and confirm in the *Publish to the public* dialog.

The item is now **Approved Public**. If the catalog is public, anyone on the internet can see it, including anonymous visitors. PIPES emails you a confirmation, copied to the catalog's other Curators.

To undo it, open **Clear Approved Public** in the same card. The public loses access right away, logged-in catalog viewers keep it, and making it public again needs a new approval.

### When the owner pre-approved it

Owners publishing to a public catalog can choose **Public** visibility, which agrees to the Publication Disclaimers in advance. The item page calls this **Pre-approved**, and the pending version tells you:

- **No changes made during curation:** publishing it makes it **Approved Public** automatically, credited to the owner's agreement.
- **Changes made:** to make it public, tick both *I confirm the changes made during curation are minor, or that I have permission to publish these updates* and the **Publication Disclaimers** agreement. Otherwise it is curated but not public.

### Re-curating something already public

When you publish a new version of an item that is already **Approved Public**, tick the **Publication Disclaimers** box in the pending version to keep it public. If you leave the box unticked, the new version is released to logged-in viewers only.

## When the owner changes the master

Owners edit their **master**, not your catalog's copy. When the master changes, the item page shows **The master changed** with:

- **View diff:** each field that differs between your copy and the master.
- **Pull in master:** replaces the pending version with the current master and sets the item to **Curation Required**. If there's a curated version, viewers keep seeing it until the new one is curated.

> [!WARNING]
> Pulling in replaces the pending version. Any curator edits you made to it are lost.

If you don't want an update, use **Discard pending changes** (only offered when a curated version exists). It drops the pending version and keeps the curated one as is. A note explaining why is required.

## Other actions

| Action | Where | Effect |
|---|---|---|
| Set a **version name** (for example "2026.1") | Item summary line | Labels this catalog's version |
| **Withdraw curation** | **Version Curated** step | Takes the released version back from viewers and clears **Approved Public**. The item returns to **Curation Required**. |
| Move to another group | Catalog **Manage** page → item card → **Move to group** → **Move** | Changes only the section. Status and approval are kept. |

## History

The **History** tab in the **Curation** card is a permanent log of every action: who, when, the status change, and any note. Only the item's Curators and the catalog's Admins can see it.

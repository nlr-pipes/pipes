# FullDoc — Publishing a Model or Dataset to a Catalog

- **Page type:** FullDoc
- **Title:** Publishing a Model or Dataset to a Catalog
- **Slug:** `publishing-to-a-catalog`
- **Docs menu name:** Publishing to a Catalog

---

This guide is for **owners**: the people responsible for describing a model, tool, or dataset and getting it into a catalog.

## Before you start

- You need a PIPES account. See [Getting Started](doc:getting-started).
- To publish into a catalog, you must hold a role on that catalog, or on one of its groups. Ask the catalog's Admin if you don't see it in the **Catalog** list.

## Step 1 — Describe it in a config

1. Go to **Catalog Space** → **Models** (or **Datasets**).
2. Click **+ Model Config** (or **+ Dataset Config**).
3. Enter a **Name**, choose **TOML**, **JSON**, or **YAML**, and write or upload the content. One file can describe several items.
4. **Save** to keep a draft. Your draft appears under **Draft Configs**.
5. Click **Validate** and fix any errors listed at the top of the page.
6. Click **Submit**.

PIPES creates one **master** for each item in the file. Masters appear under **Submitted Configs**, marked *Not added to any catalog yet*.

> [!TIP]
> If a config was imported for you, it's already listed under **Draft Configs**. Open it with **Edit / Submit →**, review the content, then **Validate** and **Submit**.

## Step 2 — Review the master

Click the item's name to open its **master** page. Check the **Metadata**. To change anything, choose **Actions** → **Edit master version**, make your edits, and click **Save master**.

## Step 3 — Publish to a catalog

1. On the master page, choose **Actions** → **Publish to Catalog**.
2. Choose the **Catalog**, and optionally a **Group** (section) inside it.
3. Choose the **Visibility** it should have once it's published. A **private** catalog only offers **Private**. In a **public** catalog:
   - **Private** (*catalog access required*): only people with access to the catalog can see it. A Curator can make it public later on request.
   - **Public** (*everyone on the internet*): tick *I agree to the [Publication Disclaimers](/publication-disclaimers/) and want this record to be public once it is curated.* If the Curator curates it **without changing anything**, it's published as public automatically. If they change it, it stays private unless they confirm the changes are publishable.
4. Click **Submit for Publication to Catalog**. Submitting starts a curation review, and the item is published automatically once curation is complete.

The catalog copy is created at **Curation Required**. The master's **Versions** table now lists it with its status. You can publish the same master to several catalogs; each one reviews it independently.

> [!INFO]
> You can't publish a master that is already in that catalog, or a retired master.

## Step 4 — Curation

The catalog's Curators take it from here. Follow progress by:

- the status chips on your **Models** / **Datasets** list and the master's **Versions** table
- opening the catalog copy. Its **Curation** card shows each step, who did it, and when. **What's next** tells you what happens next.

Curators may contact you with questions, for example by email or in the **Comments** on the catalog's Manage page. If they ask for changes, make them on the **master** (**Edit master version**). The Curator sees a *"The master changed"* notice and can **Pull in master** to bring your edits into review.

## After publication

- **Updating:** edit the master any time. Catalog copies don't change until a Curator pulls the change in. Viewers keep seeing the curated version until the new one is curated.
- **Removing from a catalog:** ask the catalog's Admin. They can archive the copy (reversible) or delete it.
- **Hiding from the public only:** ask a Curator to **Clear Approved Public**.
- **Retiring:** **Actions** → **Delete master** retires a master that any catalog still holds. Catalogs keep their copies, but the master can't be edited or pulled from again.

## Checklist

- Config validated and submitted
- Master metadata reviewed (**Edit master version** if needed)
- Published to the right catalog and group
- Visibility chosen, and Publication Disclaimers reviewed with your team if choosing **Public**
- Watching the catalog copy's **Curation** progress and answering Curator questions

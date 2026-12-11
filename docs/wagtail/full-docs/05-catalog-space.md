# FullDoc — Catalog Space Guide

- **Page type:** FullDoc
- **Title:** Catalog Space Guide
- **Slug:** `catalog-space`
- **Docs menu name:** Catalog Space

---

**Catalog Space** is a shared registry of **models** (called *Tools* in some families) and **datasets**. Owners describe each item once. Catalogs then publish their own reviewed copies, and Curators decide what goes public.

## Key concepts

| Term | Meaning |
|---|---|
| **Catalog** | A named collection of models and datasets, such as the *Grid Solutions Catalog*. **Private** (only its access groups can see it) or **Public** (anyone can see its approved items). |
| **Catalog Group** | A section inside a catalog that organizes items, such as "Capacity Expansion". Items in no group appear under **Ungrouped Items**. A group can have its own Curators. |
| **Master** | The owner's canonical description of a model or dataset, created by submitting a catalog config. The owner edits it any time. |
| **Catalog item** (catalog copy) | A model or dataset *as it appears in one catalog*. Each catalog keeps its own copy, status, and public approval. |
| **Curator** | A person with the **Curator** (or **Admin**) role on a catalog or catalog group. Curators review, edit, and release catalog items. |
| **Approved Public** | A flag on a curated catalog item. In a public catalog, it makes the item visible to anyone, including anonymous visitors. |

> [!INFO]
> **Why separate masters and catalog copies?** Different catalogs can curate the same model differently, and one catalog's corrections never change another's. When an owner edits the master, each catalog decides whether to **pull in** the change.

## How an item moves through PIPES

```
Config:        Draft ─▶ Validated ─▶ Submitted        (creates the master)
                                         │
Master:                       Version Initialized
                                         │  Publish to Catalog / Add Items
                                         ▼
Catalog copy:  Curation Required ─▶ In Curation ─▶ Version Curated  (+ Approved Public)
```

1. **Owner** submits a config, which creates a **master**. See [Config Records](doc:config-records).
2. **Owner** publishes the master to a catalog (**Publish to Catalog**), or a **catalog Admin** adds it (**Add Items**). The catalog copy starts at **Curation Required**.
3. **Curator** starts curation, reviews and edits the copy, then publishes it as **Version Curated**. Logged-in catalog viewers can now see it.
4. **Curator** optionally approves it for public release (**Approved Public**). Anonymous visitors can then see it, if the catalog is public.

See [Publishing to a Catalog](doc:publishing-to-a-catalog), the [Curator Guide](doc:curator-guide), and the [Catalog Administrator Guide](doc:catalog-admin-guide) for each role's steps.

## Pages in Catalog Space

| Page | How to get there | What it's for |
|---|---|---|
| **Catalog Space** | Top nav | Overview, recent items, and quick links to add catalog items |
| **Catalogs** | Sidebar → **Catalogs** | Public catalogs and your catalogs; **New Catalog** |
| **Browse** | Click a catalog | Read-only listing by group, with search and filters |
| **Datasets** | **Datasets** button on Browse | Every dataset and example dataset in the catalog |
| **Manage** | **Manage** / **Curate** on Browse | The catalog workspace: status overview, sections, access, items |
| **Models** / **Datasets** | Sidebar → **Configs** | Your draft configs and the masters you can see, with each catalog's status |
| **Master** | Click a name on Models/Datasets | The canonical record, its catalog copies, **Edit master version**, **Publish to Catalog** |
| **Catalog item** | Click an item on Browse or Manage | One catalog's copy: versions, curation progress, public approval |

## Who sees what

| You are | You see in a catalog |
|---|---|
| Not logged in | Public catalogs only, and only items that are **Version Curated** and **Approved Public** |
| Logged in, can see the catalog | Every curated item (its released version) |
| In one of the catalog's access groups | Also items still in review, as name and status only |
| A Curator or Admin of the item | Everything, including the version under review and its history |

Masters are visible in full only to people with access to the master. Others see its name and the catalog copies they're allowed to see.

## Status badges

| Badge | Meaning |
|---|---|
| **Curation Required** | Waiting for a Curator to start review |
| **In Curation** | A Curator is reviewing it |
| **Version Curated** | Reviewed and released to logged-in catalog viewers |
| **Approved Public** | Also released to the public (in a public catalog). Lists, Browse, and item cards show it as a **Public** badge; anything else shows **Private** |
| **Update pending** | A curated item has a newer version under review; viewers still see the curated one |
| **Master changed** | The owner edited the master since this copy was made |
| **Archived** | Hidden everywhere; can be restored by a catalog Admin |

The **Browse** filters use friendlier names for the same stages: **Uncurated** (Curation Required), **In Curation**, and **Published** (Version Curated).
| **Master retired** | The owner retired the master; the catalog keeps its copy |

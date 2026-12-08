# ADR 0040 — Catalog, Group and Item Logos

**Date:** 2026-12-03
**Updated:** 2026-12-04, 2026-12-08
**Status:** Accepted

---

## Context

Catalogs, catalog groups and catalog items are shown with generic Font Awesome icons
(`fa-layer-group` for a catalog, `fa-cube` / `fa-database` for an item). Catalogs from different
teams look alike, and a public visitor (ADR 0025) cannot recognise a model or dataset by its
brand.

Two properties of the existing design shape the answer:

- A master is an `Entity` plus one `EntityVersion` whose `metadata` is a JSON blob (ADR 0029 §1).
  JSON holds plain values, so the master can carry a logo only as a URL string. Ingestion creates
  masters only and never a `CatalogItem` (ADR 0029 §4), so no copy exists to attach an image to
  at ingestion time.
- Each `CatalogItem` has its own `live_metadata` and `pending_metadata`. A copy changes only when
  a Curator curates (ADR 0029 §2), and a public copy is reviewed content (ADR 0023). A logo on a
  public item is therefore content that goes through curation, like the rest of the item.

The storage layer is `FileSystemStorage` locally and S3 in production (ADR 0014). The logos are
`ImageField`s on the catalog models (§1), and Pillow reads and re-encodes the images (§3).

---

## Decision

### 1. Models

| Model | Field | Meaning |
|-------|-------|---------|
| `Catalog` | `logo` | `ImageField(null=True, blank=True)`. Set by a catalog Admin. Not curated. |
| `CatalogGroup` | `logo` | Same. Set by a catalog Admin. |
| `CatalogItem` | `logo` | The live copy's stored image. |
| `CatalogItem` | `pending_logo` | The pending copy's stored image. |
| `EntityVersion` | `logo` (nullable `ImageField`, beside `metadata`) | The master's stored image, held on its current version and reflecting `logo_url`. Set by an Editor of the master. |

`CatalogItem.live_logo` returns `logo` only while a live copy exists (`live_metadata` is set); the
pages and the API read `live_logo`, never `logo` directly.

An `ImageField` stores a file path in the database. The files live in the `catalog_logos` storage
alias (`STORAGES["catalog_logos"]`: `FileSystemStorage` locally, S3 under the `catalog-logos/`
prefix in production, ADR 0014). Nothing is stored as binary in the database. Upload paths are
`<model>/<pk>/<random>.<ext>` inside that storage (`logo_upload_to`), where `<model>` is the
lower-case model name (`catalog`, `cataloggroup`, `catalogitem`). The migration is additive and nullable, so deployed
rows are untouched (no logo until one is set).

### 2. The `logo_url` metadata field

Every catalog schema of every family (default `catalog_model` / `catalog_dataset`; GSC
`catalog_tool` / `catalog_dataset`) has an optional `logo_url: Optional[str]` holding an `http` or
`https` URL (length-limited, validated in the schema). It is the field a config author fills in
and a master editor changes. It is ordinary metadata: it appears in the schema-driven master edit
form as a text box, in the master and item detail pages, in `metadata_changes` (Changes tab) and in
fingerprints.

The master's JSON cannot hold an image, so its stored image is the nullable `EntityVersion.logo`
field beside `metadata` (§1, §5); the storage helpers it uses live in `pipes/common/helpers/storage.py`, so
`domain` does not depend on `catalog`. The master page shows that image and edits it directly. Setting
a logo through the master page writes `logo_url` (the URL given, or the hosted address of an uploaded
file) and stores the image; removing it clears both.

### 3. Downloading a logo URL

`pipes/catalog/helpers/logo.py:fetch_logo(url)` downloads and validates an image, and returns a
file ready to save to an `ImageField` or raises `LogoError` with a user-readable reason. The same
module holds `validate_logo_bytes` (upload and download share the checks and the re-encode),
`prepare_logo` and `prepare_logo_if_changed` (the view-side wrappers that turn a URL or file into a
`LogoResult` holding either the finished file or the failure reason), `logo_storage`,
`logo_upload_to` and `delete_stored`.

- Only `http`/`https`. A per-operation socket timeout of 5 seconds and a total deadline of 15
  seconds per hop (`FETCH_DEADLINE`: a timer shuts the connection's socket down when it passes,
  "The logo download took too long."), a response size cap (2 MB), at most 3 redirects.
- Every hop's resolved address must be public: loopback, private, link-local and metadata-service
  addresses are refused (SSRF guard), re-checked after each redirect.
- Accepted types: SVG, PNG, JPEG, WebP, GIF, decided from the bytes, never by the `Content-Type`
  header or the extension alone. A raster is opened with Pillow, with a pixel-size cap to refuse
  decompression bombs, and re-encoded before saving, which drops embedded payloads and metadata.
- An SVG is rebuilt from an allowlist (`sanitize_svg`, parsed with `defusedxml`, which refuses DTDs
  and entities): only drawing elements and their attributes survive. Scripts, `foreignObject`,
  `image`, event handlers, links, `data:` values, external references and `@import` are dropped; only
  `#fragment` references and `url(#id)` remain. It is stored as `.svg`, so a logo served from our
  own origin cannot run script. A document that is not a well-formed `<svg>` root is refused.

`Pillow` is in `requirements/base.txt`.

### 4. Where a download happens

The server downloads a URL only in a request by a signed-in user acting on an item, never
at ingestion and never while rendering a page. The download runs in the view
(`prepare_logo` / `prepare_logo_if_changed`), before the lifecycle call takes its
`select_for_update` row lock, and the lifecycle function receives the finished `LogoResult` through
its `logo=` argument. A lifecycle function never downloads a remote URL.

| Action | Effect on logos |
|--------|-----------------|
| `add_to_catalog(..., logo=)` | Takes the master's logo into `pending_logo`: its stored image when it is the master's current logo, else a download of `logo_url`. |
| `pull_in(..., logo=)` | Replaces `pending_logo` the same way (the old file is deleted). |
| `update_pending_metadata(..., logo=)` (curation form save) | When `pending_metadata["logo_url"]` differs from its value before the save, fetches the new URL into `pending_logo`; a cleared URL deletes `pending_logo`. An unchanged URL downloads nothing. |
| `curate` | Moves `pending_logo` to `logo` together with the metadata (the previous `logo` file is deleted). No download. |
| `withdraw_curation` | Moves `logo` back to `pending_logo` when the live copy becomes the pending one, as the metadata does. |
| `discard_pending` | Deletes `pending_logo`. |
| Remove (delete permanently) | Deletes both files. Archive keeps them. |

A download failure never blocks add, pull-in or a save. The item keeps its metadata, `pending_logo`
stays empty, and the history line records "Logo could not be loaded: <reason>". The page shows a
notice next to the pending logo URL. A curator with the item in In Curation retries with the
`reload_logo` action on `CatalogItemActionView` (lifecycle `reload_logo`), offered only while
`pending_logo` is empty and `pending_metadata` has a `logo_url`. Curating is not blocked by a missing image; the
item then shows the default icon.

### 5. Upload from the user's device

- **Catalog and group:** `CatalogLogoView` (`catalog_logo`, `POST /catalogs/<pk>/logo/`, catalog
  Admin only) is a dedicated endpoint, with forms on the Manage page (not the catalog edit form).
  Fields: `target` (`catalog` or `group:<pk>`, the group must belong to the catalog), `logo_file`,
  `logo_url` and `remove=1`. An uploaded file or a URL (downloaded as in §3) replaces the logo; the
  previous file is deleted; `remove` clears it.
- **Item:** `CatalogItemLogoView` (`catalog_item_logo`, `POST /catalog/items/<pk>/logo/`, Curator or
  Admin at the item's scope, not archived) edits the logo directly, at any status and outside the
  curation form. The item page shows a Logo block above Team, Authors & Contacts with the same
  preview and Image URL / Upload file tabs as the catalog's. Fields: `logo_file`, `logo_url`, `remove=1`
  (precedence remove > file > URL). The view validates or downloads the image as in §3 before the row
  lock, then lifecycle `set_logo` stores it in `logo` and, when a pending copy exists, in
  `pending_logo` too, so the next curation keeps it. `set_logo(None)` removes both. Only the images
  change: status, metadata and fingerprints are untouched, so `pending_metadata["logo_url"]` is not
  rewritten and a pre-approval is not affected. A later curation save that changes `logo_url`, or a
  pull-in of the master, replaces `pending_logo` from that URL as in §4.
- **Master:** `CatalogMasterLogoView` (`mycatalog_model_master_logo` / `mycatalog_dataset_master_logo`,
  `POST /catalog/{models,datasets}/master/<entity_pk>/logo/`, Editor or above on the master, not
  retired) takes the same `logo_file`, `logo_url` and `remove=1` fields. It validates or downloads the
  image as in §3 before any write, then stores it in `EntityVersion.logo` and updates `logo_url` in the
  current version in place (no new `EntityVersion`; `updated_by` is the user). A catalog copy is not
  changed: it learns of the new logo through the master-changed notice, pull-in and curation. The
  master page shows the logo above Team, Authors & Contacts to users who can see its content, with
  the same Upload file / Image URL block as the item page for those who can edit it. Deleting a master
  that no copy holds deletes its version logo files; a retired master keeps it.

### 6. Pre-approval and publication

A logo is part of the metadata that `pre_approval_unchanged` compares, so a changed or uploaded
logo during curation means the submitter's public pre-approval no longer applies (ADR 0039). Approving
public still requires the Publication Disclaimers (ADR 0023), which cover the logo image.

### 7. Display precedence

| Surface | Shows |
|---------|-------|
| Item page | The item's logo; else its group's logo; else the default kind icon. |
| Item listings (Browse cards, Manage cards, inventory lists) | The item's logo; else the default kind icon. No group fallback. |
| Catalog (list cards, Manage header, Browse header) | The catalog's logo; else the default catalog icon. |
| Group (Manage and Browse group headers) | The group's logo; else none (the group has no default icon). |

A viewer sees the live `logo` only. `pending_logo` is shown only on the pending tab to viewers who
can see pending content (`can_see_pending`). A status-only row (no live copy) shows the default icon.
Anonymous visitors see item logos only for live, approved items of a public catalog, and the catalog
and group logos of a public catalog. A `Catalog` or `CatalogGroup` logo is not curated; it is visible
to anyone who can see the catalog.

An anonymous item header shows a logo only when one is present (no default icon there). Images are
rendered with the `.catalog-logo-img` class (`pipes/catalog/static/css/catalog.css`).

Serving uses `ImageField.url` of the `catalog_logos` storage. In production that storage
(`AppServedS3Storage`) returns the app address `/logos/<name>`, served without login by
`pipes.common.views.LogoFileView`: it accepts only the names `logo_upload_to` generates
(`<model>/<pk>/<32 hex>.<png|jpg|webp|gif|svg>`, else 404), reads the object from the private bucket,
and answers with the image content type, `X-Content-Type-Options: nosniff`, a one-year immutable
`Cache-Control` (each upload has its own name) and, for SVG, a sandbox `Content-Security-Policy`.
The URLs never expire and the bucket needs no public access (ADR 0014).

### 8. API

Catalog list, catalog detail, item list and item detail serializers carry `logo`: the absolute URL
of the image PIPES hosts (the catalog's logo, or the item's `live_logo`) or `null`. `pending_logo`
is never returned. The group endpoint is disabled and carries no logo. The metadata `logo_url`
(inside `metadata`) is the remote source URL and is a different thing from `logo`.

### 9. Config intake

`logo_url` is a schema field, so intake validates it like any other. `ConfigSubmitAPI` and
`_ingest_catalog_items()` store it in the master's metadata and download nothing. `example-data`
catalog items show an optional `logo_url`.

---

## Approaches considered

1. **`logo_url` in metadata plus stored copies per item (chosen).** The URL is curated content and the
   image a per-copy derived file, so copies can differ over time and public images are reviewed.
2. **A single `logo` field on `CatalogItem` set outside curation.** Simpler, but a public-facing
   image changes without review, and a master-level change needs its own copy step.
3. **Download at ingestion into a shared table keyed by URL.** Needs a new table and still needs
   per-copy images once copies diverge.
4. **Hotlink the URL on every page.** No storage and no download, but breaks when the host
   disappears and sends every visitor's request to a third party.

---

## Non-goals

- An image field on `Entity` / `EntityVersion`, and an upload control inside the master edit form
  (the master page has its own Logo block).
- Image cropping or resizing UI, or several sizes. One stored image; the page scales it with CSS.
- Logos on projects, models, datasets, tasks or other non-catalog entities.
- Refreshing a stored image when a remote URL's content changes with the URL text unchanged.

---

## Consequences

- A Pillow dependency and the `fetch_logo` helper, with its own SSRF, size and deadline tests.
- Two nullable files per item and one per catalog and group. Replacing, withdrawing, discarding
  and deleting must delete the unused file, or storage accumulates orphans.
- A logo change on a master reaches a catalog only through the existing master-changed notice, pull-in
  and curation.
- On deploy, no existing page changes until someone sets a logo.
- The production bucket stays private and the logo URLs never expire; every logo view passes through
  the app, and the unguessable file name is the only access check. The logos need no environment
  variable of their own.
- A stored file written inside a transaction that later rolls back stays orphaned.
- DNS rebinding between the address check and the connect is accepted as a residual risk.
- Downloads run in the request, one after another, so adding many masters whose logo URLs are
  slow can take up to the deadline for each of them.

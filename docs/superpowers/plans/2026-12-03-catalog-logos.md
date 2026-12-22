# Catalog Logos Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Optional logos for catalogs, catalog groups and catalog items, with the item logo as a curated metadata URL downloaded into a per-copy stored image.

**Architecture:** `Catalog.logo` and `CatalogGroup.logo` are `ImageField`s set by a catalog Admin. `CatalogItem.logo` (live) and `CatalogItem.pending_logo` mirror `live_metadata` / `pending_metadata`; the item's `logo_url` metadata URL is downloaded in the view (never inside a lifecycle row lock) and curation moves the file with the metadata. Pages show item logo, then (item page only) group logo, then the default icon.

**Tech Stack:** Django 5.x, Pydantic 2, Pillow (new), django-storages S3 in production.

**Spec:** `docs/ADRs/0040-catalog-logos.md`

## Global Constraints

- Run tests with `docker compose exec app python manage.py test <paths> --settings pipes.settings.local` (CLAUDE.md §7). Pillow needs `docker compose build app` once, then `docker compose up -d`. Never use a local virtualenv.
- Non-model, non-view modules live in `pipes/catalog/helpers/` (CLAUDE.md §8). No loose files under `pipes/catalog/`.
- Every UI confirmation is a centered Bootstrap modal, never `confirm()`; square corners except avatars/badges/icon tiles (user preferences).
- Additive, data-preserving migration only: all new columns nullable, no backfill (deployed catalog tables hold real data).
- Logo limits (ADR 0040 §3): `http`/`https` only; 5 s timeout; 2 MB response cap; at most 3 redirects; PNG/JPEG/WebP/GIF verified with Pillow; SVG refused; re-encoded by Pillow; every hop's address must be public (not loopback, private, link-local, reserved).
- Only the lifecycle module writes curation state; a lifecycle function never does network I/O (ADR 0040 §4).
- A logo download failure never blocks add, pull-in, save or curate; it appends `Logo could not be loaded: <reason>` to the item history.
- `pending_logo` is shown only to viewers passing `can_see_pending`; the API never returns pending images.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

- A logo URL that resolves to a private/internal address (or redirects to one) is refused with a message, and the add/pull-in still succeeds. Pinned in Task 1 and Task 5.
- Saving the curation form with the `logo_url` text box emptied validates (blank becomes `None`) and deletes `pending_logo`. Pinned in Task 3 and Task 5.
- A remote file that is SVG, HTML, over 2 MB or a huge-pixel image stores nothing. Pinned in Task 1.
- Withdraw then re-curate keeps the logo; discard, replace and permanent delete leave no orphan file. Pinned in Task 2 and Task 4.
- An anonymous visitor never gets `pending_logo`, a non-approved item's logo, or a logo for a status-only row (default icon instead). Pinned in Task 7 and Task 8.

---

### Task 1: Pillow, logo storage alias and the download helper

**Files:**
- Modify: `requirements/base.txt` (add `Pillow==11.3.0`, or the newest 11.x that installs), `pipes/settings/base.py` (STORAGES), `pipes/settings/production.py` (STORAGES)
- Create: `pipes/catalog/helpers/logo.py`
- Test: `pipes/catalog/tests/test_logo.py`

**Interfaces:**
- Produces (all in `pipes/catalog/helpers/logo.py`):
  - `class LogoError(Exception)` with `.message: str`
  - `MAX_LOGO_BYTES = 2 * 1024 * 1024`, `MAX_LOGO_PIXELS = 16_000_000`, `MAX_REDIRECTS = 3`, `FETCH_TIMEOUT = 5`
  - `validate_logo_bytes(data: bytes) -> ContentFile` (Pillow-verified, re-encoded; name `logo.<png|jpg|webp|gif>`)
  - `is_public_address(ip: str) -> bool`
  - `_http_get(url: str) -> bytes` (the only network call; checks scheme, resolves the host, refuses non-public addresses per hop, enforces timeout/size/redirects)
  - `fetch_logo(url: str) -> ContentFile`
  - `@dataclass LogoResult: url: str; file: ContentFile | None = None; error: str | None = None`
  - `prepare_logo(url: str | None) -> LogoResult` (blank → `LogoResult('')`; a `LogoError` becomes `error`)
  - `prepare_logo_if_changed(old_metadata: dict | None, new_metadata: dict | None) -> LogoResult | None` (`None` when the trimmed `logo_url` values are equal)
  - `logo_storage()` (callable returning `django.core.files.storage.storages['catalog_logos']`) and `logo_upload_to(instance, filename) -> str` (`<model-name>/<pk or 'new'>/<uuid4hex>.<ext>`)
  - `delete_stored(name: str | None) -> None` (deletes from `logo_storage()` on `transaction.on_commit`; no-op for blank)

- [ ] **Step 1: Write failing tests** in `test_logo.py`:
  - `test_validate_png_returns_png_file` (a 10×10 PNG built with Pillow → `.name` ends `.png`); `test_validate_rejects_svg_text` (`<svg …>` bytes → `LogoError`); `test_validate_rejects_html`; `test_validate_rejects_over_pixel_cap` (patch `MAX_LOGO_PIXELS` to 50, a 10×10 image → `LogoError`); `test_gif_is_reencoded` (output bytes differ from input and still open in Pillow).
  - `test_is_public_address` parametrised over `127.0.0.1`, `10.0.0.5`, `192.168.1.1`, `169.254.169.254`, `::1`, `fe80::1` (False) and `8.8.8.8` (True).
  - `test_fetch_refuses_file_and_ftp_scheme`; `test_http_get_refuses_private_resolved_address` (patch `socket.getaddrinfo` to return `10.0.0.5`; assert `LogoError`, no connection attempted); `test_http_get_refuses_redirect_to_private` (first hop public, `Location` points to a host resolving to `169.254.169.254`); `test_fetch_refuses_over_size` (patch `_http_get` to return `MAX_LOGO_BYTES + 1` bytes → `LogoError`, but check the cap is also enforced inside `_http_get` by reading in chunks).
  - `test_prepare_logo_blank_is_cleared` (`prepare_logo('')` → `LogoResult('', None, None)`), `test_prepare_logo_error_is_captured` (patch `fetch_logo` to raise → `.error == message`, `.file is None`), `test_prepare_if_changed_none_when_equal` (whitespace-trimmed equal values → `None`), `test_prepare_if_changed_fetches_when_different`.
- [ ] **Step 2: Run `docker compose exec app python manage.py test pipes.catalog.tests.test_logo --settings pipes.settings.local`.** Expected: ImportError / FAIL.
- [ ] **Step 3: Implement the interfaces above.** Add `"catalog_logos": {"BACKEND": "django.core.files.storage.FileSystemStorage"}` to `STORAGES` in `base.py`; in `production.py` set `STORAGES["catalog_logos"] = {"BACKEND": "storages.backends.s3boto3.S3Boto3Storage", "OPTIONS": {"location": "catalog-logos", "querystring_auth": False, "file_overwrite": False}}` so logo URLs are unsigned and never expire (requires a public-read bucket policy on the `catalog-logos/` prefix; Task 9 documents it). Use `urllib.request` with a redirect handler that re-checks the address on every hop. Known limit, accepted: DNS rebinding between the check and the connect.
- [ ] **Step 4: Rebuild and run the tests.** `docker compose build app && docker compose up -d`, then the Step 2 command. Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): logo download and validation helper`.

---

### Task 2: Models, migration and file cleanup

**Files:**
- Modify: `pipes/catalog/models.py` (`Catalog.logo`, `CatalogGroup.logo`, `CatalogItem.logo`, `CatalogItem.pending_logo`), `pipes/catalog/signals.py`
- Create: `pipes/catalog/migrations/0005_catalog_logos.py` (generate with `makemigrations catalog -n catalog_logos`)
- Test: `pipes/catalog/tests/test_logo_models.py`

**Interfaces:**
- Consumes: `logo_storage`, `logo_upload_to`, `delete_stored` from Task 1.
- Produces: four nullable `ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True, max_length=255)`. `post_delete` receivers on `Catalog`, `CatalogGroup`, `CatalogItem` call `delete_stored` for each of their logo names.

- [ ] **Step 1: Write failing tests** (use `override_settings(MEDIA_ROOT=<tempdir>)`, `self.captureOnCommitCallbacks(execute=True)`, `make_catalog`/`make_master`/`make_catalog_item` from `factories.py`, and a PNG made with Pillow):
  - `test_new_rows_have_no_logo` (all four fields falsy by default).
  - `test_item_delete_removes_both_files`; `test_group_delete_removes_file`; `test_catalog_delete_removes_catalog_group_and_item_files` (cascade).
  - `test_upload_path_is_under_model_name_and_unique` (two saves of the same filename give different names).
- [ ] **Step 2: Run** `... test pipes.catalog.tests.test_logo_models ...`. Expected: FAIL (no field).
- [ ] **Step 3: Add the fields, generate the migration, add the signal receivers** (receivers registered the way existing `signals.py` receivers are).
- [ ] **Step 4: Run the new tests and `pipes.catalog.tests.test_legacy_migration`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): logo fields on catalog, group and item`.

---

### Task 3: `logo_url` metadata field in the catalog schemas

**Files:**
- Modify: `pipes/family/common/schemas.py`, `pipes/family/contrib/default/schemas/catalog_model.py`, `pipes/family/contrib/default/schemas/catalog_dataset.py`
- Test: `pipes/family/tests/test_catalog_logo_field.py`

**Interfaces:**
- Produces: `class LogoMixin(BaseModel)` in `pipes/family/common/schemas.py` with `logo_url: Optional[str] = Field(default=None, max_length=2048, description="URL of a logo image (http or https).")`, a `field_validator('logo_url', mode='before')` turning blank/whitespace into `None`, and a validator refusing anything not starting `http://` or `https://`. `CatalogModelSchema` and `CatalogDatasetSchema` (default) inherit it; GSC `ToolSchema` and GSC `CatalogDatasetSchema` inherit transitively (verify, add the mixin explicitly if they do not).

- [ ] **Step 1: Write failing tests** using `get_catalog_schema_class(family, kind)` for `('default','catalog_model')`, `('default','catalog_dataset')`, `('gsc','catalog_model')`, `('gsc','catalog_dataset')`: `test_logo_optional` (valid metadata without `logo_url` validates), `test_logo_accepts_https_url`, `test_logo_blank_becomes_none`, `test_logo_rejects_ftp_and_javascript_urls`, `test_logo_rejects_over_2048_chars`, `test_form_shows_logo_text_input` (`build_metadata_form_fields({...}, schema)['fields']` contains a text field named `logo_url`).
- [ ] **Step 2: Run** `... test pipes.family.tests.test_catalog_logo_field ...`. Expected: FAIL.
- [ ] **Step 3: Implement** the mixin and inheritance.
- [ ] **Step 4: Run the new tests plus `pipes.family` and `pipes.docs` tests** (schema docs auto-discover). Expected: PASS.
- [ ] **Step 5: Commit** `feat(family): optional logo URL in catalog schemas`.

---

### Task 4: Lifecycle moves the logo with the metadata

**Files:**
- Modify: `pipes/catalog/helpers/lifecycle.py`
- Test: `pipes/catalog/tests/test_lifecycle_logo.py`

**Interfaces:**
- Consumes: `LogoResult`, `delete_stored` (Task 1); model fields (Task 2).
- Produces (all keyword `logo: LogoResult | None = None`; `None` = leave `pending_logo` alone):
  - `add_to_catalog(catalog, entity, user, pre_approve_public=False, group=None, logo=None)`
  - `pull_in(item, user, logo=None)`
  - `update_pending_metadata(item, metadata, user, logo=None)`
  - `reload_logo(item, user, logo: LogoResult)`: needs a pending copy In Curation and a non-blank `pending_metadata["logo_url"]`, else `TransitionError`
  - `set_pending_logo_upload(item, user, file: ContentFile, build_url: Callable[[str], str])`: In Curation only; saves `file` to `pending_logo`, sets `pending_metadata["logo_url"] = build_url(item.pending_logo.url)`
  - `curate`, `withdraw_curation`, `discard_pending` move/delete files as ADR 0040 §4 tabulates.
  - Applying a `LogoResult`: `file` set → replace `pending_logo` (old file deleted on commit); `url == ''` → delete `pending_logo`; `error` set → delete the now-mismatched `pending_logo` and `append_history(item, user, f'Logo could not be loaded: {error}')`.

- [ ] **Step 1: Write failing tests** (temp `MEDIA_ROOT`, `captureOnCommitCallbacks(execute=True)`):
  - `test_add_with_logo_result_sets_pending_logo`; `test_add_with_error_adds_item_and_records_history` (item exists, `pending_logo` empty, `note` contains `Logo could not be loaded: boom`).
  - `test_pull_in_replaces_pending_logo_and_deletes_old_file`; `test_pull_in_logo_none_keeps_pending_logo`.
  - `test_update_pending_blank_logo_deletes_pending_logo` (`LogoResult('')`).
  - `test_curate_moves_pending_logo_to_live` (`logo.name` equals old `pending_logo.name`, `pending_logo` empty, previous live file deleted).
  - `test_withdraw_without_pending_moves_live_logo_back_to_pending`; `test_withdraw_with_pending_deletes_live_logo`; `test_withdraw_then_curate_round_trip_keeps_logo`.
  - `test_discard_pending_deletes_pending_logo_file`.
  - `test_reload_logo_requires_in_curation` and `test_reload_logo_sets_file`.
  - `test_set_pending_logo_upload_sets_file_and_metadata_url_and_changes_content_fingerprint`; `test_upload_refused_when_not_in_curation`.
  - `test_upload_makes_pre_approval_not_apply` (pre-approved item, upload, curate → `approved_public` stays False and the "Pre-approval not applied" history line is present).
- [ ] **Step 2: Run** `... test pipes.catalog.tests.test_lifecycle_logo ...`. Expected: FAIL.
- [ ] **Step 3: Implement.** One private helper `_apply_logo_result(item, user, logo)` shared by the four callers; `_move_logo(item, src, dst)` assigns the stored name string between fields; file deletion always through `delete_stored` (post-commit).
- [ ] **Step 4: Run the new tests and `test_lifecycle`, `test_pre_approval_curation`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): lifecycle moves item logos with curation`.

---

### Task 5: Views download before the lock; upload and reload actions

**Files:**
- Modify: `pipes/catalog/views/CatalogItemActionView.py`, `pipes/catalog/views/CatalogItemAddView.py`, `pipes/catalog/views/CatalogMasterSubmitToCatalogView.py`
- Test: `pipes/catalog/tests/test_catalog_item_logo_views.py`

**Interfaces:**
- Consumes: `prepare_logo`, `prepare_logo_if_changed`, `validate_logo_bytes`, `MAX_LOGO_BYTES` (Task 1); lifecycle signatures (Task 4).
- Produces: `CatalogItemActionView` actions `upload_logo` (multipart field `logo_file`) and `reload_logo`, both in `SUCCESS_MESSAGES` (`'The logo was saved.'`, `'The logo was reloaded.'`). Logo prefetch happens in `post()` before the `transaction.atomic()` in `_apply`: `pull_in` → `prepare_logo(master_metadata.get('logo_url'))`; `save`/`return`/`curate` on an In Curation item → `prepare_logo_if_changed(item.pending_metadata, <validated form metadata>)`, dropped if the locked step's validated `logo_url` differs from the prefetched `url`; `reload_logo` → `prepare_logo(item.pending_metadata.get('logo_url'))`. After a successful action whose `LogoResult.error` is set, add `messages.warning(request, f'Logo could not be loaded: {error}')`. `CatalogItemAddView` and `CatalogMasterSubmitToCatalogView` prefetch `prepare_logo(master logo_url)` per entity before their atomic block and pass `logo=`.

- [ ] **Step 1: Write failing tests** (patch `pipes.catalog.helpers.logo._http_get` to return PNG bytes or raise `LogoError`; no real network):
  - `test_add_view_downloads_master_logo_into_pending_logo`; `test_add_view_private_host_url_still_adds_item_with_warning` (patch `socket.getaddrinfo` to `10.0.0.5`; item exists, no file, history line, warning message).
  - `test_submit_to_catalog_downloads_logo`.
  - `test_pull_in_downloads_new_master_url`.
  - `test_save_with_changed_logo_url_downloads`; `test_save_with_same_url_does_not_download` (patched `_http_get` call count 0); `test_save_with_blank_logo_field_validates_and_clears_pending_logo`.
  - `test_download_is_not_called_inside_the_row_lock` (patch `_http_get` with a function that asserts `connection.in_atomic_block` is False for the action post).
  - `test_upload_logo_stores_file_and_writes_metadata_url`; `test_upload_rejects_non_image`; `test_upload_rejects_over_size`; `test_upload_requires_curator_and_in_curation` (403 / error message); `test_reload_logo_retries_failed_download`.
  - `test_curate_after_logo_change_moves_logo_to_live`.
- [ ] **Step 2: Run** `... test pipes.catalog.tests.test_catalog_item_logo_views ...`. Expected: FAIL.
- [ ] **Step 3: Implement** the view changes above; `build_url` for uploads makes a relative storage URL absolute with `request.build_absolute_uri`.
- [ ] **Step 4: Run the new tests plus `test_catalog_item_action_view`, `test_catalog_item_add_remove_views`, `test_catalog_master_submit_view`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): download item logos in the views, upload and reload actions`.

---

### Task 6: Catalog and group logo endpoint

**Files:**
- Create: `pipes/catalog/views/CatalogLogoView.py`
- Modify: `pipes/catalog/urls.py`, `pipes/catalog/views/__init__.py`
- Test: `pipes/catalog/tests/test_catalog_logo_view.py`

**Interfaces:**
- Produces: `CatalogLogoView` (`catalog_logo`, `POST /catalogs/<pk>/logo/`, `LoginRequiredMixin`, catalog Admin only via `is_catalog_admin`, else 403). Fields: `target` (`catalog` or `group:<pk>`, a group of another catalog → 404), `logo_file`, `logo_url`, `remove` (`1`). Precedence: `remove` → clear; else file; else URL. Validation and download use Task 1 helpers; a `LogoError` shows `messages.error` and changes nothing. A replaced or removed file goes through `delete_stored`. Redirects to `catalog_detail`.

- [ ] **Step 1: Write failing tests:** `test_admin_uploads_catalog_logo`, `test_admin_sets_group_logo_from_url` (patched `_http_get`), `test_remove_clears_and_deletes_file`, `test_replace_deletes_old_file`, `test_non_admin_forbidden` (Curator and Viewer → 403), `test_group_of_other_catalog_404`, `test_bad_image_rejected_nothing_changed`, `test_private_host_url_rejected`, `test_anonymous_redirected_to_login`.
- [ ] **Step 2: Run** `... test pipes.catalog.tests.test_catalog_logo_view ...`. Expected: FAIL.
- [ ] **Step 3: Implement the view and URL.** The Manage page posts here with its own `<form enctype="multipart/form-data">` (never nested in `catalog-edit-form`, see the comment at `catalog-detail.html:162`); the form templates land in Task 7.
- [ ] **Step 4: Run the new tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): catalog and group logo endpoint`.

---

### Task 7: Display, with default-icon fallback

**Files:**
- Modify: `pipes/catalog/templatetags/catalog_tags.py`; `pipes/catalog/helpers/list_entries.py`; `pipes/catalog/views/CatalogItemDetailView.py` (`build_item_context`); `pipes/home/static/css/base.css` (avatar image rule); templates `catalog-list.html`, `catalog-detail.html`, `catalog-browse.html`, `catalog-item-detail.html`, `catalog-model-list.html`, `catalog-dataset-list.html`, `mycatalog.html`, `catalog-left-sidebar.html` (only if it lists catalogs), `partials/catalog-manage-item-card.html`, `partials/browse-list-table.html`, `partials/catalog-item-pending-block.html`
- Create: `pipes/catalog/templates/partials/logo-or-icon.html`
- Test: `pipes/catalog/tests/test_catalog_logo_display.py`

**Interfaces:**
- Produces: inclusion tag `{% logo_or_icon logo icon_class alt %}` rendering `<img src="{{ logo.url }}" alt="{{ alt }}" class="catalog-logo-img" loading="lazy">` when `logo` is truthy, else `<i class="fa-solid {{ icon_class }}">`. `build_item_context` adds `logo` (live `item.logo`), `group_logo`, `shown_logo` (`item.logo` else `item.group.logo`, item page only) and, only when `see_pending`, `pending_logo`, plus `logo_load_failed` (pending copy has a `logo_url` but no `pending_logo`). `list_entries` set `entity.logo` to the first visible live copy's `logo` (anonymous entries already carry `logo` as a model field).

- [ ] **Step 1: Write failing tests** (render pages with the Django test client, assert on `<img` / `fa-` markup):
  - Item page: `test_item_logo_shown`; `test_group_logo_fallback_on_item_page`; `test_default_icon_when_no_logos`; `test_listings_do_not_use_group_logo` (Browse card and model list show the default icon even when the group has a logo).
  - Catalog: `test_catalog_logo_in_list_manage_and_browse_headers`.
  - Visibility: `test_anonymous_never_sees_pending_logo`; `test_anonymous_sees_logo_only_for_live_approved_item`; `test_status_only_row_shows_default_icon`; `test_pending_logo_shown_on_pending_tab_to_curator_only`.
  - Curate page: `test_logo_not_loaded_notice_with_reload_button` (pending URL set, no file); `test_upload_control_only_in_curation_for_curators`.
  - Manage page: `test_group_and_catalog_logo_forms_for_admin_only` (form posts to `catalog_logo`, `enctype="multipart/form-data"`, includes Remove checkbox).
  - Master pages: `test_master_page_shows_logo_url_as_text` (no `<img>`, the URL appears) and `test_master_edit_form_has_logo_field`.
- [ ] **Step 2: Run** `... test pipes.catalog.tests.test_catalog_logo_display ...`. Expected: FAIL.
- [ ] **Step 3: Implement.** Replace each hard-coded icon inside a `.catalog-card-avatar` / `.catalog-list-panel-icon` with the tag; style `.catalog-logo-img` (contain-fit, same box as the avatar; avatars may stay rounded per project rule). Anonymous item header shows `shown_logo` only when present (it has no icon today). Add the logo upload/URL/remove forms to the Catalog Info card and each group header; add the upload form (`action=upload_logo`, with `expected_status`, `pending_fingerprint`, `pending_content_fingerprint` hidden inputs like the other curation forms) and the "Reload logo" button to the pending block. Confirmations stay modals.
- [ ] **Step 4: Run the new tests and the existing catalog view tests** (`pipes.catalog`). Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): show logos with group and default-icon fallback`.

---

### Task 8: REST API `logo`

**Files:**
- Modify: `pipes/catalog/serializers.py`
- Test: `pipes/catalog/tests/test_catalog_api.py` (extend)

**Interfaces:**
- Produces: `logo: str | None` (URL of the hosted stored image, not the metadata `logo_url`) on `CatalogListSerializer`, `CatalogDetailSerializer` and `CatalogItemSlimSerializer` (hence Full). Item `logo` is `obj.logo.url` (absolute via the request when relative), `None` without a live logo. Groups and `pending_logo` are never serialized.

- [ ] **Step 1: Write failing tests:** `test_item_logo_present_for_live_item`, `test_item_logo_null_without_logo`, `test_status_only_row_has_null_logo`, `test_pending_logo_never_in_response` (response JSON contains no pending file name), `test_catalog_list_and_detail_include_logo`, `test_anonymous_item_detail_logo_for_approved_item`.
- [ ] **Step 2: Run** `... test pipes.catalog.tests.test_catalog_api ...`. Expected: FAIL.
- [ ] **Step 3: Implement** with `SerializerMethodField`s typed `-> str | None` (keeps drf-spectacular happy).
- [ ] **Step 4: Run** the same tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(catalog): logo in the catalog API`.

---

### Task 9: Docs, examples, deployment notes and full run

**Files:**
- Modify: `docs/ADRs/0040-catalog-logos.md` (§5 and §7 to match the build: a dedicated `catalog_logo` endpoint on the Manage page instead of the edit forms, the anonymous item header, `logo_storage` alias, status Accepted, `Updated` date), `docs/ADRs/0029-catalog-item-versioning-and-curation-workflow.md`, `docs/ADRs/0012-catalog-design.md`, `docs/ADRs/0019-catalog-api.md`, `docs/ADRs/0014-s3-media-storage.md`, `CLAUDE.md` (tree: `helpers/logo.py`, `CatalogLogoView`, `catalog_logos` storage), `docs/claude/02-project-structures.md` (catalog entry), `docs/claude/04-adrs-table.md` (status wording if needed), `deployment/storage.md` and `deployment/secrets.md` (the `catalog-logos/` prefix needs public read, no new env var), `example-data/` (add an optional `logo_url` line to one catalog model and one dataset sample), `cli/README.md` only if CLI output changes (it does not)
- Test: none new

- [ ] **Step 1: Update each document above.** ADRs state the current system, not history (CLAUDE.md §5).
- [ ] **Step 2: Run the full affected suites:** `docker compose exec app python manage.py test pipes.catalog pipes.family pipes.config pipes.docs --settings pipes.settings.local`. Expected: all PASS.
- [ ] **Step 3: Run `docker compose exec app python manage.py makemigrations --check --dry-run --settings pipes.settings.local`.** Expected: "No changes detected".
- [ ] **Step 4: Dry-run the migration on a copy of data:** `migrate catalog 0004` then `migrate catalog` (reversible check). Expected: both succeed, existing rows keep NULL logos.
- [ ] **Step 5: Commit** `docs(catalog): ADR 0040 accepted, logo documentation and examples`.

---

## Self-review

- **Spec coverage:** §1 models → Task 2; §2 schema field and master text-only display → Tasks 3, 7; §3 download rules → Task 1; §4 lifecycle table → Tasks 4, 5; §5 upload and remove → Tasks 5, 6, 7 (catalog/group via a dedicated endpoint, a deliberate change from "edit forms", reflected in Task 9's ADR edit); §6 pre-approval → Task 4 test; §7 precedence and visibility → Task 7; §8 API → Task 8; §9 config intake needs no code, only the schema field (Task 3) and example data (Task 9). The ADR's open points are decided here: a dedicated unsigned `catalog_logos` storage alias with a public-read prefix, and uploaded item logos write that stable URL into metadata.
- **Names:** `LogoResult`, `prepare_logo`, `prepare_logo_if_changed`, `reload_logo`, `set_pending_logo_upload`, `catalog_logo`, `logo_or_icon` are used identically in every task that mentions them.

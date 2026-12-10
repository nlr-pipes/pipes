# PIPES User Documentation — Wagtail Sources

This folder is the source of the user documentation served at `/docs/` (Wagtail CMS). Each Markdown file
is one Wagtail page. The `load_docs` management command turns these files into published Wagtail pages,
attaches the page-help docs to their app pages, and builds the Documentation menu. The production container
runs it on every start (see §2).

```
docs/wagtail/
├── README.md        ← you are here: how loading works, file conventions, and the page index
├── home-doc.md      ← the docs landing page (/docs/)
├── full-docs/       ← guides listed in the Documentation menu (FullDoc pages), in menu order
└── side-docs/       ← page help shown in the right-hand "?" panel of app pages (SideDoc pages)
    ├── project-space/
    │   └── configs/ ← Project Space config list / new / edit
    ├── catalog-space/
    │   └── configs/ ← Models (Tools) and Datasets: lists, new config, config page
    ├── access/
    └── account/
```

---

## 1. How the two kinds of docs work

| | **FullDoc** | **SideDoc** |
|---|---|---|
| Where it shows | Main content area under **Documentation** (`/docs/...`) | Right-hand help panel on an app page (toggled with the **?** icon at the top of the right sidebar) |
| How users find it | The Documentation menu in the docs left sidebar | Automatically, when the page they are on has a SideDoc attached |
| Length | Full guides; can be long | Short. The panel is narrow, so aim for a screen or two |
| Linked to app pages by | — | A `ViewSideDocBinding` keyed on the Django **URL name** (for example `project_overview`) |

One SideDoc can be attached to **many** URL names. For example, the single "Updating a Record" SideDoc
covers every Project Space *Update* page.

---

## 2. How the docs get into Wagtail (`load_docs`)

`pipes/docs/management/commands/load_docs.py` reads this folder and, in one transaction:

- creates the HomeDoc if there isn't one, and points the default site at it if the site still shows
  Wagtail's placeholder "Welcome" page
- creates the **Schema Reference** page (SchemaDoc) if there isn't one, so the sidebar's schema links work
- creates every FullDoc and SideDoc under the HomeDoc (matched by slug) and publishes them, turning
  `doc:` links into Wagtail internal page links
- attaches each SideDoc to its URL names
- adds the FullDocs to the Documentation menu, in file order

Every page is validated against the docs' block definitions before anything is saved. If anything fails,
nothing is saved.

### On deploy

`production/entrypoint.sh` runs `python manage.py load_docs` on every container start, after
`sync_families`. Without `--update`, it **only creates what's missing**. Pages, bindings, and menu items
that already exist are never changed, so edits made in Wagtail survive deploys. A brand-new environment
gets the full docs site on first start, and later releases add any new pages automatically.

### When you change an existing page's Markdown

Start-up won't overwrite a page that already exists. To push the new Markdown into Wagtail, run:

```bash
python manage.py load_docs --update --dry-run   # list the pages that differ; saves nothing
python manage.py load_docs --update             # replace them
```

Each replaced page gets a new published revision, so earlier versions stay in Wagtail's page history.
Any edits made in Wagtail to those pages are replaced, so copy edits you want to keep into the Markdown first.
Pages are matched by slug, so don't rename a slug in Wagtail if you want `--update` to keep updating that page.

| Option | Effect |
|---|---|
| *(none)* | Creates whatever is missing. Pages whose content differs from the Markdown are reported as *differs, kept*. |
| `--update` | Overwrites pages that differ (new published revision), re-points bindings, and renames menu items. |
| `--dry-run` | Reports what would change and saves nothing. |
| `--source PATH` | Reads a different folder (default: `docs/wagtail`). |

### Locally (Docker)

```bash
docker compose exec app python manage.py load_docs --dry-run --settings pipes.settings.local
docker compose exec app python manage.py load_docs --settings pipes.settings.local
```

The tests in `pipes/docs/tests/test_load_docs.py` load this whole folder. They fail if any page doesn't
validate, a SideDoc names a URL that doesn't exist, or a `doc:` link points at a missing page.

---

## 3. Writing and editing a page

### File layout

Every file starts with a setup header, then a `---` line, then the page body:

```markdown
# SideDoc — My Projects

- **Page type:** SideDoc
- **Title:** My Projects
- **Slug:** `help-project-list`
- **Attach to URL names:** `project_list`

---

Page body in Markdown…
```

| Header field | Used for |
|---|---|
| **Page type** | `FullDoc`, `SideDoc`, or `HomeDoc`. FullDocs live in `full-docs/`, SideDocs in `side-docs/` |
| **Title** | The page title; for a SideDoc, also the help panel's header, so keep it short |
| **Slug** | The page's URL segment (`/docs/<slug>/`) and how `load_docs` matches the page on later runs |
| **Docs menu name** | FullDocs only: the label in the Documentation menu |
| **Attach to URL names** | SideDocs only: the Django URL names whose pages show this help |
| **Reached from**, **Note** | Notes for writers only; not loaded |

To add a guide, add a numbered file to `full-docs/`; the number sets its place in the menu. To add page help,
add a file under `side-docs/`, list its URL names, and add a row to the index in §4.

### Supported Markdown

| In the Markdown file | Becomes |
|---|---|
| `##`, `###`, `####` headings, paragraphs, bullet and numbered lists (nesting by indentation), **bold**, *italic* | A **Rich Text** block. Consecutive ones share one block. Headings stay inside rich text so they pick up the help panel's CSS. |
| `> [!INFO]`, `> [!TIP]`, `> [!WARNING]`, `> [!DANGER]` followed by `>` lines | A **Callout** block of that type |
| Markdown tables | A **Table** block; the first row is the header. Cells are plain text, so put links in the text around a table. |
| Fenced code (```` ```toml ````, `bash`, `json`, `yaml`, or no language) | A **Code** block |
| `` `inline code` `` | Plain text (the rich text editor has no inline-code style) |
| `[Guide name](doc:<slug>)` | A link to another docs page by slug, for example `[Curator Guide](doc:curator-guide)`. Stored as a Wagtail internal page link, so it survives page moves. |
| `[Section](doc:<slug>#<anchor>)` | A link to a heading on another docs page, for example `[Managing your groups](doc:roles-and-access#managing-your-groups)`. Stored as the page's URL plus `#anchor`, because Wagtail page links can't hold a fragment. The anchor must match a heading on that page; the tests check this. |
| `[text](/path/)`, `[text](https://…)`, `[text](mailto:…)` | A normal link. Other URL schemes are shown as plain text. |
| `[Screenshot: ...]` | Skipped; placeholder for a future image |

Every page help doc ends with a **Learn more** link to the guide, or the guide section, that covers it.

### Section anchors

Every H2–H4 heading on a docs page gets an anchor when the page renders, so any section can be linked:
`/docs/roles-and-access/#managing-your-groups`. Hovering a heading shows a link icon that points at it.
The anchor is the heading text in lowercase, with punctuation dropped and spaces turned into dashes
(`Step 1 — Edit` → `step-1-edit`). A repeated heading on the same page gets `-2`, `-3`, and so on.
Because anchors are added at render time, headings written in the Wagtail editor get them too. Renaming a
heading changes its anchor, so update any `doc:<slug>#<anchor>` links to it; the tests flag the ones you miss.

### Labels vary by family

PIPES uses the active **family** (chosen in the family selector at the top right of the sub-navigation) to label
things. These docs use the **default** family's words. In the **GSC** family the same items are labeled:

| Default family | GSC family |
|---|---|
| Project / Projects | Use Case / Use Cases |
| Project Run / Runs | Scenario / Scenarios |
| Model / Models | Tool / Tools |
| Model Run / Model Runs | Tool Run / Tool Runs |
| Dataset / Datasets | Dataset / Datasets |
| Catalog Model / Models | Tool / Tools |

---

## 4. SideDoc binding index

Each row is one SideDoc page; `load_docs` attaches it to every URL name listed. The **Shows?** column says
whether the page currently renders the right-hand help panel (see §4a).

### Project Space

| SideDoc title | File | URL name(s) to attach | Shows? |
|---|---|---|---|
| Project Space | `side-docs/project-space/project-space-home.md` | `project_space` | ✅ |
| My Projects | `side-docs/project-space/project-list.md` | `project_list` | ✅ |
| Milestones | `side-docs/project-space/milestones.md` | `project_milestone_list` | ✅ |
| Project Overview | `side-docs/project-space/project-overview.md` | `project_overview` | ✅ |
| Project Runs | `side-docs/project-space/project-runs.md` | `project_run_list` | ✅ |
| Project Run Detail | `side-docs/project-space/project-run-detail.md` | `project_run_detail` | ✅ |
| Pipeline | `side-docs/project-space/pipeline.md` | `entity_pipeline` | ✅ |
| Timeline | `side-docs/project-space/timeline.md` | `entity_timeline` | ✅ |
| Teams | `side-docs/project-space/teams.md` | `project_team_list`, `project_team_detail`, `project_team_create` | ✅ |
| Models | `side-docs/project-space/models.md` | `project_model_list` | ✅ |
| Model Detail | `side-docs/project-space/model-detail.md` | `project_model_detail` | ✅ |
| Model Run Detail | `side-docs/project-space/model-run-detail.md` | `project_model_run_detail` | ✅ |
| Datasets | `side-docs/project-space/datasets.md` | `project_dataset_list` | ✅ |
| Dataset Detail | `side-docs/project-space/dataset-detail.md` | `project_dataset_detail` | ✅ |
| Tasks | `side-docs/project-space/tasks.md` | `project_task_list`, `project_task_detail` | ✅ |
| Updating a Record | `side-docs/project-space/updating-records.md` | `project_update`, `project_run_update`, `project_model_update`, `project_model_run_update`, `project_dataset_update`, `project_task_update`, `project_team_update` | ✅ |
| Project Access | `side-docs/project-space/project-access.md` | `project_access_group_list`, `project_access_role_list` | ✅ |
| Diagrams | `side-docs/project-space/diagrams.md` | `diagram_record_list`, `diagram_record_create` | ✅ |

### Project Space → Configs

| SideDoc title | File | URL name(s) to attach | Shows? |
|---|---|---|---|
| Configs of My Projects | `side-docs/project-space/configs/config-list.md` | `myproject_config_record_list` | ✅ |
| New Project Config | `side-docs/project-space/configs/new-config.md` | `myproject_config_record_create` | ✅ |
| Project Config (Draft / Validated / Submitted) | `side-docs/project-space/configs/config.md` | `myproject_config_record_update` | ❌ |

### Catalog Space

| SideDoc title | File | URL name(s) to attach | Shows? |
|---|---|---|---|
| Catalog Space | `side-docs/catalog-space/catalog-space-home.md` | `catalog_space` | ✅ |
| Catalogs | `side-docs/catalog-space/catalog-list.md` | `catalog_list` | ✅ logged in only |
| New Catalog | `side-docs/catalog-space/catalog-create.md` | `catalog_create` | ✅ |
| Managing a Catalog | `side-docs/catalog-space/catalog-manage.md` | `catalog_detail` | ✅ |
| Browsing a Catalog | `side-docs/catalog-space/catalog-browse.md` | `catalog_browse` | ❌ |
| Datasets & Examples | `side-docs/catalog-space/catalog-examples.md` | `catalog_examples` | ❌ |
| Master Version | `side-docs/catalog-space/catalog-master.md` | `mycatalog_model_master`, `mycatalog_dataset_master` | ✅ |
| Editing a Master | `side-docs/catalog-space/catalog-master-edit.md` | `mycatalog_model_master_edit`, `mycatalog_dataset_master_edit` | ✅ |
| Catalog Item & Curation | `side-docs/catalog-space/catalog-item.md` | `mycatalog_model_detail`, `mycatalog_dataset_detail` | ✅ logged in only |

### Catalog Space → Configs (Models / Tools and Datasets)

Each catalog kind has its own URL names, so models and datasets get separate SideDocs.

| SideDoc title | File | URL name(s) to attach | Shows? |
|---|---|---|---|
| Models in Catalog Space (Draft Configs + Submitted Configs list) | `side-docs/catalog-space/configs/models-list.md` | `mycatalog_model_list` | ✅ |
| Datasets in Catalog Space (Draft Configs + Submitted Configs list) | `side-docs/catalog-space/configs/datasets-list.md` | `mycatalog_dataset_list` | ✅ |
| New Model Config | `side-docs/catalog-space/configs/new-model-config.md` | `mycatalog_model_config_record_create` | ✅ |
| New Dataset Config | `side-docs/catalog-space/configs/new-dataset-config.md` | `mycatalog_dataset_config_record_create` | ✅ |
| Model Config (Draft / Validated / Submitted) | `side-docs/catalog-space/configs/model-config.md` | `mycatalog_model_config_record_update` | ❌ |
| Dataset Config (Draft / Validated / Submitted) | `side-docs/catalog-space/configs/dataset-config.md` | `mycatalog_dataset_config_record_update` | ❌ |

> **How "draft vs. submitted" maps to pages.** A config in **Draft** or **Validated** is opened from the
> **Draft Configs** table and lives at the config URL (`…_config_record_update`). That one URL also serves the
> read-only **Submitted** state, so its SideDoc covers all three states in separate sections. The rows under
> **Submitted Configs** link to the **master** page (`mycatalog_*_master`), not back to the config. The
> *Master Version* SideDoc is therefore the help for a model or dataset once submitted.

### Settings (access) and Account

| SideDoc title | File | URL name(s) to attach | Shows? |
|---|---|---|---|
| My Groups | `side-docs/access/access-groups.md` | `access_group_list`, `myproject_access_group_list`, `mycatalog_access_group_list` | ✅ |
| Access Group | `side-docs/access/access-group-detail.md` | `access_group_detail`, `myproject_access_group_detail`, `mycatalog_access_group_detail`, `access_group_delete`, `myproject_access_group_delete`, `mycatalog_access_group_delete` | ❌ detail / ✅ delete |
| Creating or Editing a Group | `side-docs/access/access-group-form.md` | `access_group_create`, `myproject_access_group_create`, `mycatalog_access_group_create`, `access_group_update`, `myproject_access_group_update`, `mycatalog_access_group_update` | ✅ |
| My Roles | `side-docs/access/access-roles.md` | `access_role_list`, `myproject_access_role_list`, `mycatalog_access_role_list` | ✅ |
| Invitations | `side-docs/access/invitations.md` | `access_invitation_list` | ❌ |
| Profile | `side-docs/account/profile.md` | `account_detail` | ✅ |
| Password | `side-docs/account/password.md` | `account_password_change` | ✅ |
| API Key | `side-docs/account/api-key.md` | `account_apikey` | ✅ |

Pages not listed (login, registration, password reset, invitation landing, the terms pages, `/docs/` itself)
hide the right sidebar or are Wagtail pages. The **Getting Started** FullDoc covers them.

### 4a. Pages where the help panel does not currently appear

Binding a SideDoc to these URL names succeeds, but the page won't display it. The SideDocs are written anyway,
so they're ready if these pages are changed to show the help panel.

| Page | URL name(s) | Why | Change needed to show SideDocs |
|---|---|---|---|
| Config edit page (Project Space and both catalog kinds) | `myproject_config_record_update`, `mycatalog_model_config_record_update`, `mycatalog_dataset_config_record_update` | `pipes/config/templates/config-record-update.html` overrides `{% block right_sidebar %}` with an empty block | Remove the empty override (or use `{{ block.super }}`) |
| Access group detail | `access_group_detail`, `myproject_access_group_detail`, `mycatalog_access_group_detail` | `pipes/access/templates/access-group-detail.html` overrides the block with an empty one | Same as above |
| Invitations (superuser) | `access_invitation_list` | `pipes/access/templates/access-invitation-list.html` overrides the block with an empty one | Same as above |
| Catalog Browse, Datasets & Examples | `catalog_browse`, `catalog_examples` | The views set `right_sidebar_hidden: True` for every user | Set it only when `is_public_view` |
| Catalog list, catalog item page | `catalog_list`, `mycatalog_model_detail`, `mycatalog_dataset_detail` | Hidden for logged-out visitors only (`is_public_view`) | None needed; logged-in users see SideDocs |

## 5. FullDoc pages (Documentation menu)

Menu order follows the file numbers:

| # | Menu name | Page title | File | Slug |
|---|---|---|---|---|
| 1 | Getting Started | Getting Started with PIPES | `full-docs/01-getting-started.md` | `getting-started` |
| 2 | Roles & Access | Roles, Access Groups & Invitations | `full-docs/02-roles-and-access.md` | `roles-and-access` |
| 3 | Config Records | Working with Config Records | `full-docs/03-config-records.md` | `config-records` |
| 4 | Project Space | Project Space Guide | `full-docs/04-project-space.md` | `project-space` |
| 5 | Catalog Space | Catalog Space Guide | `full-docs/05-catalog-space.md` | `catalog-space` |
| 6 | Publishing to a Catalog | Publishing a Model or Dataset to a Catalog | `full-docs/06-publishing-to-a-catalog.md` | `publishing-to-a-catalog` |
| 7 | Curation | Curator Guide | `full-docs/07-curator-guide.md` | `curator-guide` |
| 8 | Catalog Admin | Catalog Administrator Guide | `full-docs/08-catalog-admin-guide.md` | `catalog-admin-guide` |
| 9 | AI Assistant | Using the AI Assistant | `full-docs/09-ai-assistant.md` | `ai-assistant` |
| 10 | API & CLI | API Keys, REST API & CLI | `full-docs/10-api-and-cli.md` | `api-and-cli` |
| 11 | FAQ & Glossary | FAQ & Glossary | `full-docs/11-faq-and-glossary.md` | `faq-and-glossary` |

Schema reference pages (the **SchemaDoc** page) are generated automatically from the family schemas and are not included here.

---

## 6. Keeping these in sync

These materials were written against the application as of **December 2026** (ADRs up to 0040).
When a page's buttons, labels, or permissions change, update the matching file here and run
`load_docs --update` (see §2).
Exact UI labels are shown in **bold** throughout, so a search for a label finds every place that mentions it.

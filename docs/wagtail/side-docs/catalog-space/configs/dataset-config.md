# SideDoc — Dataset Config

- **Page type:** SideDoc
- **Title:** Dataset Config
- **Slug:** `help-catalog-dataset-config`
- **Attach to URL names:** `mycatalog_dataset_config_record_update`
- **Reached from:** **Datasets** page → **Draft Configs** → config name or **Edit / Submit →**
- **Note:** the same URL serves Draft, Validated, and Submitted configs, so this one SideDoc covers all three states.

---

This page holds one catalog dataset config. The badge next to the name shows where it is:

| Badge | Meaning | What you can do |
|---|---|---|
| **Draft** (grey) | Saved, not checked yet, or changed since it was last checked | Edit, **Save**, **Validate** |
| **Validated** (green) | Checked and ready | **Submit**, or keep editing (any content change puts it back to **Draft**) |
| **Submitted** (blue) | Its datasets have been created in Catalog Space | View only |

## Draft: editing

- Edit the **Name**, the **Format** (**TOML** / **JSON** / **YAML**), and the content in the editor. Changing **Format** doesn't convert your content; it only changes how PIPES reads it. The config's original format is marked.
- **Upload config file…** replaces the editor content with a file from your computer.
- **Save** keeps your work without checking it (*"…" saved.*). If you changed the content or format, the status returns to **Draft**.
- **Cancel** goes back to the **Datasets** list without saving.

## Draft → Validated: checking

Click **Validate**. PIPES saves your edits, then checks:

1. that the content parses as the chosen format, and
2. that every dataset matches the family's catalog schema: required fields, field types, and allowed values.

- **Passed:** *"…" (TOML) validated successfully. Ready to submit.* The badge turns **Validated**.
- **Failed:** errors are listed at the top under **Please fix the following errors:**, each tagged with the format, for example *[TOML] …*. Fix them and **Validate** again.

## Validated → Submitted: creating the datasets

**Submit** is enabled only when the badge is **Validated**. Hover over the disabled button to see why: *Validate first*, *Already submitted*, or *Insufficient permissions*.

Submitting creates one **master** dataset for each entry in the config. You return to the **Datasets** list with *Config submitted. N catalog datasets created. A catalog Admin can now add them to a catalog.* The datasets now appear under **Submitted Configs**, and this config leaves **Draft Configs**.

> [!INFO]
> Submitting does **not** put the datasets in a catalog. Open each dataset from **Submitted Configs** and use **Actions** → **Publish to Catalog**, or ask a catalog Admin to add it.

## Submitted: read only

Once submitted, the name, format, editor, and all buttons are locked. The banner reads *This config has been submitted…*. The config stays as the record of where the datasets came from.

To change a dataset after submission, don't edit the config. Open the dataset from **Datasets** → **Submitted Configs** and use **Actions** → **Edit master version**.

## Right column

- **Collaborators:** the creator and every access group with access to this config, with roles. **Admins** can click **Manage** to attach or detach groups. Otherwise you'll see *Only Admins can manage collaborators.*
- **Comments:** discussion about the config. **Contributors** and above can post. Authors can edit their own comments, and Admins can delete comments. To quote part of the config, select text in the editor and click the quote button that appears.

## Actions menu

**Actions** → **Danger Zone** → **Delete Config** deletes a config that hasn't been submitted (Admin only). Submitted configs can't be deleted.

## Who can do what

| Action | Minimum role on this config |
|---|---|
| View | Viewer (read only; fields and buttons disabled) |
| Save, Validate, Submit, comment | Contributor |
| Manage collaborators, delete | Admin |

**Learn more:** [Publishing to a Catalog](doc:publishing-to-a-catalog)

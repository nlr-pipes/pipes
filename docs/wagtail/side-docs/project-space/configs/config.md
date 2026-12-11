# SideDoc — Project Config

- **Page type:** SideDoc
- **Title:** Project Config
- **Slug:** `help-project-config`
- **Attach to URL names:** `myproject_config_record_update`
- **Reached from:** **Configs** → **Records** → a config name, or right after saving a new config
- **Note:** the same URL serves Draft, Validated, and Submitted configs, so this SideDoc covers all three states.

---

This page holds one Project Space config. The badge next to the name shows its status:

| Badge | Meaning | What you can do |
|---|---|---|
| **Draft** (grey) | Saved but not checked, or changed since it was checked | Edit, **Save**, **Validate** |
| **Validated** (green) | Checked and ready | **Submit**, or keep editing (a content change puts it back to **Draft**) |
| **Submitted** (blue) | Its records were created | View only |

The **Config Context** box shows where the records go: a new top-level project, or under the highlighted record in the chain.

## Editing (Draft)

- Edit the **Name**, **Format**, and content. Changing **Format** doesn't convert your content; it tells PIPES how to read it. The original format is marked.
- **Upload config file…** replaces the content with a file.
- **Save** stores your work without checking it. Changing the content or format resets the status to **Draft**.
- **Cancel** returns to the list.

## Checking (Validate)

Click **Validate**. PIPES saves, then checks the content against the family's schema and rules. For anchored configs, it also checks against the parent record shown in **Config Context**: for example, a run's dates must fit inside its project's dates.

- **Passed:** *"…" (TOML) validated successfully. Ready to submit.*
- **Failed:** errors are listed under **Please fix the following errors:**. Fix them and validate again.

## Creating the records (Submit)

**Submit** works only when the badge is **Validated**. When it's disabled, hover over it to see why: *Validate first*, *Already submitted*, or *Insufficient permissions*. On success, PIPES reports how many records were created and takes you to them:

| Config creates | You land on |
|---|---|
| A new project | The project's **Overview** |
| Runs | The project's **Runs** list |
| Models | The project's **Models** list |
| Model runs, datasets | The parent model's page |
| Tasks | The project's **Tasks** list |

## Submitted (read only)

All fields and buttons are locked. A **Project** button at the top opens the project this config created. To change those records now, use their own **Actions** → **Edit…** / **Update…** pages, not the config.

If the project was later deleted, a yellow **Project deleted:** note explains what happened. The config can then be deleted.

## Right column

- **Collaborators:** the creator and each access group with access, with roles. **Admins** can click **Manage** to attach or detach a group.
- **Comments:** Contributors and above can post. Authors can edit their own comments, and Admins can delete comments. Select text in the editor to quote it in a comment.

## Actions menu

**Actions** → **Danger Zone** → **Delete Config** (Admin) deletes an unsubmitted config, or a submitted one whose project was deleted.

## Who can do what

| Action | Minimum role on this config |
|---|---|
| View | Viewer (everything is read only) |
| Save, Validate, Submit, comment | Contributor |
| Manage collaborators, delete | Admin |

**Learn more:** [Config Records](doc:config-records)

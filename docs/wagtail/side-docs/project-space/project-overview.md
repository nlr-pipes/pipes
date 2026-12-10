# SideDoc — Project Overview

- **Page type:** SideDoc
- **Title:** Project Overview
- **Slug:** `help-project-overview`
- **Attach to URL names:** `project_overview`

---

The **Overview** is the home page of a single project. The header shows the project name, an **Active/Inactive** badge, a **Public/Private** badge, and the project title.

## What's on the page

- **Description**, **Owner**, and **Schedule** (start and end dates)
- **Milestones**, **Assumptions**, **Requirements**, **Scenarios**, and **Sensitivities** from the project's metadata
- **Collaborators:** the creator and every access group with access to this project, with each person's role
- **Record Log:** who created and changed the project, and when

## Actions

| Action | Where | Minimum role |
|---|---|---|
| Edit the project's details | **Actions** → **Update Project** | Editor |
| Manage who has access | **Collaborators** → **Manage** | Admin |
| Delete the project | **Actions** → **Danger Zone** → **Delete Project** | Admin |

> [!DANGER]
> Deleting a project also permanently deletes **everything under it**: runs, models, model runs, datasets, and tasks. The confirmation dialog lists every record that will be removed. This cannot be undone.

## Getting around

The left sidebar links to this project's **Runs**, **Pipeline**, **Timeline**, **Teams**, **Models**, **Datasets**, **Tasks**, and its access settings.

**Learn more:** [Project Space Guide](doc:project-space)

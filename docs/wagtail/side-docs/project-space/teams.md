# SideDoc — Teams

- **Page type:** SideDoc
- **Title:** Teams
- **Slug:** `help-teams`
- **Attach to URL names:** `project_team_list`, `project_team_detail`, `project_team_create`

---

**Teams** record the people who build and run the project's models. A model can name its **affiliated team**.

> [!INFO]
> A team is descriptive project information. It does **not** control who can see or edit the project. Access is managed with **access groups** (see **Collaborators** on the project Overview).

## Team list

Shows each team's **Name**, **# Members**, **Description**, and **Affiliated Models**. Use **New Team** to add one (Editor role).

## Creating a team

Fill in the team details, including its members, then click **Create**. **Cancel** returns to the list.

## Team detail

Shows the **Members** table (name, email, organization) and the **Affiliated Models**.

| Action | Where | Minimum role |
|---|---|---|
| Edit the team | **Actions** → **Edit Team** | Editor |
| Delete the team | **Actions** → **Danger Zone** → **Delete Team** | Admin |

A team must have no members before it can be deleted. Use **Edit Team** to remove the member rows first.

When a team is deleted, its affiliated models keep the team's name but lose the link to the team record. Nothing else is deleted.

**Learn more:** [Project Space Guide](doc:project-space)

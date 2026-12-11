# SideDoc — Project Access

- **Page type:** SideDoc
- **Title:** Project Access
- **Slug:** `help-project-access`
- **Attach to URL names:** `project_access_group_list`, `project_access_role_list`

---

These two pages show who can reach this project. Both are read-only.

- **Access Groups** lists every group bound to the project and each member's **Role**.
- **Access Roles** lists every person with access, the **Access Group** that grants it (or **Direct** for the project's creator), and their **Role**.

## Roles

| Role | Can |
|---|---|
| **Viewer** | See the project and everything under it |
| **Contributor** | Also add records from config (models, model runs, datasets, tasks) |
| **Editor** | Also create runs and teams, edit records, and delete tasks |
| **Admin** | Also delete records and manage who has access |

## Changing access

An **Admin** manages access from the project **Overview** → **Collaborators** → **Manage**. There you can attach one of your groups or detach one. To add or remove *people*, open the group itself from **Settings** → **Access Groups**.

> [!TIP]
> A person's role comes from their membership in the group. The same group can be bound to several projects, and the member has the same role on each.

**Learn more:** [Giving a group access to something](doc:roles-and-access#giving-a-group-access-to-something)

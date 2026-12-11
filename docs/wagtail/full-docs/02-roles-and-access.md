# FullDoc — Roles, Access Groups & Invitations

- **Page type:** FullDoc
- **Title:** Roles, Access Groups & Invitations
- **Slug:** `roles-and-access`
- **Docs menu name:** Roles & Access

---

PIPES uses **role-based access control**. You never get access to a project or catalog directly. Instead, you are a member of an **access group**, and the group is attached to the things you need.

## Key ideas

- **Access group:** a named team of people, such as "ReEDS Team" or "Grid Catalog Curators".
- **Membership:** each member holds one **role** inside the group.
- **Binding:** attaching a group to a resource (a project, catalog, catalog group, config, or master). Every member then has their role on that resource.
- A group can be attached to many resources, and a member's role is the same on all of them.
- If you reach a resource through several groups, your **highest** role applies.
- The person who creates a project, catalog, config, or master automatically has **Admin** on it. This shows as **Direct** or **Creator**.

## Roles

| Role | Level | What it allows |
|---|---|---|
| **Viewer** | 1 | See the resource and everything under it. Read-only. |
| **Contributor** | 2 | Everything Viewer can, plus: save, validate, and submit configs; add records under existing ones (models, model runs, datasets, tasks); post comments. No deleting. |
| **Editor** | 3 | Everything Contributor can, plus: edit records, create project runs and teams, delete tasks, edit a catalog master and publish it to a catalog. |
| **Curator** | 4 | For catalogs: review, edit, and release catalog items, and approve them for public release. Curator is a **catalog** role. It adds nothing in Project Space beyond Editor. |
| **Admin** | 5 | Everything, plus: delete projects, runs, models, datasets, and configs; manage collaborators; manage catalogs; curate catalog items. |

> [!INFO]
> For catalogs, curation is limited to **Curator** and **Admin**. An **Editor** on a catalog cannot curate.

## Managing your groups

Go to **Settings** → **Access Groups** in either workspace's left sidebar.

### Create a group

1. Click **New Group**.
2. Enter a **Name** and **Description** and save. You become the group's **Admin**.

### Add people who already have an account

1. Open the group.
2. Under **Members**, use **Add Member**: enter the person's **exact email address**, choose a role, and click **Add**.
3. To change a role, use the dropdown in the member's row. To remove someone, use the remove button in their row.

### Invite people who don't have an account yet

1. Open the group.
2. Under **Invite Someone**, enter their **Email address**, and optionally their **First name**, **Last name**, and **Organization**. Choose a role and click **Invite**.
3. The invitation appears with status **Pending**. **Click Send.** Nothing is emailed until you do.
4. The status changes to **Sent**. The link is valid for 14 days. Use **Resend** for a fresh link, or **Revoke** to cancel.
5. When the person registers with that email, they join the group automatically, and the status becomes **Accepted**.

> [!WARNING]
> Forgetting to click **Send** is the most common reason someone "never got the invite." Check that the status reads **Sent**.

### Rules that protect your group

- Only a group's **Admins** can add or remove members, send invitations, or change roles.
- A group must always keep at least one Admin.
- A group that is still attached to resources can't be deleted. PIPES lists the resources, so you can detach the group from each one first.

## Giving a group access to something

Open the resource and find its **Collaborators** panel:

| Resource | Where |
|---|---|
| Project | Project **Overview** → **Collaborators** → **Manage** |
| Config | Config page → **Collaborators** → **Manage** |
| Catalog master | Master page → **Collaborators** |
| Catalog (whole catalog) | Catalog **Manage** page → **Catalog-level Collaborators** → **Manage** |
| One catalog section | Catalog **Manage** page → **Group-level Access** / **Ungrouped-level Access** → **Manage** |

You need **Admin** on the resource. From these panels you can attach one of your existing groups, or detach one. On catalogs you can also create a brand-new group in one step (**+ New Group**) and edit its members inline.

## Checking what you can access

**Settings** → **Access Roles** lists every project, or every catalog and catalog group, that you can reach. It shows the group that grants access and **My Role** for each.

Inside a project, the sidebar's **Access Groups** and **Access Roles** pages show everyone who has access to *that* project.

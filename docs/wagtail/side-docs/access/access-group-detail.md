# SideDoc — Access Group

- **Page type:** SideDoc
- **Title:** Access Group
- **Slug:** `help-access-group-detail`
- **Attach to URL names:** `access_group_detail`, `myproject_access_group_detail`, `mycatalog_access_group_detail`, `access_group_delete`, `myproject_access_group_delete`, `mycatalog_access_group_delete`
- **Reached from:** **Access Groups** → a group name
- **Note:** the group detail page currently replaces the help panel with an empty one, so only the delete page will show this SideDoc until that changes (see the README).

---

This page manages one group's members and invitations. Only the group's **Admins** can change anything. Other members see it read-only.

## Members

The table shows each member's **Email**, **Name**, **Organization**, **Role**, and **Since**.

- **Add Member:** enter the person's **exact email address** (they must already have a PIPES account), pick a role, and click **Add**. Superusers can also type to search for a user.
- **Change a role:** use the role dropdown in the member's row.
- **Remove:** use the remove button in the member's row.

> [!INFO]
> A group must always keep at least one **Admin**. PIPES blocks any removal or role change that would leave it without one.

## Invitations

Use this for people who don't have a PIPES account yet.

1. Under **Invite Someone**, enter the **Email address**, and optionally **First name**, **Last name**, and **Organization**. Pick a role and click **Invite**. You'll see *Invitation created for …*.
2. The invitation is now **Pending**. **Nothing has been emailed yet.**
3. Click **Send**. You'll see *Invitation sent to …*. The link is valid for **14 days**.
4. When they register with that email address, they join the group automatically.

| Status | Meaning | Actions |
|---|---|---|
| **Pending** | Created, not emailed | **Send**, edit, **Revoke** |
| **Sent** | Emailed; waiting for registration | **Resend** (new link), edit, **Revoke** |
| **Accepted** | They registered and joined | None |
| **Expired** | Not accepted within 14 days | **Resend** |
| **Revoked** | Cancelled | None |

If you see *Invitation created, but the email failed to send — try resending*, click **Resend**.

## Actions menu

- **Edit Group:** rename the group or change its description.
- **Danger Zone** → **Delete Group:** removes the group and all its memberships, after you confirm.

If the group is still attached to anything, PIPES shows **Cannot Delete "…"**: *This group is still bound to the following — remove these first:*. Each item is a link to the resource it's attached to. Detach the group from each one, then try again. **Back to Group** returns here.

**Learn more:** [Add people](doc:roles-and-access#add-people-who-already-have-an-account) and [invite people](doc:roles-and-access#invite-people-who-dont-have-an-account-yet)

# SideDoc — Updating a Record

- **Page type:** SideDoc
- **Title:** Updating a Record
- **Slug:** `help-updating-records`
- **Attach to URL names:** `project_update`, `project_run_update`, `project_model_update`, `project_model_run_update`, `project_dataset_update`, `project_task_update`, `project_team_update`
- **Reached from:** a record's **Actions** → **Update…** / **Edit…**, or **Edit** in the Pipeline panel

---

This page edits one project record. Every edit is reviewed before it's saved, so you can see what it affects. You need **Editor** or higher on the project.

## Step 1 — Edit

The heading reads **Update** *name*: *Edit the details, then review the changes before they are saved.*

- The form is built from the family's schema. Required fields are marked **\***, and some fields have help text.
- Repeating sections (for example milestones, members, or handoffs) have add and remove buttons for each row.
- **Stage** (not on teams or tasks): shows *Current stage:* **Planning**, **In Progress**, or **Complete**. Tick **Mark as Complete** when the work is finished. While a record is Complete, only a few fields can change and the rest are locked. To **reopen** it, clear the box and apply.

Click **Review changes**, or **Cancel** to leave without saving.

## Step 2 — Review

The heading reads **Review changes to** *name*: *Check what will change and what it affects, then apply.*

**Changes** lists each **Field** with its **From** and **To** values. A stage change is listed too, for example *Mark … as Complete?*

**Impacts** lists effects on related records (**Entity**, **Kind**, **Current value**, **Impact**, **Message**). The most serious appear first:

| Impact | Meaning | What you do |
|---|---|---|
| **info** | For your awareness | Nothing |
| **warning** | Allowed, but worth checking | Tick **I have reviewed these impacts** |
| **conflict** | Not allowed, for example a run's dates falling outside its project's | **Back to edit** and adjust |

*Nothing else is affected.* means there are no impacts.

Click **Apply**, then confirm in the **Apply changes** dialog, for example *Save 3 changed fields to …?* or *Mark … as Complete?* **Apply** stays disabled while there's a conflict, or until you tick the review box. **Back to edit** returns to the form with your edits kept.

## Messages you might see

- *These changes have conflicts and cannot be applied. Go back and adjust them.*
- *Tick "I have reviewed these impacts" to apply.*
- *The impacts changed since you reviewed them. Review them again.* (someone else changed a related record meanwhile)

## Tasks

A task's stage follows its **status**: **PENDING** = Planning, **RUNNING**/**FAILURE** = In Progress, **SUCCESS** = Complete. A task with status **SUCCESS** shows *This task is Complete (status SUCCESS). Its structural and key fields are locked; change the status first to edit them.*

> [!TIP]
> Records that are **In Progress** or **Complete** are protected more strictly than ones in **Planning**. For example, moving a model's dates away from its existing runs is flagged.

**Learn more:** [Updating a record](doc:project-space#updating-a-record)

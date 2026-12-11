# FullDoc — FAQ & Glossary

- **Page type:** FullDoc
- **Title:** FAQ & Glossary
- **Slug:** `faq-and-glossary`
- **Docs menu name:** FAQ & Glossary

---

## Frequently asked questions

### Access

**I logged in but don't see any projects or catalogs.**
New accounts have no access until someone adds you to an access group attached to a project or catalog. Ask the project or catalog Admin, and give them the email address you registered with. Also check the **family** selector at the top right, because projects are listed per family.

**I invited someone, but they never got the email.**
Open the group and look at the invitation's **Status**. If it says **Pending**, click **Send**: creating an invitation doesn't email it. If it says **Expired**, click **Resend**. Also ask them to check their spam or junk folder.

**Someone was invited but registered with a different email.**
Invitations match on email address. Add them as a member directly with **Add Member**, using the email they registered with.

**How do I find out what role I have?**
**Settings** → **Access Roles** lists everything you can access and your role on each. On a catalog item, the **Your access** card shows what you can do there.

**I'm an Admin on the catalog. Why can't my Editor teammate curate?**
Curation needs the **Curator** or **Admin** role. Give them **Curator** in a group attached to the catalog, or to the section they review.

### Configs and projects

**My config won't validate.**
Read the errors at the top of the config page. They name the field and the problem. Compare your file against the [Schema Reference](/docs/schemas/) pages, and check the **Format** dropdown matches your content (TOML, JSON, or YAML).

**Why is Submit greyed out?**
Submit is enabled only after a successful **Validate**. If you edit the config after validating it, validate it again.

**I submitted a config with a mistake. How do I fix it?**
Don't resubmit. Fix the record itself: use **Edit…** / **Update…** on its page in Project Space, or **Edit master version** in Catalog Space.

**Why can't I apply my update?**
The review found a **conflict**, for example dates that no longer fit inside a parent's schedule. Click **Back to edit**, adjust, and review again. **Warnings** only need you to tick **I have reviewed these impacts**.

**What does the stage badge mean?**
**Planning**: no work recorded yet. **In Progress**: work has started. **Complete**: someone marked it finished. See the [Project Space Guide](doc:project-space).

### Catalogs

**I submitted my model config. Why isn't it in the catalog?**
Submitting creates a **master** only. Open it and use **Actions** → **Publish to Catalog**, or ask the catalog Admin to add it.

**I edited my master. Why doesn't the catalog show my changes?**
Each catalog keeps its own reviewed copy. The catalog's Curators see a *"The master changed"* notice and decide when to **Pull in master** and re-curate.

**My item is "Version Curated." Why can't the public see it?**
Two more things are needed: a Curator must approve it for public release (**Approved Public**), and the catalog itself must be **Public**.

**Can the same model be public in one catalog and private in another?**
Yes. Status and public approval are separate for each catalog.

**What happens to my master if a catalog removes my item?**
Nothing. Removing an item from a catalog never touches the master.

**Can I delete my master?**
If no catalog holds a copy, **Delete master** removes it permanently. If any catalog holds a copy, it is **retired** instead: catalogs keep their copies, but the master can no longer be edited or pulled in.

## Glossary

| Term | Meaning |
|---|---|
| **Access group** | A named team of people. Each member holds a role in the group. |
| **Access role** | Viewer (1), Contributor (2), Editor (3), Curator (4), or Admin (5). |
| **Anchor** | The record a config is attached to. New records are created under it. |
| **Approved Public** | A flag on a curated catalog item. In a public catalog, it makes the item visible to anyone. |
| **Archived** | A catalog item hidden everywhere but kept intact; a catalog Admin can restore it. |
| **Binding** | Attaching an access group to a resource. |
| **Catalog** | A collection of models and datasets that is curated and shared. Private or Public. |
| **Catalog Group** | A section within a catalog, optionally with its own Curators. |
| **Catalog item** | One catalog's copy of a model or dataset, with its own status and approval. |
| **Config record** | A TOML, JSON, or YAML file describing records to create. Draft → Validated → Submitted. |
| **Curation** | A Curator's review of a catalog item before release. |
| **Curator** | A person with the Curator or Admin role on a catalog or section. |
| **Family** | A set of schemas, rules, and labels (for example *default* or *GSC*). |
| **Handoff** | Data passed from one model to another within a project run. |
| **Impact** | An effect of an update on related records: info, warning, or conflict. |
| **Master** | The owner's canonical record for a catalog model or dataset. |
| **Pending version** | A catalog item's version under review, not visible to viewers. |
| **Pre-approval** | An owner's agreement, made when publishing, that the record may go public if it's curated unchanged. |
| **Pull in** | Copying the current master into a catalog item for review. |
| **Stage** | Planning, In Progress, or Complete. Shown on project records. |
| **Version Curated** | A catalog item's reviewed version, released to logged-in catalog viewers. |

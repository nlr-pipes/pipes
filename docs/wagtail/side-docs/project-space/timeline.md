# SideDoc — Timeline

- **Page type:** SideDoc
- **Title:** Timeline
- **Slug:** `help-timeline`
- **Attach to URL names:** `entity_timeline`

---

The **Timeline** shows the project's schedule as a Gantt chart.

- Bars are color-coded by type: **Project**, **Project Run**, **Model**, and **Milestone**.
- Switch the scale with **Week**, **Month**, or **Year**.
- The **Schedule** table below the chart lists the same items with their **Start**, **End**, and **Description**.

## Nothing showing?

The timeline is built from scheduled start and end dates in the records' metadata. If you see *No schedule data available*, add `scheduled_start`/`scheduled_end` dates to the project, its runs, or its models. Use each record's **Update** page or a config file.

**Learn more:** [Project Space Guide](doc:project-space)

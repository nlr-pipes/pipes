Trigger/Change	Type	Current Status	Condition Checked	Impact Scope	System Action	User Options	Final Outcome
Extend Project End Date	Structural	Planning	New end date > old end date	Project Runs; Model Runs; Tasks	Generate impact list (info only)	Bulk extend downstream dates	Dates updated, no invalidation
Extend Project End Date	Structural	In Progress	New end date > old end date	Project Runs; Model Runs; Tasks	Generate impact list	Bulk extend or manual edit	Dates updated
Extend Project End Date	Structural	Complete	New end date > old end date	Project Runs; Model Runs; Tasks	Block change	Clone project with new end date	New project version created
Reduce Project Date Range	Structural	Planning	Downstream dates fall outside new bounds	All downstream entities	Generate Impact Plan + auto-adjust	Auto-adjust or cancel	Dates shifted + flagged for review
Reduce Project Date Range	Structural	In Progress	Any downstream entity started or completed	Project Runs; Model Runs	Generate Impact Plan (WARN)	Proceed with auto-adjust or fork	Adjusted or new Project created
Reduce Project Date Range	Structural	Complete	Any reduction attempt	Entire project graph	Block change	Clone project	New Project version created
Delay project start date	Structural	Planning	Downstream dates fall outside new bounds	All downstream entities	Generate Impact Plan + auto-adjust	Auto-adjust or cancel	Dates shifted + flagged for review
Delay project start date	Structural	In Progress	Work start date < new project start date	Project Runs; Model Runs	Block change	Cancel or clone project if work has begun	No change or new project version created
Delay project start date	Structural	Complete	Any change attempt	Entire project graph	Block change	Clone project	New Project version created
Add New Scenario	Structural	Planning	No completed Project Runs exist	Project Runs; Models	Add scenario to active Project Run	Edit existing run or clone	Scenario propagated
Add New Scenario	Structural	In Progress	Some Project Runs complete	Project Runs	Impact Plan (WARN)	Clone Project Run (default)	New Project Run created
Add New Scenario	Structural	Complete	Any add attempt	Entire project graph	Block direct add	Clone Project	New Project created
Rename Scenario	Structural	Any	Scenario referenced downstream	All scenario mappings	Auto-map rename	Confirm rename	All references updated with audit log
Remove Scenario	Structural	Planning	Scenario exists in active entities	Project Runs; Model Runs; Models	Impact Plan	Remove downstream or keep archived	Scenario removed or archived
Remove Scenario	Structural	In Progress	Scenario tied to in-progress or completed work	Project Runs; Model Runs; Models	Imact plan; archive scenario	review impact plan, confirm	Scenario inactive only
Remove Scenario	Structural	Complete	Scenario tied to in-progress or completed work	Project Runs; Model Runs; Models	Block change	Clone project	New project version created
Add User	Key non-structural	Any	None	Project	Direct update	None	User added
Remove User	Key non-structural	Planning	User tied to work	Tasks; Datasets; Runs	Remove	None	User removed
Remove user	Key non-structural	In progress/Complete	User tied to completed work	Tasks; Datasets; Runs	Soft remove (inactive)	None	User archived
Change name, title, description, assumtions (non-structural metadata)	Non-structural	Any	None	None	Provide review option	Update metadata	Metadata updated, no invalidation
Update requirements (applies to structural metadata)	Structural	Planning	No completed work exists	Project Runs; Models; Tasks	Generate impact plan (warn)	Auto adjust downstream	Requirements updated
Update requirements (applies to structural metadata)	Structural	In Progress	Any downstream entity started or completed	Project Runs; Models; Tasks	If downstream entity complete/in progress block change	Clone project	New project created with updated requirements
Update requirements (applies to structural metadata)	Structural	Complete	Requirement tied to completed work	Project Runs; Models; Tasks	Block change	Clone project with updated requirements, warn of downstream effects	Blocked or new project created
Edit milestones	Key non-structural	Planning	No work complete		Allow change	Update milestone, review other milestones	Update milestone
Edit milestones	Key non-structural	In Progress	Milestone dates have no passed		if milestone date has passed flag for review, if not allow change	Update milestone 	Update milestone
Edit milestones	Key non-structural	Complete	Check update, if metadata allow, if date do not allow		Block date change, allow metadata update	Review change or cancel	Allow or do not based on what is updated

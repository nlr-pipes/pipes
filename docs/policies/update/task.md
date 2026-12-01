Trigger/Change Type	Current Status	Condition Checked	Impact Scope	System Action	User Options	Final Outcome
Reassign Task	Planning/In Progress	None	Task	Allow update	Notify new assignee	Task reassigned
Reassign Task	Complete	None	Task	Block reassignment	Create new task (clone option)	New task created with new assignee
Add Task to Completed Run	Complete	None	Model Run	Impact Plan	Reopen run or clone run	Run reopened or new run
Request New QA After Complete	Complete	None	Model Run	Impact Plan	Reopen or fork run	Run reopened or cloned
Update non-structural metadata (name, description)	Any	None	None	Allow update	Review and make update	Updated metadata
Update subtasks (name, description)	Any	None	None	Allow update	Review and make update	Subtask updated
Update source code	Planning/In Progress			Allow change	Update source code metadata	Metadata updated
Update source code	Complete	Work has been completed		Archive task ?		Metadata updated in new version?

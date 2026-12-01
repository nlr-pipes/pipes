Trigger/Change Type	Current Status	Condition Checked	Impact Scope	System Action	User Options	Final Outcome
Add Sensitivity Case	Planning		Model Run	Create branched Model Run	None	New model run created
Add Sensitivity Case	In Progress		Model Run	Create branched Model Run	None	New model run created
Add Sensitivity Case	Complete		Model Run	Create branched Model Run	None	New model run created
Update dataset	Planning/In Progress	Dataset not yet registered	Dataset; Handoffs; Tasks	Impact Plan	Review impact plan, update downstream as needed	Reference updated
Update dataset	In Progress	Dataset registered	Dataset; Handoffs; Tasks	Impact Plan; Block or clone model run	Cancel or clone (and archive outdated version)	Update blocked or model run cloned with new dataset, archive old version
Update dataset	Complete	Block	Dataset; Handoffs; Tasks	Block	None	New dataset version created
Edit non-structural metadata (description, assumptions, notes)	Any	None	None	Allow edit	Review	Update metadata
Update version	In Progress	Work is in progress	Dataset; Handoffs; Tasks	Block update, clone model run	Clone model run with new version	Block or clone
Update version	Complete	Work has been completed	Dataset; Handoffs; Tasks	Block update, clone model run	Clone model run with new version	Block or clone
Update version	Planning	No work has been done	Dataset; Handoffs; Tasks	Allow change	Update version	Version updated
Update source code	Planning/In Progress			Allow change	Update source code metadata	Metadata updated
Update source code	Complete	Work has been completed		Archive model run ?		Metadata updated in new version?
Update config	Planning	No work has been done		Allow edit	Update model run	Metadata updated
Update config	In Progress	Work is in progress		Block update, clone model run	Clone model run with new version	Block or clone
Update config	Complete	Work has been completed		Block update, clone model run	Clone model run with new version	Block or clone


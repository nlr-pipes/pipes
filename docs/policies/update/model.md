Trigger/Change Type	Current Status	Condition Checked	Impact Scope	System Action	User Options	Final Outcome
Update Requirements	Planning	None	Model	Allow direct update	None	Requirements updated
Update Requirements	In Progress	Existing model runs exist	Model Runs; Datasets; Tasks	Impact Plan (invalidate runs)	Create new runs or update existing	Runs flagged invalid
Update Requirements	Complete	Any update attempt	Entire model graph	Block mutation	Fork model version	New model version created
Change Team Members	Planning	None	Tasks	Impact plan (info); flag team member updates needed in tasks	Update downstream team members if needed	Update
Change Team Members	In Progress/Complete	User tied to completed work	Tasks	Impact Plan (WARN) Soft remove user; flag team member updates needed in tasks	Review change and update downstream	User archived
Update name	Any	None	Model Runs; Datasets; Tasks	Impact plan (info)	Update name and extend update to downstream entities mapped to model	Update name
Update non-structural metadata (display_name, description, assumptions)	Any	None	None	Allow change	Review change and update	Update metadata
Update scenario mappings	Planning	No work complete	Datasets	Impact plan (info)	Impact plan (Info); flag downstream updates necessary	Update metadata
Update scenario mappings	In Progress	Work in progress	Datasets	Impact plan (WARN); if work completed tied to scenario create new version; if no work under scenario allow change	Review impact plan and update scenario mapping & downstream mappings; if blocked create new version	Updated or cloned
Update scenario mappings	Complete	Work complete	Datasets	Block change	Clone model	Change blocked or model cloned
Change end date	Planning	No work complete	Model Runs; Datasets; Tasks	Impact plan (info); flag date updates downstream	Review downstream date updates	Dates updated
Change end date	In Progress	Some work complete, end date > old end date	Model Runs; Datasets; Tasks	Impact plan (WARN); flag OPTIONAL date updates downstream	Review downstream date updates	Dates updated
Change end date	In Progress	Some work complete, end date < old end date	Model Runs; Datasets; Tasks	Impact plan (WARN); if downstream work complete clone	Review downstream date updates	Dates updated
Change end date	Complete	Work complete	Model Runs; Datasets; Tasks	Block change	Clone model	Canceled or cloned
Change start date	Planning	No work complete	Model Runs; Datasets; Tasks	Impact plan (info); flag date updates downstream	Review downstream date updates	Dates updated
Change start date	In Progress	Some work complete, start date < old start date	Model Runs; Datasets; Tasks	Impact plan (WARN); if downstream work complete clone	Review downstream date updates	Dates updated
Change start date	In Progress	Some work complete, start date > old start date	Model Runs; Datasets; Tasks	Impact plan (WARN); flag NECESSARY date updates downstream	Review downstream date updates	Dates updated
Change start date	Complete	Work complete	Model Runs; Datasets; Tasks	Block change	Clone model	Canceled or cloned

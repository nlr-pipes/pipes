Trigger/Change Type	Current Status	Condition Checked	Impact Scope	System Action	User Options	Final Outcome
Update Location Only	Any	Hash unchanged	Dataset	Allow metadata update	Optional notification to downstream users?	Location updated
Update Data	Any	Hash changed	Dataset and dependents	Create new dataset version	Auto-upgrade dependents?	Versioned dataset
Update Data	Any	Dependent model run started	Downstream	Block in-place replace	Create new version only	New version created
Update non-structural metadata (name, display name , description)	Any	Hash unchanged	None	Allow metadata update		Field updated
Update version	Any	Hash unchanged	Dataset and dependents	Create new dataset version	Auto-upgrade dependents or notify downstream users	New version created

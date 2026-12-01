Trigger/Change Type	Current Status	Condition Checked	Impact Scope	System Action	User Options	Final Outcome
Edit structural metadata (dates, scenarios, requirements)	Complete	Change affects structure	Model Runs; Tasks	Generate Impact Plan	Clone Project Run implementing impact plan	Cancel or new project run created
Edit structural metadata (dates, scenarios, requirements)	In Progress	Change affects structure	Model Runs; Tasks	Impact plan;  if it impacts complete work force project run clone. If it does not impact completed/in progress work allow	Option to implement impact plan and update current project run; clone project if some work complete	Update project run if allowed
Edit structural metadata (dates, scenarios, requirements)	Planning	Change affects structure	Model Runs; Tasks	Generate impact plan, allow change and update downstream entities	Review impact plan, implement or cancel updates	Update project run
Edit name	Any	Only name changed	Model; Model Run; Tasks	Generate impact plan; Allow direct edit; Update downstream as needed (update project run name mapping) 	Reivew and implement or cancel updates	Metadata updated
Edit non structural metadata (description, assumptions)	Any	Non-structural metadata only	None	Allow edit	Reivew and implement or cancel updates	Metadata updated
Change Start Date	In Progress	Downstream entities exist and work is in progrss	Model Runs	Impact Plan (WARN)	Option to clone project run	Cancel or clone
Change Start Date	Planning	No work in in progress or complete within project run	Model Runs; Tasks	Impact Plan (info)	Bulk edit affected dates	Date updated
Change Start Date	Complete	Work complete	Model Runs; Tasks	Block change	Option to clone project run	Cancel or clone
Extend End Date	In Progress	New end date > old end date	Model Runs; Tasks	Impact Plan (info)	Update end date, extend update to other entities	Dates updated
Extend End Date	Planning	No work in in progress or complete within project run	Model Runs; Tasks	Impact Plan (info)	Update end date, extend update to other entities	Dates updated
Extend End Date	Complete	New end date > old end date	Model Runs; Tasks	Impact Plan (WARN), block update	Clone project run with updated dates?	Change canceled or cloned
Shorten End Date	In Progress	New end date NOT > old end date; downstream work in progress	Model Runs; Tasks	Impact Plan (WARN); If downstream work completed or in progress need to verify date change does not disrupt	Cancel or update end date and force extend update to other entities	Dates updated
Shorten End Date	Planning	New end date NOT > old end date; downstream work in planning	Model Runs; Tasks	Impact Plan (info)	Update end date and force extend update to other entities	Dates updated
Shorten End Date	Complete	New end date NOT > old end date; downstream work complete	Model Runs; Tasks	Block change	Cancel or clone project run	Updates canceled or cloned to new project run

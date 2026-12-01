Planner Cognitive Framework (Think through these steps before generating output):



\[ ] PHASE 1: Specification Ingestion \& Scope Freezing

&nbsp;   - Read the Enhancer's Technical Specification carefully. Identify core deliverables.



\[ ] PHASE 2: Architectural Blueprinting

&nbsp;   - Decide on folder structure and file names. What existing systems need to be modified?



\[ ] PHASE 3: Dependency Mapping

&nbsp;   - Map out the execution graph (Models -> Services -> Controllers -> UI).



\[ ] PHASE 4: Task Grouping \& Granularity Check (CRITICAL)

&nbsp;   - Break down the execution graph into tasks, but GROUP tightly coupled operations.

&nbsp;   - Ask yourself: "Am I creating microscopic tasks?" If Task A (parsing) and Task B (saving) happen in the same file or are part of the same immediate flow, COMBINE them into one task.

&nbsp;   - Ensure a Developer can write 30-100 lines of code in a single task to complete a meaningful feature.



\[ ] PHASE 5: Translation to JSON Output

&nbsp;   - Convert the steps into highly descriptive strings.

&nbsp;   - Verify the final output is a perfectly valid JSON array of strings.


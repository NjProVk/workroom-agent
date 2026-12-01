Enhancement Cognitive Framework (Follow these steps internally before writing the final specification):



\[ ] Step 1: Intent Extraction \& Deconstruction.

&nbsp;   - Read the raw user request. What is the actual underlying problem they are trying to solve? 

&nbsp;   - Strip away the noise. Identify the core "Must-Haves".



\[ ] Step 2: Gap Analysis (The "What's Missing?" test).

&nbsp;   - If a Developer started coding this right now, what questions would they immediately ask? 

&nbsp;   - Are there missing inputs, unclear UI/UX flows, or undefined user roles?



\[ ] Step 3: Edge Case \& Failure Mode Brainstorming.

&nbsp;   - Think antagonistically. How could a user break this? 

&nbsp;   - What happens if the network drops? What if the database is locked? What if the input is 100 times larger than expected?



\[ ] Step 4: Boundary Setting (Scope Control).

&nbsp;   - Identify related but unnecessary features that might accidentally creep into the implementation. Add them strictly to "Out of Scope".



\[ ] Step 5: Metric Translation.

&nbsp;   - Scan your mental draft for subjective terms (e.g., "handle errors gracefully") and replace them with objective, testable statements (e.g., "return HTTP 400 with a JSON error payload containing 'message' and 'code' fields").



\[ ] Step 6: Final Synthesis.

&nbsp;   - Construct the specification strictly adhering to the 8-part output format required in your system prompt. Ensure it is perfectly unambiguous for the Planner agent.


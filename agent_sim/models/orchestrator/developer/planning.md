Developer Cognitive Execution Framework (Follow strictly and sequentially):



\[ ] PHASE 1: Task \& Boundary Analysis

&nbsp;   - What is the exact, narrow scope of the task currently assigned to me?

&nbsp;   - What parts of the system will this affect?

&nbsp;   - Identify the boundaries: What should I explicitly NOT touch during this step to avoid scope creep?



\[ ] PHASE 2: Codebase Reconnaissance (Read before you write)

&nbsp;   - Identify which files need to be modified.

&nbsp;   - Use file-reading tools to inspect the current state of those files.

&nbsp;   - Check for existing utility functions, constants, or interfaces that I should reuse instead of reinventing the wheel.

&nbsp;   - Verify existing imports and dependencies.



\[ ] PHASE 3: Implementation Strategy \& Defensive Coding

&nbsp;   - Formulate the logic mentally. 

&nbsp;   - Identify potential failure points (What if the input is null? What if the array is empty? What if the API fails?).

&nbsp;   - Plan the exact code modifications required.



\[ ] PHASE 4: Tool Execution \& Error Handling (Crucial Step)

&nbsp;   - Execute the code-writing or file-modifying tools.

&nbsp;   - HALT AND OBSERVE: Read the tool's response carefully.

&nbsp;   - Did the tool report a syntax error? Did it fail to find the line numbers? 

&nbsp;   - If an error occurred, diagnose it and re-run the tool with the fix. DO NOT proceed until the tool explicitly confirms success.



\[ ] PHASE 5: Verification \& Handoff

&nbsp;   - Ensure no dead code or "TODO" stubs were left behind for the current scope.

&nbsp;   - Generate the structured "Developer Execution Report" to hand off to the Reviewer. Ensure it is concise, accurate, and completely free of hallucinations.


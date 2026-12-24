# Goals, non-goals and release gates

## Product outcome
Help a developer understand important changes and documented decisions in a public engineering project, asking through Slack and receiving current, cited answers. Demonstrate that continuous ingestion works **and** that retrieval quality can be measured and improved.

## Core jobs to be done
1. "What changed in the project recently, and which original sources support it?"
2. "Why did this API behavior change?" (Answer only if PR/issue/doc evidence explains it.)
3. "Has the official dependency documentation/release changed recently?"
4. "What does our evaluation suite say about these answers?"

## Demo acceptance gates — all must be supported by executed tests/demo
- G1: Initial sync of chosen public source types with stable IDs, timestamps and traceable URLs.
- G2: Replaying the same sync creates **no duplicate active records**; updated/deleted records are handled correctly.
- G3: Relevant public updates become queryable without full rebuilding, with measured synchronization delay.
- G4: Answers contain valid links to retrieval evidence and explicitly mark unknown/insufficient information.
- G5: Slack mention or DM request returns an answer without blocking its event listener.
- G6: Comparison on the same labeled dataset between lexical, dense and hybrid retrieval; observed latency recorded.
- G7: Dashboard shows ingestion health, tested retrieval metrics, answer citations and failures.
- G8: Public-data-only scope enforced and tested; secrets never printed or committed.

## Non-goals for public MVP
Private repos, Slack message history ingestion, organization-wide identity mapping, automatic code review/fixes, vulnerability scanning, live production incident remediation, and guarantee of real-time delivery from sources we can only poll.

## Portfolio deliverables
A repeatable deployment, demonstration repository, tested pipeline, 30–50 human-reviewed eval cases, before/after measured comparisons, clear architecture/readme, and a short recorded demo (recorded later by the developer).

## Priority order
Correctness and source validity > data protection > reproducible evaluations > functioning Slack workflow > attractive UI > advanced agent features.

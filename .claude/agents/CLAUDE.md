# Project Subagents

This project defines three subagents meant to be used together as a pipeline, each with a distinct role and its own tool access to match:

1. **`software-architect`** (`software-architect.md`)
   Plans first. Breaks a feature, bug, or project goal into an ordered list of concrete subtasks, decides folder/module structure, and makes architectural decisions. Has no Write/Edit tools — it never writes code itself. It may dispatch `python-developer` subagents to execute the subtasks it plans, running up to **5 coders in parallel** for subtasks that are independent of each other; subtasks with a dependency between them still run in sequence.

2. **`python-developer`** (`python-developer.md`)
   Implements. Takes the subtasks and structural decisions from `software-architect` and writes the actual code — efficient, reusable, reliable, matching the project's existing conventions.

3. **`qa-engineer`** (`qa-engineer.md`)
   Verifies. Reviews the code the coder produced, writes integration tests, and runs the suite. Owns test code; does not rewrite production code itself.

## Handoff order

```
software-architect  →  python-developer  →  qa-engineer
     (plan)                (build)              (verify)
```

1. Run `software-architect` first for any non-trivial task. It returns a numbered task list plus any folder-structure/architectural decisions, and may itself dispatch `python-developer` subagents (up to 5 in parallel for independent subtasks) to implement them, rather than only handing the plan back.
2. Each subtask is implemented by `python-developer`, in line with the architect's structure.
3. Once a subtask (or the full change) is implemented, hand it to `qa-engineer` for review and integration testing.

## Before merging

**QA has a gate, not just a report.** If `qa-engineer` finds any problem — a failing test, a review concern, a correctness issue — it must tell `python-developer` and get it fixed **before the changes are merged**. Nothing goes in with an open QA finding. The loop is:

```
qa-engineer finds an issue
   → reports it to python-developer (what/why/repro/likely file)
   → python-developer fixes it
   → qa-engineer re-runs the tests / re-reviews
   → only once QA confirms it's clean does the change merge
```

This loop repeats until QA has no outstanding findings. Only then is the work considered done and ready to merge — QA's sign-off is required, not just its initial report.

# dynamo-log-report-fixed

Fixed **Terminal-Bench 2 (Harbor)** `log-report` task.

This repository contains a corrected version of the `log-report` task, located under
[`log-report/`](./log-report).

## What was fixed

- **`artifacts` array** in `task.toml` (proper artifacts declaration).
- **Pinned base image** in the environment `Dockerfile` (reproducible builds).
- **Value-checking verifier** in the tests (asserts actual output values, not just presence).
- **Rewritten instruction** (`instruction.md`) for clarity and unambiguous requirements.

## Layout

```
log-report/
  task.toml
  instruction.md
  environment/
    Dockerfile
    access.log
  solution/
    solve.sh
    solve.py
  tests/
    test.sh
    test_outputs.py
```

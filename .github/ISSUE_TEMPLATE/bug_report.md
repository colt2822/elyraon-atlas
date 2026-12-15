---
name: Bug report
about: Report a reproducible local or offline problem
title: "[bug] "
labels: bug
assignees: ""
---

## Summary

What failed, and what did you expect instead?

## Environment

- OS and version:
- Python version (`.venv/bin/python --version`):
- Node version (`node --version`), if relevant:
- Browser and version, if relevant:
- Commit or release archive SHA-256:
- GPU used: no / yes (describe). The default test suite must run without a GPU.

## Reproduction

Exact commands, starting from a clean checkout or extracted archive. State
whether the problem occurs offline:

```sh
# commands here
```

## Observed result

Paste the shortest relevant traceback or output. Do not paste tokens, API keys,
`.env` contents, personal databases, or other people's data.

## Expected result

## Checks already run

- [ ] Offline Python tests: `OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p "test_*.py" -v`
- [ ] Offline Node tests: `node --test tests/*.test.js`
- [ ] Release verification: `.venv/bin/python tools/release.py --verify <release-directory>`
- [ ] No secrets, local SQLite databases, caches, model checkpoints, or virtual environments were attached.

## Data and consent

If this involves a community test, report only anonymized aggregate counts. Do
not include names or contact details. Participation is voluntary, and the
five-minute lunar test requires consent before any result is recorded.

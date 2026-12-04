# Contributing / branching model

Doodlio uses a small GitHub-Flow variant so every change is reviewed and tested by CI before it reaches `main`.

| Branch | Purpose | Rules |
|---|---|---|
| `main` | Always releasable. Tagged releases (`v*`) build the Docker image (CD). | Only updated by PR from `develop` (or `hotfix/*`). CI must be green. |
| `develop` | Integration branch for finished features. | Only updated by PR from `feature/*`, `fix/*`, `docs/*`. CI must be green. |
| `feature/<topic>` | One feature, e.g. `feature/limb-classifier`. | Branch from `develop`, small commits, open a PR. |
| `fix/<topic>` | Bug fixes. | Same as feature. |
| `hotfix/<topic>` | Urgent fix to `main`. | PR to `main`, then merge back into `develop`. |

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org): `feat:`, `fix:`, `test:`, `docs:`, `ci:`, `chore:`.

## Before you open a PR

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest
```

The same commands run in `.github/workflows/ci.yml`. A PR cannot be merged while CI is red (enable branch protection on `main` and `develop` in *Settings → Branches*: require a PR, require the `CI` checks).

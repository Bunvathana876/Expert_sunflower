# Pre-push checklist

- Review `git status` and `git diff`; stage only intended files. Check for secrets and database artifacts.
- Run `git diff --check`.
- From `backend/`, run `ruff check .`, `mypy app ai`, and `pytest -q`.
- From `frontend/`, run `npm run lint`, `npm run typecheck`, `npm run test -- --run`, and `npm run build`.
- Validate Docker Compose configuration and builds when deployment files change.
- Push to a feature branch and inspect GitHub Actions before merging.

See the [README](../../README.md) for setup and [admin commands](../ai/AI_ADMIN_COMMANDS.md) for catalog management.

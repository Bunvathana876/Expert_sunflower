# Quick reference

See the [README](../../README.md) for environment setup and deployment details.

```sh
make up                   # build and start the local stack, including migrations
make logs                 # API and frontend logs
make migrate              # run migrations again when needed
make down                 # stop containers while preserving the database volume
```

Backend checks (from `backend/`): `ruff check .`, `mypy app ai`, `pytest -q`.

Frontend checks (from `frontend/`): `npm run lint`, `npm run typecheck`, `npm run test -- --run`, `npm run build`.

Diagnosis: `/checker` for symptom selection, `/result` for scored candidates and evidence, `/history` for saved sessions. Catalog image uploads remain available.

Admin commands: `list diseases`, `list symptoms`, `search <term>`, `help`; changes require confirmation. See [Admin commands](../ai/AI_ADMIN_COMMANDS.md).

# DEPLOYMENT

**Status: not deployed.** The app runs locally only. Nothing has been pushed to GitHub or any host.

## Local (verified)
`./run.sh` from the project folder; serves API and UI on http://127.0.0.1:8115. `./run.sh --check` verifies the environment and data without starting the server.

## Configuration
`.env` (optional, see `.env.example`): `PORT` (default 8115), `WITS_YEARS` (default `2014,2022`). No secrets.

## Container (written, untested)
A `Dockerfile` is included. It has never been built: there is no Docker on the build machine.

## If it were hosted
Not attempted, so these are considerations and not instructions that have been tried:
- It needs about 250 MB of memory and a persistent disk for `data/` (about 80 MB), which rules out purely static hosts.
- It has no authentication and binds to localhost. Put authentication in front of it and review the rate limit before exposing it.
- First start downloads 43 MB from DataverseNL; a host that blocks outbound requests would need the data baked in.

## CI
No CI is configured. The test command is `.venv/bin/python -m pytest -q -m "not network"`.

## Backup and recovery
Copy `data/app.db` with the server stopped to keep scenarios and settings. Everything else is rebuilt by `./run.sh`.

## Needs the owner's go-ahead
Pushing to GitHub, deploying anywhere, creating any account.

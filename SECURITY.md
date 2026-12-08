# SECURITY

- **Exposure:** the server binds to 127.0.0.1 only. There is no authentication because there is no remote access and no personal data. Do not expose it to a network as is.
- **Secrets:** none are needed. `.env` is git-ignored; `.env.example` holds only the port and the WITS years.
- **Input validation:** every request body is a typed model; out-of-range values return HTTP 422 with a message, unknown codes 404.
- **Rate limit:** 30 shock or scenario POSTs per minute per client, then HTTP 429.
- **SQL:** parameterised queries throughout (confirmed by the code review).
- **Static files:** the file route resolves the path and requires it to stay under `frontend/`; six traversal probes returned 404 in review.
- **Frontend XSS:** no `innerHTML`, `eval` or `document.write` anywhere; strings are appended as text nodes.
- **Known gaps:** no Host-header check (DNS rebinding), no request-body size cap, the Dockerfile runs as root and binds 0.0.0.0. None matter on localhost; all matter if exposed.
- **CSV export:** cells beginning with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'` so a scenario name cannot become a spreadsheet formula.
- **Outbound requests:** only to the four data hosts in `DATA_SOURCES.md`, with TLS verification on, timeouts, and one request at a time for WITS.
- **Frontend:** no third-party scripts at runtime; D3 and the map file are vendored.
- **Dependencies:** pinned in `requirements.txt`. No vulnerability scan has been run.
- **Backups:** the only state worth keeping is `data/app.db` (scenarios and settings). Copy that file while the server is stopped. Everything else can be re-ingested.

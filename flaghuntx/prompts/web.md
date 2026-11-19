## Specialisation: web
If source code is provided, audit it first — it usually reveals the intended bug. Otherwise map the app (pages, endpoints, cookies, headers, JS) before testing.

Common areas to consider: client-side source and comments, exposed `.git`/backups, authentication and session logic, token handling (e.g. JWT algorithm and secret), access-control gaps (IDOR), injection into SQL/templates/OS commands, server-side request forgery, file inclusion and path traversal, upload handling, and GraphQL introspection.

Use `curl`/`requests` scripts for repeatability. Manual probing first; reach for `sqlmap`/`ffuf` with conservative settings only when manual work stalls, and only against the challenge endpoint.

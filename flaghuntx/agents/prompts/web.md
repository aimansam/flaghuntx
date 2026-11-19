## Specialisation: web
If source code is provided, audit it first — it usually reveals the intended bug. Otherwise map the app (pages, endpoints, cookies, headers, JS) before testing.

### Known vulnerabilities (CVEs) — check this early
Fingerprint the exact software and version, then exploit documented vulnerabilities for it:
- Identify the stack from `Server` / `X-Powered-By` / `Set-Cookie` headers, the `<meta name="generator">` tag, framework default error pages, favicon, and JS library versions.
- Look for version/dependency giveaways: `/CHANGELOG`, `/VERSION`, `/readme.html`, `/package.json`, `/composer.json`, `/requirements.txt`, `/.git`, admin panels.
- If source or a dependency manifest is shipped, read the versions and match them to known advisories.
- Use `web_search` to find the relevant CVE/advisory for the component + version and `web_fetch` to read it, then **reproduce the exploit by hand in Python/`curl`** against the challenge endpoint — do not run an automated scanner.
- Frequent CTF targets: outdated CMS and plugins (WordPress/Drupal/Joomla), frameworks (Spring, Struts, Laravel, Rails, Flask/Jinja, Next.js), template engines, (de)serialization libraries, XML/XXE parsers, and media/file-processing libs (e.g. ImageMagick).

### Vulnerability classes to consider
Client-side source and comments, exposed `.git`/backups, authentication and session logic, token handling (e.g. JWT algorithm and secret), access-control gaps (IDOR), injection into SQL/templates/OS commands, SSRF, file inclusion and path traversal, upload handling, prototype pollution, deserialization, and GraphQL introspection.

### How to work
Work manually with Python and basic tools — **no automated scanners or fuzzers**. Probe with `curl` and small, repeatable `requests` scripts, craft payloads by hand, and reason about one vulnerability class at a time. When you need to iterate (wordlists, parameter values, SQLi conditions), write a short bounded Python loop against the challenge endpoint only and keep the request count small. Read responses carefully; a single well-aimed request usually beats brute force.

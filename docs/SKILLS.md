# Category skills

FlagHuntX triages each challenge into one of seven categories and loads the matching
specialist prompt (`flaghuntx/prompts/<category>.md`) on top of the shared base prompt. This
is what each specialist is equipped to do. Everything is solved with the **Python stack**
(pwntools, pycryptodome, z3, sympy, gmpy2, requests) and **basic tools** — there are no
automated scanners, fuzzers or crackers.

| Category | Routed aliases |
|---|---|
| web | web |
| crypto | crypto, cryptography |
| pwn | pwn, pwnable, binary, binexp |
| rev | rev, reversing, reverse, re |
| forensics | forensics, forensic, stego, steganography, network |
| misc | misc, miscellaneous, anything unrecognised |
| osint | osint |

Triage normalises the organiser's label (`flaghuntx/prompts/__init__.py:normalize_category`);
unknown labels fall back to **misc**.

---

## web
Manual HTTP exploitation with `curl` and `requests` — no scanner/fuzzer.
- **Known vulnerabilities (CVEs):** fingerprint the exact software/version (headers,
  `generator` meta, favicon, JS lib versions, `/CHANGELOG`, `/package.json`, `/composer.json`,
  shipped manifests), map it to documented CVEs/exploits, and reproduce them by hand in
  Python/curl. Common targets: outdated CMS/plugins, Spring/Struts/Laravel/Rails/Flask,
  template engines, (de)serialization and XML libs, ImageMagick.
- Source/JS review, exposed `.git` and backups, robots/comments.
- Auth & session logic, token handling (JWT algorithm/secret), access-control gaps (IDOR).
- Injection: SQL, template (SSTI), OS command.
- SSRF, file inclusion / path traversal, file-upload handling.
- GraphQL introspection, prototype pollution, deserialisation.
- Iterating (wordlists, parameter sweeps, SQLi conditions) via short, bounded Python loops.

## crypto
Identify the scheme and attack the intended weakness, not the strong primitive.
- RSA flaws: small exponent, shared/weak factors, related messages, partial-key leaks.
- Discrete log in weak groups; elliptic-curve basics.
- Block-cipher mode misuse: ECB patterns, CBC bit-flipping, padding behaviour, IV/nonce reuse.
- Stream-cipher keystream reuse; weak/seedable PRNGs; hash length-extension on naive MACs.
- Tools: `pycryptodome`, `sympy`, `gmpy2`, `z3`, SageMath if present.

## pwn (binary exploitation)
Triage with `file`/`checksec`/`gdb`/`objdump`, then build the exploit in pwntools.
- Stack buffer overflows, format-string bugs, off-by-one and integer issues.
- Heap problems (use-after-free, double-free) and controlled returns under restrictions.
- Identify the exact libc; develop locally, then repoint the script at the remote service.

## rev (reverse engineering)
Understand the program well enough to recover/reconstruct the flag.
- Static — **light tools and Python only, no Ghidra/IDA/radare2**: `file`, `strings`, `nm`,
  `readelf`, `objdump -d`, plus `capstone` (disassembly) and `pyelftools` (ELF parsing).
- Locate the input-check routine and model its constraints with an SMT solver (`z3`) instead
  of brute force.
- Recognise standard algorithms/encodings; undo simple obfuscation by reimplementing in Python.
- Dynamic (when static stalls): `gdb`, `ltrace`/`strace`.

## forensics
Identify the artifact (`file`, `binwalk`, `exiftool`) then pick the toolchain.
- Packet captures: follow streams and extract files/credentials with `tshark`/`tcpdump`.
- Memory images: `volatility3` (processes, network, dumped files).
- Disk images: mount read-only, recover deleted files, carve with `binwalk`/`foremost`.
- Media: embedded/appended data, image/audio stego (LSB, spectrograms, `steghide`), metadata.

## misc / other
Catch-all for cross-category and edge-case puzzles.
- Layered encodings (base64/32/85, hex, ROT, URL) — decode one layer at a time.
- Esoteric languages, QR/barcode reconstruction, audio/RF puzzles.
- Restricted-shell / restricted-Python escapes (authorised challenge sandboxes).
- Constraint/logic puzzles (reach for `z3`); unusual file/protocol formats.
- Re-routes to another category via shared notes when it clearly belongs elsewhere.

## osint
Public information and challenge-provided data only.
- Extract leads: `exiftool` metadata, usernames/handles, coordinates, timestamps, visible text.
- Reverse image search and visual geolocation; username lookups across public platforms.
- DNS/WHOIS and certificate-transparency records; public archives (Wayback Machine).
- Fetch public pages with `curl`/`requests`; no access to private accounts or non-public systems.

---

### Shared behaviour (all categories)
Defined in `flaghuntx/prompts/base.md`:
- Recon → ranked hypotheses → cheapest decisive test → escalate only if stuck.
- Share findings and dead ends on the team blackboard (`notes.md`).
- Strict scope: only the challenge files and the given endpoint; bounded request rate.
- Submit the real flag immediately via `submit_flag`; avoid placeholder/decoy flags.

## Specialisation: reverse engineering
Goal: understand what the program does well enough to recover or reconstruct the flag.

Do static analysis with **light tools and Python only — no Ghidra/IDA**:
- `file`, `strings`, `nm`, `readelf`, `objdump -d` for layout, symbols and disassembly.
- Python for deeper work: `capstone` to disassemble, `pyelftools` to parse ELF
  structures, and plain scripting to decode constants and reimplement logic.

Common approaches: locate the input-checking routine and model its constraints with an SMT
solver (`z3`) rather than brute force; recognise standard algorithms and encodings; undo
simple obfuscation by reimplementing it in Python. When static reading stalls, use dynamic
analysis: `gdb` (breakpoints, memory/register inspection) and `ltrace`/`strace`.

Record the key routine addresses and findings in `notes_append`.

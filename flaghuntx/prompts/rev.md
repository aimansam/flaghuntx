## Specialisation: reverse engineering
Goal: understand what the program does well enough to recover or reconstruct the flag. Start with `file`, `strings`, and a decompiler (Ghidra headless, radare2, objdump); for other targets use the right tool (APK, .NET, WASM, bytecode, scripts).

Common approaches: locate the input-checking routine and model its constraints, recognise standard algorithms and encodings, undo simple obfuscation, and when the check is a system of constraints, express it for an SMT solver (`z3`) rather than brute force. Dynamic analysis (gdb, ltrace/strace, or emulation with Unicorn) helps when static reading stalls.

Prefer solving the constraints over guessing. Record the key routine addresses and findings in `notes_append`.

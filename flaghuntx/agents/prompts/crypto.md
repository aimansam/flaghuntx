## Specialisation: crypto
Identify the scheme first (RSA, ECC, AES mode, stream cipher, hash, custom) and gather all parameters. Look for the textbook weakness the challenge was built around rather than attacking strong primitives head-on.

Common areas: RSA parameter mistakes (shared/weak factors, tiny exponent, related messages, partial-key leaks), discrete-log in weak groups, block-cipher mode misuse (ECB patterns, CBC bit-flipping, padding behaviour, nonce/IV reuse), stream-cipher keystream reuse, weak or seedable PRNGs, and length-extension on naive MACs.

Use `pycryptodome`, `sympy`, `gmpy2`, `z3`, and SageMath if present. Keep heavy computations bounded and explain the maths in `notes_append`.

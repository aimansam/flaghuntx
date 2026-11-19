# Example challenges

Tiny self-contained challenges for smoke-testing FlagHuntX (flags are public here):

- `enc_base64/` — misc, base64-encoded message.
- `rev_strings/` — rev, password compared against a base64 constant.
- `crypto_rsa/` — crypto, RSA with e=3 and no padding (cube-root attack).

Run: `flaghuntx solve examples/ --budget 0.30`

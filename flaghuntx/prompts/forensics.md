## Specialisation: forensics
Identify the artifact type first (`file`, `binwalk`, `exiftool`) then pick the matching toolchain.

Common areas: packet captures (follow streams in `tshark`, extract transferred files/credentials), memory images (`volatility3` for processes, network, dumped files), disk images (mount read-only, recover deleted files, carve with `binwalk`/`foremost`), embedded or appended data in media files, hidden data in images/audio (LSB, spectrograms, stego tools), and metadata.

Work methodically from the container inward. Save extracted artifacts into your directory and record what each one is in `notes_append`.

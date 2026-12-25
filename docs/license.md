# License

Amadeus-L is licensed under the [GNU Affero General Public License v3.0 (AGPL-3.0-or-later)](../LICENSE),
with a Section 7 linking exception for the Live2D Cubism SDK. See
[NOTICE](../NOTICE) for the full copyright statement, linking exception, and
preserved upstream MIT notice.

In short:

- You are free to use, modify, and redistribute the software under AGPL-3.0.
- If you distribute a modified version or run a modified version as a hosted
  network service, you must make the corresponding source code available under
  AGPL-3.0 and retain all copyright and license notices.
- Releases prior to the AGPL-3.0 switch remain available under the MIT License
  as originally published.

## Forks and Naming

The AGPL-3.0 license covers the source code, not the project identity. If you
publish a fork or redistribution:

- Keep the original copyright, license, and attribution notices intact.
- Use a distinct project name for your fork and builds. Do not represent
  unofficial builds, repositories, or community channels as official
  Amadeus-L releases.

## Third-Party Assets and Intellectual Property

Third-party components and assets — including the Live2D Cubism SDK,
character models, artwork, voice recordings, and model weights — are not
covered by the AGPL-3.0 license and remain subject to their respective
licenses and rights holders.

The character concept, visual likeness, and voice references for Amadeus /
Makise Kurisu are based on *Steins;Gate* (MAGES Inc. and respective rights
holders) and are provided strictly for personal, non-commercial use. Do not
sell or commercialize those character assets or voice materials without
permission from the rights holders.

## External Components and Credits

- **Amadeus-Project** ([reflectors02/Amadeus-Project](https://github.com/reflectors02/Amadeus-Project))
  — original upstream project (MIT License), including the touch reaction
  implementation and line set (`a438691`, `aa0f5ea`). Original MIT license
  preserved in [NOTICE](../NOTICE).
- **GPT-SoVITS** ([RVC-Boss/GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS),
  by lj1995 and contributors) — voice synthesis engine (MIT License). Cloned
  at install time and not part of this repository.
- **CharacterMemory** ([Francesco Caracciolo](https://github.com/FrancescoCaracciolo/CharacterMemory))
  — long-term memory engine (GPL-3.0-or-later). Vendored in
  `memory_sidecar/lib/` and run inside the sidecar process (`127.0.0.1:9870`).
  Compatible with AGPL-3.0 under Section 13 of both licenses. See
  `memory_sidecar/LICENSE-NOTE.md`.
- **Kurisu 08** ([Linaqruf](https://github.com/Linaqruf/kurisu-04) × Astra) —
  unofficial STEINS;GATE fan model (Classic, Open, Buttoned, and Holly in Merlot)
  in `frontend/public/live2d/Kurisu08/`. Free to
  use, edit and share with credit to @linaqruf_; it must not be sold, also not as
  part of a paid bundle. See `SHARING-08.md` and `README.md` in that folder.
- **Kurisu 04** ([Linaqruf](https://github.com/Linaqruf/kurisu-04) × Astra) —
  unofficial STEINS;GATE fan model in `frontend/public/live2d/Kurisu04/`. Free to
  use, edit and share with credit to @linaqruf_; it must not be sold, also not as
  part of a paid bundle. See `LICENSE.md` and `CHANGES.md` in that folder.
- **Live2D Cubism SDK** (`frontend/cubism/`) — proprietary runtime and
  framework by Live2D Inc. Governed by Live2D's own license agreements;
  combined with Amadeus-L under the Section 7 exception in [NOTICE](../NOTICE).
- **e2k** ([Patchethium/e2k](https://github.com/Patchethium/e2k)) — offline
  English-to-katakana model (Unlicense code; model trained on Wiktionary and
  JMdict/EDICT, CC-BY-SA). Installed from PyPI at install time.

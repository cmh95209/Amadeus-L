# Licensing note - memory sidecar

The long-term memory engine in this folder vendors the `character_memory`
library (charactermemory 0.1.2, upstream master commit 9581ad1) from
https://github.com/FrancescoCaracciolo/CharacterMemory . It is licensed
GPL-3.0-or-later (declared in the upstream pyproject.toml; the upstream
repo ships no separate LICENSE file).

Amadeus-L is licensed AGPL-3.0-or-later (compatible with GPL-3.0-or-later
under Section 13 of both licenses). The library still runs exclusively
inside the sidecar process (`memory_sidecar/venv`) over localhost HTTP
(`127.0.0.1:9870`) for runtime and dependency isolation.

When redistributing, keep this note and the upstream link available
(GPL-3.0 requires the license terms and source availability of the
covered code - the full vendored source is right here in lib/).

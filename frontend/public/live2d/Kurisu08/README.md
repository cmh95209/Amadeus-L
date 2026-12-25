# Kurisu 08 for Amadeus-L

Kurisu 08 by @linaqruf_ × Astra · STEINS;GATE fan model

The original [sharing terms](SHARING-08.md) accompany this integration. Keep this model and edits free, credit the creator, and describe changes when redistributing. The character belongs to its rights holders.

## Sources

- [Kurisu 08](https://github.com/Linaqruf/kurisu-04/tree/efe4c3f04ec8424cb78f9ea05224ee526a073366/docs/08) at efe4c3f04ec8424cb78f9ea05224ee526a073366. The demo supplies the three compiled rigs, their 4096 by 4096 textures, physics, eight new clips and four new faces.
- [Kurisu 08 · Holly in Merlot](https://github.com/Linaqruf/kurisu-04/tree/66b16289/docs/08) at 66b16289 ([kurisu-08-v1.1.0](https://github.com/Linaqruf/kurisu-04/releases/tag/kurisu-08-v1.1.0)). The demo supplies the compiled Holly rig (68 parameters including `ParamHollySwing`), its 4096 by 4096 coat/hat texture (paired with `Kurisu08-Buttoned.png` as sheet 0), and the 16th physics group for the hanging pom-pom.
- [Official optional 8K releases](https://github.com/Linaqruf/kurisu-04/releases/tag/kurisu-08-v1.0.0) and [Holly 8K release](https://github.com/Linaqruf/kurisu-04/releases/tag/kurisu-08-v1.1.0). Use only matching atlases. The 8k folder is optional and local (for Holly, place both `Kurisu08-Buttoned.png` and `Kurisu08-Holly.png` in `8k/`).
- The existing ../Kurisu04 folder supplies the shared 26 motion files and ten Amadeus expression presets. Keep it installed.

## Changes

The Amadeus integration unpacks the published demo data, renames its files and builds outfit-specific Cubism manifests and Holly's 16-group physics file. It applies Amadeus lighting, wrist and finger adjustments (normalized for Holly's taller 10350 px canvas), sleeve fitting and rear hair tucking at runtime. The coats keep their own art and rigging; their hands and sleeves draw cleanly in front of the coat fronts/skirt. Holly uses two clipping mask buffers (40 distinct masks) and includes a local pom-pom tap reaction. New expressions and motions respond to existing Amadeus cues. Second Take also plays by itself in long quiet stretches, with her mouth closed, and yields to speech. The rig and atlas contents are unchanged.

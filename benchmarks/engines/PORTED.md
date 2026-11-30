# Ported records

These records were made before the project moved to this repository. The commits, file digests and branches they name belong to the earlier repository, so they are not in this history and may differ from the files here. No measurement changed. A changed digest below means edits of these kinds only: the project's name, paths, ticket references, and one sentence that the edits had broken. The notes name `~/.local/opt/engines/MANIFEST.md`, a file on the recording machine that is not in this repository; `benchmarks/engines/linux-builds.md` lists the builds. "This branch" and "the runner branch" in the notes are branches of the earlier repository.

Limits of these records:

- `variants_probe_20261128_002851.manifest.json` and `variants_probe_20261128_002924.manifest.json`: the edit renamed one environment key inside the manifest. Each `run_id` is the digest of the original manifest, so it does not recompute from the file here. The records carry the same `run_id`.
- `compat_20261127_150931`, `compat_20261127_172455` and `compat_20261127_201411` record no commit, dirty flag, profile digest or binary digest.
- `results_20261125_224843` records no commit, dirty flag, configuration digest or binary digest.
- `ladder_strength_20261127_201535` has no manifest, so it cannot be resumed or summarised. It is kept as history. The table in `docs/engines.md` uses `ladder_strength_20261127_231952` only.
- The Fairy-Max licence cell in four compatibility summaries says "not stated at source". `docs/engines.md` gives the licence found later.
- The follow-up that `compat_20261127_172455.md` names is no longer in `docs/engines.md`.

| File | SHA-256 before | SHA-256 here |
| --- | --- | --- |
| `benchmarks/engines/results/.gitignore` | `318d9a16533732a69cda7bb7b174ee392fdd15be3d72a114cd8f2d51f3eab510` | the same |
| `benchmarks/engines/results/compat_20261127_150931.jsonl` | `d347ca80b03f0f45f7d627c1c1abca3511e35e9dea187e7da973c3936b8128b7` | the same |
| `benchmarks/engines/results/compat_20261127_150931.md` | `8d4d1e9125aee522bbe2216bae7cbfc3b3f291ad6e8535a63671e17e9d6b51bf` | `d5667ee50fcda416827f99952dc6e76f86a64515759aa75fc8fff57d595d2e0e` |
| `benchmarks/engines/results/compat_20261127_172455.jsonl` | `9880636ca57226c057289cc88ba489e965afd8a76bb8e478f0162454d9088a4e` | `2249488f5e714d9a6b5e81d67c84abf3b1095fa5e0469836b59ff3cd17c6919c` |
| `benchmarks/engines/results/compat_20261127_172455.md` | `35af0ad640abddd384dc6cfa6050f55ff14296ac0d114adcc4743319c1204889` | `09922583130fb1b69615a3a4f31965fc23506de98f405cffcf085675aacf850e` |
| `benchmarks/engines/results/compat_20261127_201411.jsonl` | `823a35f04a0bf43478be63397c4c78df8a0e9242e84e6d425150d68e22507832` | `90a414a7020c6c9830bfea86e5ce86438bb4aec73a449e75b3bbea6c86fee9bf` |
| `benchmarks/engines/results/compat_20261127_201411.md` | `3ec72d045adaab08629e916e49872b66606a6270c6fb01a90b168a07a2ef70a9` | `3496301af9e2a2d29ac6fe9241335f8ade8268df37f5f69743e763459f8c505d` |
| `benchmarks/engines/results/compat_20261127_202247.jsonl` | `0f864d021331ddbd539bbcf75cd78ecc3625d1810b8c4683bc07f73156a506ce` | `a52de82cd3e4b103ad245e897bd0a6662bd469c9f08e34a5c980289727656801` |
| `benchmarks/engines/results/compat_20261127_202247.md` | `533de23133544caa885f7436e3fc4e8b1776bf9845960600bf6577ab30ec7d8d` | `ef9e0c10a9289c3971071867b7864d30790e5c9c2b075cc3e8887415d43e0979` |
| `benchmarks/engines/results/compat_20261127_233522.jsonl` | `a0c8f7f6789f5c206d2c605d528bb27eeb9b5839875d901309973b47dfd0a164` | the same |
| `benchmarks/engines/results/compat_20261127_233522.md` | `130fd8f762ba778d67f647198a84d256a01c9d62782265d1da9f71f93efb5588` | `b3758774eb869d89b6f6f97ccea28572e7d24c68e6892b8e00a3455dd5d52ebf` |
| `benchmarks/engines/results/ladder_strength_20261127_201535.jsonl` | `132acab65bed596c5c8317e7a6e3f47e2bd8add2bb8a082b269f8d90437042f6` | the same |
| `benchmarks/engines/results/ladder_strength_20261127_201535.md` | `fe369372bc03923e1c203e240391bf16f71e90854dd71ba07e4183d8360cb19b` | the same |
| `benchmarks/engines/results/ladder_strength_20261127_231952.jsonl` | `1868d9fb95ffe3f845cbac67eb5f98a3c2817ad1d477b086084ac4fa71d51ba8` | the same |
| `benchmarks/engines/results/ladder_strength_20261127_231952.manifest.json` | `9ff22f499366f21dea170dba918cf0761181c3030a69208ab365970376c3ef19` | the same |
| `benchmarks/engines/results/ladder_strength_20261127_231952.md` | `2de0a397513a2e2d776e76ca66e974c97bf5b8c96f1aa1afcf5cce0d78f25291` | the same |
| `benchmarks/engines/results/results_20261125_224843.jsonl` | `986e4b494cb0a0d82b37fc84ed7ef6b436326c04d2b78b7be8dfeb970ba013e8` | the same |
| `benchmarks/engines/results/results_20261125_224843.md` | `042b1145d43521c30009fdc0c844c38a23b27b9a657bb2d0d0a883e67b070701` | the same |
| `benchmarks/engines/results/variants_probe_20261128_002851.jsonl` | `3bb397decc535b06a5e9cc86b273da25ea399e76e3e6d4769d75cceb36d9b8ca` | the same |
| `benchmarks/engines/results/variants_probe_20261128_002851.manifest.json` | `d78140f1de77a759d6a4d66256be7d29274e6fb99e3e3af280fab59b42df1d27` | `0b991100635302208c6af2b51a6fc65f1baaac7f5935ee6470b2ce1189fc2d08` |
| `benchmarks/engines/results/variants_probe_20261128_002851.md` | `698910d4291cab023cbc214f23961d9b508e369f68bd41a294423961bc00c0f6` | the same |
| `benchmarks/engines/results/variants_probe_20261128_002924.jsonl` | `bbf18c11eef6c39a9df25f7b60a5d2f26f1083d1685af0c7b7fc69c052689f76` | the same |
| `benchmarks/engines/results/variants_probe_20261128_002924.manifest.json` | `a0920c2e7b78cca210fa94846ab299b4849436077bac87d4c92019d6b222c36a` | `18fb81c194de35f481ebc9f94b2df669d6b7e3146f2545bd7e1a613d8c96e338` |
| `benchmarks/engines/results/variants_probe_20261128_002924.md` | `5194ae7bff0e49b25da30436e06c2db5d6a3392b60713126529e7c14cb828502` | the same |

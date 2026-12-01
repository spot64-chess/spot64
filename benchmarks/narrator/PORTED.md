# Ported records

These records were made before the project moved to this repository. The commits, file digests and branches they name belong to the earlier repository, so they are not in this history and may differ from the files here. No measurement changed. The table lists the record files; the two evaluation pages are not in it. A changed digest below means edits of these kinds only: the project's name, paths, ticket references, corrected references to the earlier repository, and these redactions of text that a model wrote, each replaced by "removed": in `runs_20261126_145813.jsonl` a username and a game number in chess.com links; in `runs_20261126_162415.jsonl` the name of a real player, a passage that names real players and a chess club, a puzzle passage with HTML tags, and a tournament link.

The positions in these records come from Lichess games (the January 2013 rated standard archive of the [Lichess open database](https://database.lichess.org/), CC0). Each `position_id` names its game. A model writes the `evidence_ref` of a claim, so some of them and some links are invented and name no source.

Eight runs files name a positions set with digest `a515d7fd...`, which is not in this repository. The replay skips seven of them and does not read the eighth, which is in `cpu/`. The summaries of the first-pipeline runs (`145813`, `162415`, `211804` and `cpu/`) cannot be rebuilt with `narrator_v1.toml` and the runner here: it stops with an `AttributeError`, because the grounding function takes other arguments now. With `narrator.toml` the first two and the `cpu/` summary differ from the stored ones.

| File | SHA-256 before | SHA-256 here |
| --- | --- | --- |
| `benchmarks/narrator/results/cpu/runs_20261126_170614.jsonl` | `518e2d75c9cdaa4a36378d79eea671124e44ad51635ce9e7b56a5f82a2ef7ea0` | `5f64f67a55c62c9733a759737aa39230d155c9ccb18096d34749549fe48324ea` |
| `benchmarks/narrator/results/cpu/summary_20261126_170614.json` | `9d8014d3aa6a90403a745e26091750d6934a44695074e000372bd18520094d9b` | `a64667e327973b57d42cd6646e6924f43dddd288dd8621352cea9e42119de9b3` |
| `benchmarks/narrator/results/cpu/summary_20261126_170614.md` | `32631a51bbeafee726b3325d2a00f3ac2bfc72318913402a3ed0dd2577788302` | `79e3dc9e9aaf1ed056a1390d5cee3918d05a1e1e9da21e93939f39f56e1d0b48` |
| `benchmarks/narrator/results/rescored_20261126_145813.json` | `5251ae56a788e74f396b1510b004e74d1ef06e2a908bc017fffbd312c0621623` | `6dfaa600d733f2c70ff2bb8eaa803a5e3a7f80fc73040eb3084dba430eb65bd3` |
| `benchmarks/narrator/results/rescored_20261126_145813.md` | `49da46100bdbfc53ef4bb78cefaea7c1a8e1bd5f910e659bb81c30f6540355b9` | `b4cc0f648b7913943261ec535fce6f9eee31910fd2fba47ed949de5822573e79` |
| `benchmarks/narrator/results/rescored_20261126_162415.json` | `537fbf7d0f3c28755d51b7ae922ca21e38b55df2ae11f2a7c5dd488009dcb664` | `17934545b2e3d15714cf1bfc3f18d0c853493e174f42d4855db85c9f7cac7bf0` |
| `benchmarks/narrator/results/rescored_20261126_162415.md` | `70fba596f0a30150e835388746584c481e15125b707b18d5f4372c433e356c8b` | `2bf38cac1131c31d39ed8d48350aec8a89db4e9827189f120fa375bde7635902` |
| `benchmarks/narrator/results/runs_20261126_145813.jsonl` | `8440c2dbe1d4735cf96934150c8ded06153cb1f5677e84909a7a30307752192e` | `c48146589e827054dfa47fb06a44f4405dd2c5c33e84ea73e49e3a4906bcee67` |
| `benchmarks/narrator/results/runs_20261126_162415.jsonl` | `f4477a0b9079ebeaa98565f51568778d087b413cba94501575c29d6c97d469fe` | `d06dc59a5721a4e7af04e7cd43892f2fb5201195701f6e0cdbb12bfccf41043e` |
| `benchmarks/narrator/results/runs_20261126_211804.jsonl` | `c1eea7b9ce47f7819b2ae11fa0ed3501d34e70814dfe6f3cabea02d8c3a1ac7b` | `0d9009fc62cfc10d0cd16f6393357bd32a7ab7e9ab4b58fa0c173108f076a561` |
| `benchmarks/narrator/results/runs_20261126_230005.jsonl` | `c5f967ab4f6ef07072a513fdb3e9517818c65c62ef716c536b3768c2943fc5ef` | `dcb5a8969ba1dd3e25d5829e83b55e4472532c78bffb410ad5e526be6e263d3e` |
| `benchmarks/narrator/results/runs_20261127_161413.jsonl` | `777259d0f3ca5a46bb4c0ba9dbb72c15e638039727add39f261bfc9fa4a6df8b` | `d3207cc51bae70c1c4d15312d758b214ef26318d782b8dd6cbac930bc5a50b2b` |
| `benchmarks/narrator/results/runs_20261127_171614.jsonl` | `bc317dc4b427b6638b28b1a037a80e71df8c27b904553810bb402b3b1cb9e1f2` | `c738b8bdd948874090d7e9a6010d30660e01a6893641feb1160597867b7e82a1` |
| `benchmarks/narrator/results/runs_20261127_181731.jsonl` | `15f8790464a90c0bbe4ed34a24a2753151adb49a52f422ad6d9dbc83441eea7f` | `507acba5d51ecaef9ecd118e9e0548308f1e614f7356b53a94353e8702b4173b` |
| `benchmarks/narrator/results/runs_20261127_213350.jsonl` | `5f9f83bfbec4375e218903779ce8f4281d05dd949b1eff18f9c49778c434ca2b` | `cd78cac300603f63e0d240868658088bfc1254b02f1e84cfbc0845b96c2e291b` |
| `benchmarks/narrator/results/runs_20261127_220133.jsonl` | `5a1235ab51f24a6aedd5038372d81a50391016d5e689dc5c158e24d631ad98d2` | `037d33f1faa0195a73b30f3db837d94531de055534878075a86cfd63dd68d46a` |
| `benchmarks/narrator/results/runs_20261127_221105.jsonl` | `2783d7e7494cfd1b0f2fab7b2136aa1c358a9c70caafbe6864ac623e1226fdda` | `2d45a05e8602c51036c5fa0f1d2362703c6278f1f85bf08d49215cee7d306a18` |
| `benchmarks/narrator/results/runs_20261127_222432.jsonl` | `0915f8c2281cc786ee2f0692a54da4e403937538754b97c26de2013313a5e57c` | `1ef98237dbdbd6da299762290cf70808ec2cc62ff6f5c6c661f5d0d061da3aad` |
| `benchmarks/narrator/results/runs_20261127_223247.jsonl` | `db16f833221c6f119ef8f3fb36a36a8c38c1d67d9d2d3c6ea8468272359e8627` | `d90e4a7d66a0637ebec43d1970dd2daac560eda5330d2e314e58e8b9b1b0a26f` |
| `benchmarks/narrator/results/summary_20261126_145813.json` | `4017ea75a3b119f53fd16454522b6862bc5895a5eb7b1eeece9097b2367cfd89` | `ef3d7f73ecab8844adcb9b26f9b02b8fa27e118de6a05f84991e9710178432ae` |
| `benchmarks/narrator/results/summary_20261126_145813.md` | `f890e39f0c7abca3c4aeb3bb6f804b7a0ded80c3a68e15b5f1af7e5b8ff10703` | `21ccddaac6ddc381a4afcb8d1e272da9f90ddbff27ce6faf8297f0f081d8c66f` |
| `benchmarks/narrator/results/summary_20261126_162415.json` | `31ee5d11596d5979905fc66a5f1120895afaf6e074c85a76cccae5e5088cd893` | `b22fc480e532d26951d2333002cf664a86f6928bbaab7d62355ac08f8ebc0a1d` |
| `benchmarks/narrator/results/summary_20261126_162415.md` | `83c2b5dbe859ea607b5b5d24e484c55990e62ff17fb7ab66b5986045c393932e` | `df24ea13d4f6132f1d5f6a821c7cba389f2a9d5bc93065479fa11a449c4f2c00` |
| `benchmarks/narrator/results/summary_20261126_211804.json` | `2e7e242f93ef49405e605cbaee8d081d1824ad158dffc0803d50feba6d59509c` | `fc1e133be4d7564e736036c80141f2419271c8a959cb0c8b15e97f9a02937578` |
| `benchmarks/narrator/results/summary_20261126_211804.md` | `8f5e52312e3625ac04c4e9ed8b2287e5b8952cc79cfe95150ead4ccf9642c61b` | `c4b1368c6d2d99114d4cb8da38c4ac0f6290d9c045fc5a49cafb00410dfabc0c` |
| `benchmarks/narrator/results/summary_20261126_230005.json` | `e9d51f5c339f9d6163f4a737a0b325e3a2645f38ee38be691e9003c5b886e0db` | `fa1cb1e255f8f86f67cbbebe38951d2ae8f33e0b6c9af18f4bc5f2f7ae589cb3` |
| `benchmarks/narrator/results/summary_20261126_230005.md` | `1e2637d956f6a6a5503b7ea43e5c15d5ad4eace5886732d675617388ec78381f` | `5827bd5d392aec23a6acaafe1ac2ee4ef9463f6d0cca11abf3b2c95990d1cf08` |
| `benchmarks/narrator/results/summary_20261127_161413.json` | `1c61903c5db4d04f7c944bd5a52a0e7fcf944cce2034007714f323917e1d4677` | `ac96c423d5e6b2d0459a9de9384ca997a9fd190d9f1f9ab70742da8957d4abd1` |
| `benchmarks/narrator/results/summary_20261127_161413.md` | `1211b3eaa502fbf8f2275aa850670b28ef4fe70d3b25c02de49804191d72ec48` | `4c5aa6e1aa6362fdf4bf53eb74b965323461b3e55068e2b271d167c14abf729a` |
| `benchmarks/narrator/results/summary_20261127_171614.json` | `13660b7d61f1d93b73c6e61df4aff400bac93519bf3af841db216cd53a137a77` | `eae4ddb580365945bcf996e5835dfc38c573ea290e5f7f7d87c89e21584dbbf4` |
| `benchmarks/narrator/results/summary_20261127_171614.md` | `0348be3077f749cf3123186cb429c83c19036c09a0eb571e493c6f8e6bf51631` | `a8245f7ba896614481c1a9539b0cf14a337d410413640431f0408a55907eb683` |
| `benchmarks/narrator/results/summary_20261127_181731.json` | `ed3e8d9e7bbb33f3194d2e8fc46dae83e98b9f5130681bf66e5617708ebb9d19` | `42576c418b42b9d71eb87d638c3d27a1ee3c450ece44e31fe8f10e0e7c1e1531` |
| `benchmarks/narrator/results/summary_20261127_181731.md` | `285a3b7cb3ebcedcfd86243da16dd7a77c045c688ffe540d4a353b469dfca2bd` | `566080bcdc5e0aa84776a70313238ee43e024fb20b099834c5b083d742d4436d` |
| `benchmarks/narrator/results/summary_20261127_213350.json` | `c4d1aa2fb0b01b38b3b4f8062ec6eb785e06713dd7181e353ce8195f30d18ad3` | `8383d5e16fe0b9cba8eaaf3582b5e9cdbe196df47a2172d97d10f17ae3950f79` |
| `benchmarks/narrator/results/summary_20261127_213350.md` | `e6ba7968ce15e9d7f20d18786681af1b35bd976decb148ccbbd22ae88a594124` | `e9be40396e9af9a485e4995798eaf2b6e57a6387fedb0d794ed96eda49c56473` |
| `benchmarks/narrator/results/summary_20261127_220133.json` | `364552f4ebb3864dad2405d30cc57612eb071e66a50b18ab0b238c1456652784` | `d7433acf7053a049cb84c7b880e601a370024bf8c9e5dc6b0684f4a93123e4d8` |
| `benchmarks/narrator/results/summary_20261127_220133.md` | `b5ab4cfe1e2022081933a06386d5378d84d7972415dbebbe56ceab1552bb70d8` | `7bdfe3088cf7eac7b97aceecb3cc464dc42802353886756486bc022e92af8c1b` |
| `benchmarks/narrator/results/summary_20261127_221105.json` | `95b2044b21e09a956b0c574b98a81594edc26bba3a0fa00985af29ed5d8abf62` | `fb19aabcaf932386bcc688f2f84ee86d724a47b5d5bc26ae0c3d31044c081b28` |
| `benchmarks/narrator/results/summary_20261127_221105.md` | `8ac590f968b44126abc2eadbfd57a8af1dd930c70c8acb0b16b4f87946c43b09` | `4ba88369321f499052030b03e99df0e391287842543d184f18622892478b0362` |
| `benchmarks/narrator/results/summary_20261127_222432.json` | `24010f4cb7fef72559b987447dc228b16780a87f0fab32f479c031dde7898f1e` | `0901f8144495981e2c1b7aaefb688c4bcc568bd4ac0ed9253aee7dde5cea763f` |
| `benchmarks/narrator/results/summary_20261127_222432.md` | `2ebed6dd433405cd6ac2954176dcd902067c93d7a18b751ed34d3320f6824d17` | `e046f75661313465ae8301cc1e91281f47c99d6f161206f89a809a0fb185119f` |
| `benchmarks/narrator/results/summary_20261127_223247.json` | `4fcb51dc55daf03ef2d8b5dc8d3ed750b56cf12dca65a4096193d10409938588` | `7d684d252fc2f7e097bb6f4b419e46bcc312ddcfe39d1a2ad718bab0ad9432cc` |
| `benchmarks/narrator/results/summary_20261127_223247.md` | `906049453302c2de98e8f1a146add7cf2bc12f82211a138fa74c4e24e5c025f3` | `3ca9ef8cf86a01aaec67eee6b2c3be172082773145e2eb6bb6fe0bfae305fc7a` |
| `benchmarks/narrator/voice/results/README.md` | `1d34595488e7a000cf7789808536842fd732f194f5659bbf99c9ea7c4e6f8829` | `b54ca74aa684e00451af60bd400e27782f4dadf9906696534c2464c510b89af9` |
| `benchmarks/narrator/voice/results/run1/run1.jsonl` | `854b42bbe670a992d7c929fc2730e2fec14bc6e8612b4b0dc461b33c3b68fa43` | the same |
| `benchmarks/narrator/voice/results/run10/blind10-items.json` | `9c3bd32527fbfbd25c309b5a91b5ac244d61cb52d4076f2a532a99d4b2fe1a5b` | the same |
| `benchmarks/narrator/voice/results/run10/blind10-judgements.json` | `2a18e93a8253fbb4cdae107f985452f6ccd36ea0d2e8779d91379a84de396acf` | the same |
| `benchmarks/narrator/voice/results/run10/blind10-key.json` | `3d1bd95e4f2e0cd6750a4b02ff7d42537e4a9cc63b198b90021ecd26cff15d0f` | the same |
| `benchmarks/narrator/voice/results/run10/judge-brief-blind10.md` | `e42094ddeff319beabfbb2c12f2ac480d3d02622933090868b50e446098cda5c` | the same |
| `benchmarks/narrator/voice/results/run10/run10-gemma.jsonl` | `56b74aa7df29d84cdd0dfb2097c8f32155300f455149f6aa71aa144feb0b5c2b` | `bbd689fbd04b1b5afbdea382bd681dadb7fe57020f7abd2c5940194dbaaabe8e` |
| `benchmarks/narrator/voice/results/run2-3-blind/blind-items.json` | `cfbf360d144c93ba7076f2bb6f0f07fbc8294b50f478b02daebcfa77f43b8a47` | the same |
| `benchmarks/narrator/voice/results/run2-3-blind/blind-judgements.json` | `f5a627a133ef0e35d9237423f5dd1b2545dbe2e464660ef222fc4400d930475b` | the same |
| `benchmarks/narrator/voice/results/run2-3-blind/blind-key.json` | `a87157ac0a6ec4dfce4e25d98757d2fbd30f7a024b69819992dea50d84e06141` | the same |
| `benchmarks/narrator/voice/results/run2-3-blind/judge-brief-blind.md` | `66e5044c3e8bb5c455eed522a4474dbaa8cb948515c852bc250b252cb261ae82` | the same |
| `benchmarks/narrator/voice/results/run2/run2-board.jsonl` | `909cf208858bc5a2f9a3ff45b2abe69bf4e0fef68860f103e78d4b5ed176809f` | the same |
| `benchmarks/narrator/voice/results/run3/run3-roles.jsonl` | `db2fbf15e35e4bbcefd0032e7bdde89db3a4f64278cfd789c5ef3c573c0c1731` | the same |
| `benchmarks/narrator/voice/results/run4/blind4-items.json` | `aee1dd27dc23a2f928cc85d5507e6850de1e27ce267650fc54c0b0c835922a60` | the same |
| `benchmarks/narrator/voice/results/run4/blind4-judgements.json` | `f89c0b69a959eda6210369b161c7b61a6cecc53d93679e46ceff8b8e1948a2fe` | the same |
| `benchmarks/narrator/voice/results/run4/blind4-key.json` | `6b56c0600c7b55bcbf85f3efcd6bf2318dcabf38641fc6bd517f86922460bff3` | the same |
| `benchmarks/narrator/voice/results/run4/judge-brief-blind4.md` | `8c597219d568fb842a0f374470ce4308c8ac6e9169e9417a7da2628fe2c0ac7d` | the same |
| `benchmarks/narrator/voice/results/run4/run4.jsonl` | `469c74552a357bbbf60c75a923b2809c2589dc6bd7e1df0379a5fe4d7a9fe0bf` | the same |
| `benchmarks/narrator/voice/results/run5/blind5-items.json` | `e7aea87140dcda5edcd84af92b69782d960ae57e49546cf93399db6cf4f059ed` | the same |
| `benchmarks/narrator/voice/results/run5/blind5-judgements.json` | `ca6fa73ac6dfa22a85b175ed0fcbeece288194c05a69ae643579e54846f5ba02` | the same |
| `benchmarks/narrator/voice/results/run5/blind5-key.json` | `11f341bd07df6cee12258637824fd27792f47a82b9b986a55a3ab10fbe1f0995` | the same |
| `benchmarks/narrator/voice/results/run5/blind5b-items.json` | `12ff47e1332b616f2a34e7e2ae5714f042a1e359ed89b3daa6fe46b18993abe5` | the same |
| `benchmarks/narrator/voice/results/run5/blind5b-judgements.json` | `c1bd5245a26ba06290fe7c201d7a8a4561776638526136397e99bfac5f88f3d3` | the same |
| `benchmarks/narrator/voice/results/run5/blind5b-key.json` | `62ea1660b9f557d2a6307c40b2d1f89b67e1ddee7b98555ad69aac59ab771468` | the same |
| `benchmarks/narrator/voice/results/run5/judge-brief-blind5.md` | `18e5b4792ed0f584c46c818f45a59751ae338fb157a4695441652886617a6dc0` | the same |
| `benchmarks/narrator/voice/results/run5/judge-brief-blind5b.md` | `57e309f6dbd8cf61f010e4dd70ed22946e592c8e30af2736a89cb3e06b0cdd23` | the same |
| `benchmarks/narrator/voice/results/run5/run5-12b.jsonl` | `8ed67d690885a46549e86f6ff98f09f34ffa5212460d69580e31f17c3bc1b448` | the same |
| `benchmarks/narrator/voice/results/run5/run5.jsonl` | `c00fe3192558fcd81508abecbe8a0e263dd7b63d1153c49877da585d2d3b8588` | the same |
| `benchmarks/narrator/voice/results/run6/blind6-items.json` | `28e03d6a150027a063a48e39232aed4bb2cb16b2bc018974a4f14121bae2ed0f` | the same |
| `benchmarks/narrator/voice/results/run6/blind6-judgements.json` | `122fad829c1242690d6ae6c390bfa49da0c9d78efc6dde9f111a6ac4a91365ad` | the same |
| `benchmarks/narrator/voice/results/run6/blind6-key.json` | `1ab7fba1c781aab7e244af3f9f39fc983d0f3c5adf67a3ea6758a0e4fff1a3bf` | the same |
| `benchmarks/narrator/voice/results/run6/judge-brief-blind6.md` | `9f80d2bad56ef000f200c616a5e6bb2fc307b9ee3327be4f035da3b9140d8675` | the same |
| `benchmarks/narrator/voice/results/run6/run6.jsonl` | `ef281290bb088ec94f246405c7e4048aff9835b8c09ec49c090d3dea040c54ef` | the same |
| `benchmarks/narrator/voice/results/run7/blind7-items.json` | `0413f7b64afbef8c0b580a8c9b34a582267cb7e852420a9c19bbc4c77a027832` | the same |
| `benchmarks/narrator/voice/results/run7/blind7-judgements.json` | `e8f861c5ba3aa2042dd98f14656d334b7f4fec96323d670e189914952333cfa8` | the same |
| `benchmarks/narrator/voice/results/run7/blind7-key.json` | `77f5bbbe9e7866673ca34b11b18c6831a5f8e0b031efdec37f91ad023c298a25` | the same |
| `benchmarks/narrator/voice/results/run7/judge-brief-blind7.md` | `d92dd2eb2545004fae6578c968988cb1dd67d678046ab5f29c303d52d1f77b44` | the same |
| `benchmarks/narrator/voice/results/run7/run7-tal.jsonl` | `be4c1141cd179cb26886552635934050c43831c707b44f63fbd3f143f8d20b6a` | the same |
| `benchmarks/narrator/voice/results/run8-models/blindm-key.json` | `ab1da9f67382ab95f80216d8b1d1f17fa453439f9395a92dac95390c14dabee2` | the same |
| `benchmarks/narrator/voice/results/run8-models/blindm0-items.json` | `e1183a05ab06f708100e872ed855cf440e93d8a2d14a861a5bcd38aee0ab8158` | the same |
| `benchmarks/narrator/voice/results/run8-models/blindm0-judgements.json` | `1e258f27a467b4c6708010979fc8bd51f922a0cb0f9c8594fc7892d4227019cf` | the same |
| `benchmarks/narrator/voice/results/run8-models/blindm1-items.json` | `850440572cdb8d0acf7db66f18afa1cbf89b50602eb62fe9fe988e1a0365fff7` | the same |
| `benchmarks/narrator/voice/results/run8-models/blindm1-judgements.json` | `45ca0a9c489652162e7a32479e89384056c5f6b07c5d45996aed556f1f26e3a6` | the same |
| `benchmarks/narrator/voice/results/run8-models/judge-brief-blindm0.md` | `70eb83a3efb68af62e2a781b61ca5b5ce8ae479f1358dafdf4616985def43d86` | the same |
| `benchmarks/narrator/voice/results/run8-models/judge-brief-blindm1.md` | `744c71ce498b98e9534f14d7463cd89bd8608c3149b0a8cc23fe444abb6a647d` | the same |
| `benchmarks/narrator/voice/results/run8-models/models-vram.txt` | `9a56160def662aac81a495bd26fb535a336140ae4dd53cea2bd8db81299efe3c` | `0d27e9a37cd3ee077569ecf4a13d246dd8c82762a5ba9fd9d5ccaae393831c92` |
| `benchmarks/narrator/voice/results/run8-models/run8-caissa-m1-8b.jsonl` | `bbf9f94ae353552d135d985332e394eeaabf809f1238f7deb578c934c2fff97e` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-gemma3-1b.jsonl` | `b7cfb0c69c0d7798d4099e3dd10e82dbe49bc8500de340dae3e6f2ca0bf958e1` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-gemma3-270m.jsonl` | `0a8d55093bb055fd1bea791e459b430a0126c8c6f1c95bf6f4e646bf604dd29e` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-gemma4-e4b-q4ks.jsonl` | `b2b1f6e2b9cdfe57fef180050991330b10e85ff9f25bd600098c21ab6fc6fd1b` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-llama3.2-1b.jsonl` | `59acad1d7237895d135f2c9e6d122f77fff70aa30a504ac155df089766e43672` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-praxis-2b.jsonl` | `e17304f62b8b23a9541a5e34bf89b31e64998c38d3890f0fcaf5dd8974666860` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-praxis-4b.jsonl` | `6aa5fa909acb9e90b57e6fb24342c13057bc76e1e87bb0f47b5864e6e94f4c4e` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-qwen3-1.7b.jsonl` | `58c05557e671b63358589ce0f9445a8f434a6b57ef55af296e6bfd23b7bb81c8` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-qwen3.5-2b.jsonl` | `a61a8e1c45f45f28821a750e9905c4bda75e0d53cb2eaad9f56d84fb751dab88` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-qwen3.5-4b.jsonl` | `32d6b46773ae55d4a7532ddddc66401df7a4103ba7ad3c81074b5c920eebe9f4` | the same |
| `benchmarks/narrator/voice/results/run8-models/run8-second-2b.jsonl` | `90f79e26405ae357ebee8d6d3ff32c0493827de5fe1b437cb000bbaed38718c1` | the same |
| `benchmarks/narrator/voice/results/run8/blind8-items.json` | `d68f59219459e253c13eaed839cc5b7730984afe1831b63a6dc9ad51a991f913` | the same |
| `benchmarks/narrator/voice/results/run8/blind8-judgements.json` | `8a16c4d9f9b5a5ed3b4a8c386206e60700f8dcdd9a993b1f589a11e4e89b7311` | the same |
| `benchmarks/narrator/voice/results/run8/blind8-key.json` | `51e17033210b54c859eda896fc3abd7567870919ab57cca12285bfebe811065f` | the same |
| `benchmarks/narrator/voice/results/run8/judge-brief-blind8.md` | `ca16617e6ed15d6a526c6ee5da2caace7bd3c0a8c5b92272d7046780af06b240` | the same |
| `benchmarks/narrator/voice/results/run8/run8-tal.jsonl` | `5f926a5f159ab6020fcb3ac05ef0a966cb2c2b8ff8a9fe49b4ae100e3135be9e` | the same |
| `benchmarks/narrator/voice/results/run9/blind9-items.json` | `6841d9a58bad7038d7e42232aed7beaf4a374de9db930370548c9a4c90881af1` | the same |
| `benchmarks/narrator/voice/results/run9/blind9-judgements.json` | `1f09f461f6e1069dece4feadca884eb6d2465b6aa0cd50ac468e052c4045af8e` | the same |
| `benchmarks/narrator/voice/results/run9/blind9-key.json` | `c80076cd31954e321cc9b001feeabf39f2d596b42c015036bcffbe82ffc12df0` | the same |
| `benchmarks/narrator/voice/results/run9/judge-brief-blind9.md` | `e3152cab63882aefa9b42071919cdc67a3d447e16d9a7e14dfe407fcb1d0e8de` | the same |
| `benchmarks/narrator/voice/results/run9/run9-A-gemma.jsonl` | `4b9de58542d387370b4d2c585a00a6e94ca81222cf2cdd299af4924d988c4771` | `c4f8c0ade24b7c623e9a6867783f0e4543c328774d3221417aa095567c200316` |
| `benchmarks/narrator/voice/results/run9/run9-B-gemma-own.jsonl` | `447d94d83755c2f537eee9422a37e642a591e0f610078664ac56a8b662d8056c` | `6600c3944084cc261e36fd3a92b6f398f6f389e7b89409369505ae5bc1e1fe72` |
| `benchmarks/narrator/voice/results/run9/run9-C-praxis-t0.jsonl` | `ff438ba89b99bd285e6c31e23ee6b50d35057bea7c0faa6fe8241023c298bc4a` | `090fc948a16f31e31a5ff5b755a0fd2e228eca18a7a188056b74bf8008b7d107` |
| `benchmarks/narrator/voice/results/run9/run9-D-praxis-t1.jsonl` | `a1ff55ba31cbec52b3948dabe2ca87c8287194395c3c37005f6c637936df9a53` | `ca8ce9c747283e64111844c63ed8b64c7b96adc36a404f7bc46b5eff1cb4f262` |
| `benchmarks/narrator/voice/results/run9/run9-E-praxis-t1-own.jsonl` | `4f534605775a50f579b8be53ec049c86884681b5d06930d1284c7780e6601cfa` | `886f61f0bf64daff78b28c3e7182e61849e71aec67f3eb046628be672b317cbc` |
| `benchmarks/narrator/voice/results/vlm/P1-greedy-knight.svg` | `fab0132ce3b9d9abce82089399fbbfcd7ddc981ef9e1d90fa33a45aae015577d` | the same |
| `benchmarks/narrator/voice/results/vlm/P2-boxed-king.svg` | `f7e10dba68e21c834638accb1473cefa5a7d9cc46c35a9e2dae1772ca320262a` | the same |
| `benchmarks/narrator/voice/results/vlm/P3-back-rank.svg` | `fcbc167481d328b37b23339d046cc59e1909dd23088ccc2cc1bb61a574370023` | the same |
| `benchmarks/narrator/voice/results/vlm/P4-fork.svg` | `9c55d1ca4296ed2563213a4725eefc483bb7322964e178a61663632e8728bbca` | the same |
| `benchmarks/narrator/voice/results/vlm/P5-shut-bishop.svg` | `84854e466ded688e5fbfa62cfe806a923338ff4256349dfbdf4f56ccb7846b38` | the same |

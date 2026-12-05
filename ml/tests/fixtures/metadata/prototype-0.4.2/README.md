# Historical metadata snapshot

Both JSON files are byte-for-byte copies from commit `9e417f24f54a02b3748b7ef82e838dc922a8fecb`. The source paths are `content/question_bank.json` and `web/src/setup/question-plans.json`.

| Metadata | Version | Semantic SHA-256 |
|---|---|---|
| Bank | `prototype-0.4.2` | `187acfb44350d83c6223682233595328f54fb23d8cec9bdcf579db3fb22d114f` |
| Plans | `prototype-0.4.2` | `6e890e4c819349b299118362b2ad3a97e8f259233cc38c5279e03a4bab0b4e69` |

The snapshot supports the seed-42 M3 regression and cross-version isolation tests. The historical training test recreates the original metadata layout under pytest's temporary directory so its `current` provenance matches the historical baseline. Runtime metadata discovery uses the repository's active bank and plans.

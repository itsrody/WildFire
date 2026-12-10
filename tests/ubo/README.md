# uBlock Origin verification harness (planned)

This directory is reserved for real uBO-core verification.

Planned components:
- `vendor/uBlock/` pinned submodule (exact uBO commit/tag)
- `parse_check.mjs` - loads a filter list with uBO's parser/SNFE and reports accepted/rejected counts
- `diff_check.mjs` - A/B differential decisions over a request corpus (original combined lists vs Wildfire output)
- `corpus/requests.jsonl` - versioned request cases for regression testing

Gate policy:
- parse/load must succeed
- no increase in bad filters vs baseline
- network decision diff must be zero on the corpus

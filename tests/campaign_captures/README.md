# Campaign captures

Put 540×960 campaign screenshots in this folder. Run the benchmark from the repository root:

```bash
rtk bun run bench:campaign-scan
```

The script reads every image in this folder and prints the detected stage, deployed count, recognition path, missing families, and elapsed time. Pass `--compare` to also measure the slower full catalog scan. Pass `--runs 3` to measure repeated scans and cache reuse.

Add a screenshot to `cases.json` when you know its correct stage, count, and missing Tatari families. The campaign capture test and benchmark check those expectations. Unlabeled screenshots are still benchmarked, but cannot establish whether a Tatari was missed.

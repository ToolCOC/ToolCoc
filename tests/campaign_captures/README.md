# Campaign captures

Put campaign screenshots in this folder. The benchmark accepts both 540×960 game frames and screenshots of the full LDPlayer window with its title bar and toolbar. Run it from the repository root:

```bash
rtk bun run bench:campaign-scan
```

The script reads every image in this folder and prints the detected stage, deployed count, recognition path, missing families, and elapsed time. Pass `--compare` to also measure the slower full catalog scan. Pass `--runs 3` to measure repeated scans and cache reuse.

Run `rtk bun run test:campaign-captures` to check labeled screenshots, roster card recognition, direct dragging, cache invalidation, GUI session decisions, and the AVD test entrypoint. Captures taken after a drag help diagnose misses without scanning the board during normal deployment.

Add a screenshot to `cases.json` when you know its correct stage and deployed count. Add `missing` when you also know which Tatari families are absent. The campaign capture test and benchmark check only the expectations you supplied. Unlabeled screenshots are still benchmarked, but cannot establish whether a Tatari was missed.

For a screenshot whose small sprites need the previous verified team, add `prior_board` with the saved board JSON filename. Keep the matching PNG beside it with the same basename. The capture test and benchmark will verify the known roster against the new image before inferring the missing families.

import { expect, test } from "bun:test";
import { deployWorkflowArgs, versionTag } from "./version-tag";

test("version tag uses the release version without commit suffix", () => {
  expect(versionTag("2.0.1")).toBe("v2.0.1");
  expect(() => versionTag("2.0.1-beta")).toThrow();
});

test("deploy dispatch checks out the created version tag", () => {
  expect(deployWorkflowArgs("v2.0.1")).toEqual([
    "workflow", "run", "deploy-update.yml", "--ref", "main", "-f", "version_tag=v2.0.1",
  ]);
});

import { readFileSync } from "node:fs";
import { join } from "node:path";

export const VERSION_PATTERN = /^\d+\.\d+\.\d+$/;

export function packageVersion(root: string): string {
  const value: unknown = JSON.parse(readFileSync(join(root, "package.json"), "utf8")).version;
  if (typeof value !== "string" || !VERSION_PATTERN.test(value)) {
    throw new Error("package.json version must be X.Y.Z");
  }
  return value;
}

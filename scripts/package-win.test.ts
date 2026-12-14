import { expect, test } from "bun:test";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pyinstallerArgs } from "./package-win";

test("Windows package builds the onedir spec with bundled ADB", () => {
  const temp = mkdtempSync(join(tmpdir(), "gametool-package-"));
  try {
    for (const name of ["adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"]) {
      writeFileSync(join(temp, name), "test");
    }
    const args = pyinstallerArgs(join(temp, "repo"), join(temp, "adb.exe"));
    expect(args).toEqual([
      "uv", "run", "--extra", "windows", "--no-editable", "pyinstaller", "--noconfirm", "--clean",
      "--distpath", join(temp, "repo", "dist"),
      join(temp, "repo", "scripts", "GameTool.spec"),
    ]);
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
});

test("PyInstaller spec locates project root from its scripts directory", () => {
  const spec = readFileSync(join(import.meta.dir, "GameTool.spec"), "utf8");
  expect(spec).toMatch(/^root = Path\(SPECPATH\)\.resolve\(\)\.parent$/m);
  expect(spec).toContain("coll = COLLECT(");
  expect(spec).toContain("console=False");
});

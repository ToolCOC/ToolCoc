import { expect, test } from "bun:test";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pyinstallerArgs } from "./package-win";

test("Windows package embeds GUI, assets, config and ADB in one executable", () => {
  const temp = mkdtempSync(join(tmpdir(), "gametool-package-"));
  try {
    for (const name of ["adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"]) {
      writeFileSync(join(temp, name), "test");
    }
    const args = pyinstallerArgs(join(temp, "repo"), join(temp, "adb.exe"));
    expect(args).toContain("--onefile");
    expect(args).toContain("--windowed");
    expect(args).toContain("--icon");
    expect(args.some((item, index) => item === "--collect-all" && args[index + 1] === "windows_capture"))
      .toBe(true);
    expect(args.some((item, index) => item === "--collect-data" && args[index + 1] === "certifi"))
      .toBe(true);
    expect(args.slice(args.indexOf("--copy-metadata"), args.indexOf("--copy-metadata") + 2))
      .toEqual(["--copy-metadata", "gametool"]);
    expect(args).toContain(join(temp, "repo", "assets", "logo.ico"));
    expect(args).toContain("src/gametool/gui.py");
    expect(args.some((arg) => arg.endsWith(";assets"))).toBe(true);
    expect(args.some((arg) => arg.endsWith(";config"))).toBe(true);
    expect(args.some((arg) => arg.endsWith("adb.exe;."))).toBe(true);
    expect(args.some((arg) => arg.endsWith("AdbWinApi.dll;."))).toBe(true);
  } finally {
    rmSync(temp, { recursive: true, force: true });
  }
});

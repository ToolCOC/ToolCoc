import { expect, test } from "bun:test";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { findIscc, innoArgs } from "./package-setup";

test("installer compiler uses the repository setup script", () => {
  const args = innoArgs("C:\\project", "C:\\Inno Setup 6\\ISCC.exe", "9.8.7");
  expect(args[0]).toBe("C:\\Inno Setup 6\\ISCC.exe");
  expect(args[1]).toBe("-dAppVersion=9.8.7");
  expect(args[2]).toContain("game-tool.iss");
});

test("installer compiler can be supplied through ISCC_PATH", () => {
  const temp = mkdtempSync(join(tmpdir(), "gametool-inno-"));
  const previous = process.env.ISCC_PATH;
  try {
    const compiler = join(temp, "ISCC.exe");
    writeFileSync(compiler, "test");
    process.env.ISCC_PATH = compiler;
    expect(findIscc()).toBe(compiler);
  } finally {
    if (previous === undefined) delete process.env.ISCC_PATH;
    else process.env.ISCC_PATH = previous;
    rmSync(temp, { recursive: true, force: true });
  }
});

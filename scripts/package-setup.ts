import { existsSync } from "node:fs";
import { join, resolve } from "node:path";
import { packageVersion } from "./version";

export function findIscc(): string {
  const candidates = [
    process.env.ISCC_PATH,
    process.env["ProgramFiles(x86)"] &&
      join(process.env["ProgramFiles(x86)"], "Inno Setup 6", "ISCC.exe"),
    process.env.ProgramFiles && join(process.env.ProgramFiles, "Inno Setup 6", "ISCC.exe"),
  ].filter((path): path is string => Boolean(path));
  const compiler = candidates.find((path) => existsSync(path));
  if (!compiler) throw new Error("ISCC.exe not found; install Inno Setup 6 or set ISCC_PATH");
  return compiler;
}

export function innoArgs(root: string, compiler: string, version: string, updateOnly = false): string[] {
  return [
    compiler,
    `-dAppVersion=${version}`,
    ...(updateOnly ? ["-dUpdateOnly=1"] : []),
    join(root, "scripts", "game-tool.iss"),
  ];
}

if (import.meta.main) {
  if (process.platform !== "win32") {
    console.error("macOS không thể tạo GameToolSetup.exe trực tiếp. Hãy dùng GitHub Actions > Build Windows Setup.");
    process.exit(1);
  }
  const root = resolve(import.meta.dir, "..");
  if (!existsSync(join(root, "dist", "GameTool", "GameTool.exe"))) {
    throw new Error("dist/GameTool/GameTool.exe is missing; run bun run package:win first");
  }
  const compiler = findIscc();
  const version = packageVersion(root);
  for (const updateOnly of [false, true]) {
    const result = Bun.spawnSync(innoArgs(root, compiler, version, updateOnly), {
      cwd: root,
      stdout: "inherit",
      stderr: "inherit",
    });
    if (result.exitCode !== 0) throw new Error(`Inno Setup exited with ${result.exitCode}`);
    const output = join(root, "dist", updateOnly ? "GameToolUpdate.exe" : "GameToolSetup.exe");
    if (!existsSync(output)) throw new Error(`Inno Setup did not create ${output}`);
    console.log(`Installer ready: ${output}`);
  }
}

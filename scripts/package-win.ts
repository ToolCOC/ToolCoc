import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

export function pyinstallerArgs(root: string, adb: string): string[] {
  const binaries = ["adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll"]
    .map((file) => join(dirname(adb), file))
    .filter((file) => existsSync(file));
  return [
    "uv", "run", "--extra", "windows", "pyinstaller",
    "--noconfirm", "--clean", "--onefile", "--windowed",
    "--name", "GameTool", "--paths", "src", "--collect-all", "cv2",
    "--collect-all", "windows_capture",
    "--collect-data", "certifi",
    "--copy-metadata", "gametool",
    "--icon", join(root, "assets", "logo.ico"),
    "--add-data", `${join(root, "assets")};assets`,
    "--add-data", `${join(root, "config")};config`,
    ...binaries.flatMap((file) => ["--add-binary", `${file};.`]),
    "src/gametool/gui.py",
  ];
}

export function findAdb(root: string): string {
  const candidates = [
    process.env.ADB_PATH,
    process.env.ANDROID_HOME && join(process.env.ANDROID_HOME, "platform-tools", "adb.exe"),
    process.env.ANDROID_SDK_ROOT && join(process.env.ANDROID_SDK_ROOT, "platform-tools", "adb.exe"),
    join(root, "adb.exe"),
  ].filter((path): path is string => Boolean(path));
  const adb = candidates.find((path) => existsSync(path));
  if (!adb) throw new Error("Set ADB_PATH to adb.exe or install Android platform-tools before packaging");
  return adb;
}

if (import.meta.main) {
  if (process.platform !== "win32") {
    console.error("macOS không thể chạy PyInstaller để tạo .exe Windows. Hãy dùng GitHub Actions > Build Windows Setup để lấy GameToolSetup.exe.");
    process.exit(1);
  }
  const root = resolve(import.meta.dir, "..");
  const adb = findAdb(root);
  const preflight = Bun.spawnSync(
    ["uv", "run", "--extra", "windows", "python", "-c", "import tkinter, cv2, windows_capture"],
    { cwd: root, stdout: "inherit", stderr: "inherit" },
  );
  if (preflight.exitCode !== 0) throw new Error("Windows Python must provide tkinter, OpenCV and windows-capture");
  const result = Bun.spawnSync(pyinstallerArgs(root, adb), {
    cwd: root,
    stdout: "inherit",
    stderr: "inherit",
  });
  if (result.exitCode !== 0) throw new Error(`PyInstaller exited with ${result.exitCode}`);
  const output = join(root, "dist", "GameTool.exe");
  if (!existsSync(output)) throw new Error(`PyInstaller did not create ${output}`);
  console.log(`Windows GUI ready: ${output}`);
}

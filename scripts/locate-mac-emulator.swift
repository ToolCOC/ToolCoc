import CoreGraphics
import Foundation

guard CGPreflightScreenCaptureAccess() else {
    _ = CGRequestScreenCaptureAccess()
    fputs("The app running this command needs Screen Recording permission to capture the Android emulator.\n", stderr)
    exit(2)
}

let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
let candidates = windows.compactMap { window -> (Int, Int, Int, Int)? in
    let owner = window[kCGWindowOwnerName as String] as? String ?? ""
    let layer = window[kCGWindowLayer as String] as? Int ?? -1
    guard owner.localizedCaseInsensitiveContains("qemu-system"), layer == 0,
          let bounds = window[kCGWindowBounds as String] as? [String: Any],
          let x = bounds["X"] as? Int, let y = bounds["Y"] as? Int,
          let width = bounds["Width"] as? Int, let height = bounds["Height"] as? Int,
          width >= 300, height >= 500 else { return nil }
    return (x, y, width, height)
}

guard let window = candidates.max(by: { $0.2 * $0.3 < $1.2 * $1.3 }) else {
    fputs("No visible Android emulator window found.\n", stderr)
    exit(2)
}
print("\(window.0) \(window.1) \(window.2) \(window.3)")

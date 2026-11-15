# Game Tool v2 — Artifact Adventure

Python 3.11+ nhận diện trực tiếp các crop trong `assets/` trên màn hình Android đã chuẩn hóa
540×960. Không cần ảnh full frame để làm template. ADB là backend mặc định trên Android
Studio emulator (macOS) và LDPlayer (Windows). Trên Windows có thêm dxcam + PostMessage,
và SendInput khi LDPlayer không nhận PostMessage.

## Chuẩn bị

- Cài [Bun](https://bun.sh/) và [uv](https://docs.astral.sh/uv/) cho máy phát triển.
- Bật ADB trên emulator. `adb devices` phải hiển thị đúng một thiết bị, hoặc truyền
  `--serial <device-id>` sau lệnh Bun.
- Có thể giữ Pixel 8a ở 1080×2400. Nếu game hiển thị trong vùng 9:16 có viền đen, tool
  tự tách vùng game rồi chuẩn hóa về 540×960 và ánh xạ click về màn hình thật. Nếu game
  hiển thị toàn màn hình 9:20, tool giữ tỉ lệ và dùng frame 540×1200.

## Lệnh qua Bun

```bash
bun run test
bun run lint
bun run typecheck
bun run typecheck:windows
bun run build
bun run capture -- --output output/current.png --serial <device-id>
bun run diagnose -- --image output/current.png
bun run bench -- --image output/current.png
bun run run:avd -- --serial <device-id>
bun run run:ldplayer:window
bun run run:ldplayer:sendinput
```

Trên LDPlayer, dùng `bun run run:ldplayer -- --serial <device-id>` lúc phát triển.
Mọi lệnh đều đọc `config/artifact_adventure.yaml` và `assets/` từ thư mục dự án. Có thể
truyền `--config` và `--assets` để chọn flow và thư mục crop khác.

`diagnose` in score/vị trí ứng viên kể cả khi dưới ngưỡng, lý do từ chối, tâm nút, điểm
bấm dự kiến và nhãn màu; lệnh này không click. Trước khi
chạy thật, nên chụp một ảnh ở mỗi màn hình rồi kiểm tra score và tâm. Nếu crop bị sai tỉ
lệ, sửa danh sách `scales` trong YAML. Nếu ROI lệch, sửa `roi` hoặc bỏ ROI để tìm toàn
frame. Vùng màu của `choice` được tính tương đối từ crop `btn_fight` đã tìm thấy.
`bun run build` tạo wheel/sdist Python trong `dist/`; lệnh này chạy được trên macOS.
`bun run gui` mở giao diện desktop để thử bố cục trên máy phát triển; chức năng tự tìm
LDPlayer chỉ chạy trên Windows.
Ảnh `assets/photo_2026-11-14_16-05-09.jpg` đã được dùng để kiểm tra nhánh đỏ 25% + 10%.
Nhánh xanh hiện dùng màu tham chiếu trong plan; chưa có ảnh thật gần mốc 40% để xác nhận
thời điểm game đổi màu.

## An toàn và hiệu chỉnh

- Một `ClickGate` dùng chung cho mọi màn hình và popup, khoảng cách click tối thiểu 1 giây.
- Sau click, tool chờ anchor đổi hoặc hết 5 giây; retry tối đa 3 lần rồi tạm dừng.
- Màu lạ, màn hình không nhận diện quá 30 giây hoặc vượt 40 click/phút sẽ tạm dừng và lưu
  frame vào `output/` cùng log `events.jsonl`.
- Flow nhận ba màu tỷ lệ: xanh, vàng, đỏ; lựa chọn trong GUI quyết định khi nào rút lui.
  Bộ đọc glyph là module tùy chọn và
  chưa bật trong flow vì chưa có đủ crop chữ số.
- `accept` hoặc việc game quay về màn **Bắt Đầu Phiêu Lưu** sau khi đã vào lượt kết thúc
  một session. Đếm đuốc đang tắt vì chưa có crop chữ số `0`.
- Nút `advance` thử hai crop chữ từ AVD và LDPlayer trong vùng đáy màn hình, rồi dùng
  offset `[0, -45]` để bấm gần tâm vòng tròn. Kiểm tra điểm này trên `diagnose` trước
  khi chạy phiên thật.
- Matcher hiện dùng OpenCV grayscale CCOEFF. Mask chữ cho `tap_continue` được tạo tự động
  từ crop bằng Otsu. Có thể thêm matcher, policy hoặc action bằng class mới rồi đăng ký trong
  `config.py` / `engine.py`; popup mới chỉ cần thêm `interrupts` trong YAML.

## GameTool.exe cho LDPlayer trên Windows

Trên máy build Windows có Bun, uv và Android platform-tools:

```powershell
$env:ADB_PATH = 'C:\path\to\platform-tools\adb.exe'
bun run test
bun run lint
bun run typecheck
bun run package:win
```

Lệnh tạo một file `dist/GameTool.exe`. Chép file này cho người dùng; họ chỉ cần mở một
instance LDPlayer và bấm **Start**. App tự tìm cửa sổ LDPlayer, xác định ADB serial của
instance đó và kiểm tra framebuffer đúng **1080×1920**, mật độ hiển thị **480 DPI** trước cú click đầu tiên. Nếu không
tìm được instance, có nhiều instance cùng chạy, ADB chưa bật, hoặc độ phân giải sai, app
ghi lỗi trong bảng log và không click. Nếu LDPlayer đặt ở độ phân giải khác, chỉnh độ
phân giải và DPI của instance rồi khởi động lại giả lập trước khi bấm Start.

**Stop** dừng sau thao tác ADB đang thực hiện hoặc trong lúc chờ giữa hai lượt. Ô
**Timeout click (ms)** là thời gian chờ màn hình đổi sau mỗi click trước khi retry.
**Nghỉ giữa lượt (ms)** mặc định 5000 ms; **Số lượt** mặc định 1. Tick **Chạy vô hạn** để
lặp cho đến khi bấm Stop. Sau mỗi lượt, app đợi màn hình **Bắt Đầu Phiêu Lưu** xuất hiện
rồi mới chạy tiếp. **Apply** hoặc **Start** áp dụng và lưu các giá trị tại
`%LOCALAPPDATA%\GameTool\settings.json`. GameTool giữ khoảng cách click tối thiểu 1 giây
và các giới hạn an toàn trong flow. Log và ảnh khi tạm dừng lưu tại
`%LOCALAPPDATA%\GameTool\output`.
**Rút lui khi tỷ lệ** mặc định **Đỏ**: xanh/vàng đánh, đỏ rút. Chọn **Vàng** để rút ở
vàng hoặc đỏ; chọn **Khô máu** để đánh ở cả ba màu. Màu không nhận diện được vẫn tạm dừng.
Khi một session tạm dừng hoặc phát sinh lỗi trong lúc chạy, app chờ 5 giây rồi thử lại
từ màn hình hiện tại, tối đa 5 lần. Lỗi lúc chờ màn bắt đầu cũng được thử lại. Sau khi
session chạy xong, bộ đếm retry về 0. Hết 5 lần mà vẫn lỗi, app dừng và giữ log cùng
ảnh chụp để kiểm tra.
Nút **Xóa log** xóa bảng log, file sự kiện và toàn bộ ảnh capture trong
`%LOCALAPPDATA%\GameTool\output`. Nếu đang chạy, app dừng session trước rồi xóa;
cấu hình vẫn được giữ lại.

PyInstaller phải chạy trên Windows để tạo và thử file `.exe`. `bun run build` trên macOS
chỉ tạo wheel/sdist Python, không tạo được file Windows `.exe`.

## Tạo một file setup khi chỉ có Mac

Repo có workflow [Build Windows Setup](.github/workflows/build-windows-setup.yml). Mỗi lần push
lên `main`, GitHub Actions dùng Windows runner để chạy test, build `GameTool.exe`, biên dịch
installer bằng Inno Setup và tạo Release kèm `GameToolSetup.exe`. Vào mục **Releases** của
GitHub repository, tải trực tiếp file setup và gửi cho người dùng cuối. Mỗi Release có tag
gồm version và commit rút gọn, nên có thể xác định đúng source của file setup. Có thể chạy
thủ công từ **Actions → Build Windows Setup → Run workflow** trên `main` khi cần. Người dùng
cuối chỉ cần chạy file setup; không cần Bun, uv, Python hoặc source. Trong setup có ô
**Create a desktop shortcut**, mặc định bỏ chọn. Biểu tượng của app, shortcut và setup
được tạo từ `assets/logo.jpg`; chạy `bun run icon:build` nếu thay ảnh logo.

Nếu bạn có máy build Windows, chạy `bun run package:setup` tại repo để tạo
`dist/GameToolSetup.exe`. Script sẽ tự gọi `bun run package:win` trước. Máy build cần Bun,
uv, Android platform-tools và Inno Setup 6; đặt `ADB_PATH` và `ISCC_PATH` nếu công cụ ở
đường dẫn khác mặc định. Máy Mac không chạy được `package:win` hoặc `package:setup` trực
tiếp vì PyInstaller tạo binary theo hệ điều hành đang chạy.

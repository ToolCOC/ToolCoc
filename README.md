# Game Tool v2

Python 3.11+ nhận diện trực tiếp các crop trong `assets/` trên màn hình Android đã chuẩn hóa
540×960. Không cần ảnh full frame để làm template. ADB là backend mặc định trên Android
Studio emulator (macOS) và LDPlayer (Windows). Trên Windows, tab Câu Cá chụp riêng cửa sổ
LDPlayer bằng Windows Graphics Capture và gửi thao tác bằng PostMessage; có thể dùng
SendInput khi LDPlayer không nhận PostMessage.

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
Ứng dụng desktop dùng chung chuẩn LDPlayer **1080×1920, 480 DPI** cho mọi tab.
Ảnh `assets/photo_2026-11-14_16-05-09.jpg` đã được dùng để kiểm tra nhánh đỏ 25% + 10%.
Nhánh xanh hiện dùng màu tham chiếu trong plan; chưa có ảnh thật gần mốc 40% để xác nhận
thời điểm game đổi màu.

## CozyFarm — quét nhà và danh sách UID

Giao diện desktop có tab **Phiêu Lưu Cổ Vật**, **CozyFarm** và **Câu Cá**. Ở tab CozyFarm, mở trang
chủ sự kiện rồi bấm **Start**: tool tìm nút có cả biểu tượng lẫn chữ **Hỗ Trợ** ở góc dưới
phải và bấm vào đó. Khi màn **Yêu Cầu Hỗ Trợ** xuất hiện, tool bấm kính lúp ở mép phải.
Trong hộp **Tìm Kiếm**, tool nhập UID đầu tiên từ danh sách, bấm kính lúp cạnh ô nhập,
chờ profile xuất hiện rồi bấm nút **Hỗ Trợ** trên profile. Khi nút **Thích** xuất hiện,
tool biết đã vào nhà. Tool nhấn F5 của LDPlayer từng lần để thu nhỏ camera; ảnh chụp xác
nhận khi tỷ lệ không giảm nữa. Sau đó tool tìm biểu tượng cây trồng trên đầu Tatari, kéo
qua hai mép nhà khi cần và bấm trực tiếp **một** biểu tượng để mở bảng Tatari.
Khi bảng Tatari hiện ra, tool đọc **Tốc Độ Tăng Trưởng**. Nếu số đọc được lớn hơn hoặc bằng
ngưỡng đã lưu (mặc định **220%**), tool nhận diện và bấm nút **Hỗ Trợ**, chờ chữ
**Đã được hỗ trợ** xuất hiện, chạm vùng tối để đóng bảng rồi tiếp tục quét nhà.
Nếu thấp hơn, tool chạm vùng tối bên ngoài để đóng bảng, bỏ qua Tatari vừa xem và tiếp tục
quét nhà. Tool đối chiếu hình chữ của tên Tatari trên bảng với các bảng đã xem, kết hợp
vị trí biểu tượng để phân biệt các Tatari trùng tên. Số Tatari có biểu tượng không cố định;
tool tìm đến hai mép nhà, bấm nút **X** dùng chung để về màn **Yêu Cầu Hỗ Trợ** khi không
còn mục phù hợp. Nếu không đọc chắc chắn
phần trăm hoặc tên trên bảng, tool tạm dừng và lưu ảnh để kiểm tra.
Danh sách UID là ô nhiều dòng, phân cách bằng dấu phẩy; mặc định
`33212285,30623618,12200354`. Có thể bật **Chạy theo lịch** với các mốc hằng ngày
theo UTC, mặc định **00:00 và 07:00 UTC** nhưng tắt sẵn. Lịch chỉ hoạt động khi ứng dụng
desktop đang mở. Mỗi mốc chỉ kích hoạt một lần; nếu tool đang chạy thì mốc đó được bỏ qua.
Sau khi sửa danh sách, ngưỡng hoặc lịch, bấm **Lưu cấu hình** để kiểm tra, áp dụng
cho lần chạy tiếp theo và lưu trong cấu hình riêng của CozyFarm. Nếu có thay đổi chưa lưu,
**Start** sẽ yêu cầu lưu trước. Sau khi về màn hỗ trợ, tool tìm UID tiếp theo, xóa UID cũ
trong ô nhập trước khi gõ UID mới. Hết danh sách thì phiên dừng ở màn bước 2. Mỗi lúc chỉ một module được điều khiển
LDPlayer. **Stop** chặn các click tiếp theo.

Flow nằm ở `config/cozy_farm.yaml`; mẫu biểu tượng cây nằm trong `assets/cozy_farm/`, còn
mẫu nút Thích và thuật toán quét nhà nằm trong phần `common`/`house` để module khác dùng lại.
Mẫu X gọn nằm trong `assets/common/` và bộ nhận diện X nhận ROI từ từng màn hình.
CozyFarm dùng cùng chuẩn framebuffer **1080×1920, 480 DPI** của ứng dụng desktop. Crop đã
được kiểm tra với ảnh mẫu 1080×2400 và ảnh AVD thật 1080×1920; frame AVD được chuẩn hóa
về 540×960 trước khi nhận diện và ánh xạ ngược khi bấm. Bộ đọc nhận đúng 57%
trong ảnh mẫu; các giá trị khác được kiểm tra bằng chữ số mô phỏng. Chưa có lượt chạy thật
trên LDPlayer Windows ở 1080×1920; cần chụp màn hình thực tế để hiệu chỉnh nếu biểu tượng
không được nhận diện.

Để chạy CozyFarm trực tiếp trên AVD đang mở bằng CLI của tool:

```bash
bun run test:cozy-farm
```

Lệnh dùng danh sách UID và ngưỡng đã lưu trong GameTool, hoặc giá trị mặc định khi chưa
có cấu hình; lịch chạy không tham gia phiên test. AVD cần hiển thị trang chủ sự kiện ở
1080×1920, 480 DPI. Sự kiện và ảnh khi tạm dừng/lỗi nằm trong `output/cozy_e2e/`.
Có thể dùng `uv run gametool diagnose --config config/cozy_farm.yaml --image <ảnh-chụp>`
để xem điểm nhận diện từ ảnh đã lưu. Trên AVD, thao tác thu nhỏ gửi phím Android
`KEYCODE_ZOOM_OUT`; nếu game không phản hồi, tool tạm dừng và lưu ảnh để kiểm tra.

## Câu Cá — bấm nút vào lượt

Mở trang chủ **Cuộc Thi Câu Cá** trên LDPlayer rồi chọn tab **Câu Cá** và bấm **Start**.
Tool nhận diện viền tròn xanh của nút ở giữa phía dưới màn hình và bấm để thả câu. Sau đó
tool chờ bảng **Ngay! Kéo cần đi!** cùng nút tím xuất hiện rồi bấm nút tím. Khi thanh
progress xuất hiện, tool theo dõi mốc mồi câu và vùng vàng trên từng khung hình; mốc
được dự đoán đi vào vùng vàng thì bấm nút tím. Tốc độ mốc được đặt sẵn trong source
(178 px/giây trên khung chuẩn 540 px); hai ảnh đầu xác định chiều chạy, sau đó tool
phản xạ vị trí tại hai giới hạn thanh và tính cả độ trễ chụp ảnh, gửi click. Tool nhắm vào nửa giữa
của vùng vàng; nếu ảnh đến chậm hơn 250 ms và sai số dự đoán lớn, tool bỏ qua cú bấm
đó để chờ lượt kế tiếp. Với ảnh còn mới, tool tính thời điểm mốc đến giữa vùng vàng
rồi hẹn click ngay từ trước khi mốc đi vào vùng, bất kể vùng vàng rộng hay hẹp. Vùng vàng có thể dài ngắn và nằm ở bất kỳ vị trí
nào trên thanh. Tool tiếp tục căn các lượt sau, chỉ bấm một lần cho mỗi lần mốc đi vào
vùng vàng. Thanh progress có thể không xuất hiện trong một lượt. Khi bảng kết quả hiện,
tool bấm nút xanh **Nhận Ngay** trên màn Phần Thưởng nếu có; với màn kết quả không có
nút đó, tool bấm vào vùng tối để đóng. Lượt kết thúc khi về trang chủ.
Nếu thanh progress biến mất mà chưa về trang chủ, tool chờ thêm 10 giây trước khi kết thúc.
Tab Câu Cá có **Số lượt** (mặc định 1), **Chạy vô hạn** và **Nghỉ giữa lượt (ms)**.
Khoảng nghỉ mặc định của GUI là 150 ms. Nhập 0 để bỏ bước chờ và bắt đầu lượt tiếp theo
ngay khi trang chủ sẵn sàng. Start áp dụng và lưu cấu hình riêng tại
`%LOCALAPPDATA%\GameTool\fishing\settings.json`; giá trị đã lưu trước đó vẫn được giữ.
Tab luôn hiển thị số lượt câu **Thành công** và **Thất bại** trong phiên mở app.
Màn kết quả hoặc phần thưởng được tính một lần thành công; lượt kết thúc không có hai
màn đó được tính thất bại. Lỗi kỹ thuật và tạm dừng không tăng bộ đếm thất bại.
Vùng biểu tượng cần câu ở giữa nút xanh được bỏ khỏi mẫu nhận diện vì cần câu thay đổi theo bậc.
**Stop** hủy phiên khi tool còn đang chờ. Sự kiện và ảnh tạm dừng
được lưu trong `%LOCALAPPDATA%\GameTool\fishing\output`.

Flow và mẫu ảnh nằm ở `config/fishing.yaml` và `assets/fishing/`. Mẫu được lấy từ ảnh
tham chiếu 576×1280; cần kiểm tra thực tế trên LDPlayer 1080×1920 trước khi dùng với
các giao diện sự kiện hoặc kích thước nút khác.

Để chạy liên tục trên AVD khi đang mở trang chủ Câu Cá:

```bash
bun run test:fishing
```

Script dùng `emulator-5554` mặc định, không nghỉ giữa các lượt (0 ms) và chạy vô hạn cho tới khi bấm Ctrl+C; có thể
truyền serial khác bằng `bash scripts/test-fishing-avd.sh <serial>`. Để chạy một lượt,
dùng `bun run test:fishing:once`. Tab desktop vẫn có số lượt và chế độ vô hạn riêng.
Script tự chuyển vào thư mục gốc của source. Log và ảnh lỗi/tạm dừng luôn nằm trong
`output/fishing_e2e/` của source, kể cả khi gọi script từ thư mục khác.
Trên Mac, lệnh test chụp trực tiếp cửa sổ Android Emulator để theo kịp thanh progress;
ADB chỉ dùng để xác định kích thước màn hình và gửi thao tác. Cấp quyền **Screen Recording**
cho ứng dụng terminal đang chạy lệnh trong System Settings → Privacy & Security,
sau đó mở lại terminal nếu macOS yêu cầu. Nếu thiếu quyền hoặc cửa sổ emulator không hiện,
lỗi được ghi vào `output/fishing_e2e/errors.jsonl`.

Để chạy cùng đường chụp cửa sổ nhanh của tab Câu Cá trên Windows với LDPlayer:

```powershell
bun run test:fishing:ldplayer
```

Lệnh này cũng chạy vô hạn. Dùng `bun run test:fishing:ldplayer:once` để chạy một lượt.

Để mở GUI từ mã nguồn trên Windows, dùng `bun run gui:windows`. Bản `GameTool.exe`
đã đóng gói thư viện chụp cửa sổ. Windows Graphics Capture giữ luồng hình của LDPlayer
khi cửa sổ khác che lên; không thu nhỏ LDPlayer vì game có thể ngừng vẽ khung hình.
Khi cửa sổ không phát khung hình mới, tool lấy ảnh qua ADB và vẫn bấm nhanh qua
PostMessage nếu vùng game còn hợp lệ. Nếu vùng game đổi vị trí, tool dùng ADB cho cả
ảnh và thao tác đến khi phiên chụp tiếp theo bắt đầu. Ảnh ADB có thể chậm hơn khi căn
thanh Câu Cá. Sự kiện terminal nằm trong `output/fishing_ldplayer_e2e/`.

## An toàn và hiệu chỉnh

- Một `ClickGate` dùng chung cho các màn hình và popup thông thường, khoảng cách click tối
  thiểu 1 giây. Cú căn mốc vàng của Câu Cá gửi ngay để kịp biểu tượng đang chuyển động.
- Sau click, tool chờ anchor đổi hoặc hết 5 giây; retry tối đa 3 lần rồi tạm dừng.
- Màu lạ, màn hình không nhận diện quá 30 giây hoặc vượt 40 click/phút sẽ tạm dừng và lưu
  frame vào `output/` cùng log `errors.jsonl`.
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
Mỗi module lưu sự kiện thường trong `events.jsonl`, còn lỗi, tạm dừng và các lần thử lại
trong `errors.jsonl`. Thư mục GUI của ba module lần lượt là `output`,
`cozy_farm/output` và `fishing/output` dưới thư mục dữ liệu GameTool. Nút chung
**Mở thư mục log** mở thư mục tương ứng với tab đang chọn. Các script terminal dùng
thư mục `output/` trong source như chỉ định bởi lệnh chạy.
**Rút lui khi tỷ lệ** mặc định **Đỏ**: xanh/vàng đánh, đỏ rút. Chọn **Vàng** để rút ở
vàng hoặc đỏ; chọn **Khô máu** để đánh ở cả ba màu. Màu không nhận diện được vẫn tạm dừng.
Khi một session tạm dừng hoặc phát sinh lỗi trong lúc chạy, app chờ 3 giây rồi thử lại
từ màn hình hiện tại, tối đa 5 lần. Lỗi lúc chờ màn bắt đầu cũng được thử lại. Sau khi
session chạy xong, bộ đếm retry về 0. Hết 5 lần mà vẫn lỗi, app dừng và giữ log cùng
ảnh chụp để kiểm tra.
Nút **Xóa log** xóa bảng log, cả hai file log và toàn bộ ảnh capture trong
`%LOCALAPPDATA%\GameTool\output`. Nếu đang chạy, app dừng session trước rồi xóa;
cấu hình vẫn được giữ lại.

PyInstaller phải chạy trên Windows để tạo và thử file `.exe`. `bun run build` trên macOS
chỉ tạo wheel/sdist Python, không tạo được file Windows `.exe`.

## Tạo một file setup khi chỉ có Mac

Khi phát hành phiên bản mới, chỉ sửa `version` trong `package.json`. Python package,
file setup Windows và các script tạo tag/release đều đọc phiên bản từ đó.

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

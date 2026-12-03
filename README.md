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

Giao diện desktop có tab **Phiêu Lưu Cổ Vật**, **CozyFarm**, **Câu Cá** và **Chiến dịch**. Ở tab CozyFarm, mở trang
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

## Chiến dịch — thu hồi, bổ sung và xếp đội hình

Mở màn triển khai đội hình Chiến dịch trên LDPlayer như ảnh mẫu, chọn tab **Chiến dịch**
và bấm **Start**. Tool kiểm tra độ phân giải 1080×1920, 480 DPI, rồi đối
chiếu thanh **Đã triển khai** cùng hai nút **Triển Khai Nhanh** và **Tự Động Chiến Đấu**.
Kết quả hiển thị trong tab và log riêng tại `%LOCALAPPDATA%\GameTool\campaign\output`.
Tool đọc mã màn bằng ảnh mẫu và nhận diện chữ số, rồi lấy đội hình tham khảo 5 × 5 từ
[Critter Formations](https://critterformations.com/chapter/35/).
Ảnh Tatari của đội hình đề xuất hiện trên ma trận 5 × 5; đưa chuột lên ô để xem tên đầy đủ.
Muốn thay đội hình, bấm **Tùy chỉnh** trước **Start**. Khi tool nạp đội hình và tạm dừng,
bấm ô cần đổi, tìm Tatari theo tên hoặc hệ, chọn Tatari rồi bấm **Start** lần nữa để tiếp tục.
Nút **Dùng đề xuất** chuyển lại đội hình mặc định. Chỉnh sửa được giữ cho cùng mã màn
trong phiên chạy hiện tại; sang màn khác sẽ nạp đội hình của màn mới.
Nếu trạng thái báo chưa nhận diện được thanh số lượng Tatari dù màn triển khai đang mở,
bấm **Stop**, chụp ảnh màn game và lấy `events.jsonl` trong thư mục log để kiểm tra mẫu nhận diện.
Nếu không đọc được mã màn, tool lưu `unknown_stage.png`. Dữ liệu đội hình có
trong `assets/campaign/formations.json`. Tab nhận diện Tatari trên bàn, click những Tatari ngoài đội hình đề
xuất khi điểm khớp đủ chắc chắn, rồi đọc lại số lượng đã triển khai. Sau bước thu hồi,
tool dùng lại đội hình và kết quả quét bàn cờ để tìm Tatari còn thiếu, lọc thẻ theo hệ,
nhận diện sprite trong thẻ trước khi chọn và bỏ qua màu nền tier. Sau khi chọn, tool đọc
lại số lượng triển khai; nếu tên trên bàn nhận chắc nhưng khác tên trên thẻ, tool dừng
và giữ nguyên thẻ để kiểm tra, tránh thu hồi nhầm.
Sau khi chọn hệ, tool kiểm tra ngay các thẻ đang thấy, rồi cuộn sang phải từng bước khoảng
một chiều rộng thẻ. Nếu game giữ vị trí cuộn cũ và thẻ vẫn chưa tìm thấy ở mép phải,
tool mới cuộn ngược sang trái;
nếu không tìm được mục cần thiết, log ghi tên còn thiếu. Mẫu thẻ đã xác minh được lưu
trong cache local theo AVD; khi sao hoặc hình Tatari đổi, tool thử lại bằng sprite trong
assets, kể cả phần thân không bị phụ kiện che mặt, rồi cập nhật cache sau khi chọn thành công.
Khi đủ số Tatari mà form đề xuất, tool
tính trước các lượt kéo tới ô trống, xác minh lượt kéo đầu rồi gửi tối đa 7 thao tác liên tục
trước lần chụp tiếp theo. Lệnh kéo dùng 1200 ms theo thời lượng đã xác minh trên AVD; nếu số lượng hoặc tên quân không
chắc chắn, tool dừng trước khi kéo tiếp và lưu chẩn đoán. Khi các quân đúng ô, tool
bấm **Tự Động Chiến Đấu** để lưu đội hình và xác minh màn chiến đấu đã mở. Khi mở tab,
runtime nạp manifest, đội hình local và mẫu sprite một lần trong nền; các lượt tiếp theo
dùng lại dữ liệu trong bộ nhớ.
Tool chỉ thao tác khi thanh **Đã triển khai** hiện trên màn xếp đội hình. Khi gặp nút
**Trùm!** trên bản đồ, tool bấm nút để mở màn xếp đội hình; khi thấy nút **Tiếp Tục**
sau trận, tool bấm để trở về bản đồ. Khi đang tự động chiến đấu, tool chỉ chờ. Danh sách thẻ được so sau khi đã hết hiệu ứng đàn hồi ở mép, tránh vuốt
lặp lại khi không còn thẻ mới.
Nếu trận thất bại, tool ghi số lần thua theo AVD và mã ải vào `losses.json`, bấm **Thử Lại**
và áp dụng lại đội hình đang chọn. Tool dừng ở màn thất bại khi cùng một ải đã thua 3 lần;
khi sang ải mới, số lần thua của ải trước được xóa. Lệnh `bun run test:campaign` theo dõi
trận sau khi vào Tự Động Chiến Đấu để xử lý luồng này.
Mỗi lượt thêm giới hạn mặc định 12 thẻ thử và 120 giây; CLI cho phép điều chỉnh bằng
`--max-deploy-attempts` và `--max-deploy-seconds`. Khi đạt giới hạn, báo cáo giữ danh sách
còn thiếu để kiểm tra tiếp.

Để thử trực tiếp trên AVD đang hiển thị màn Chiến dịch:

```bash
bun run test:campaign -- emulator-5554 --dry-run
bun run test:campaign -- emulator-5554
```

Nếu đã chọn đủ số quân của form và chỉ cần tiếp tục xếp đội hình, dùng
`gametool campaign-arrange --serial emulator-5554`. Lệnh này bỏ qua quét thẻ, thu hồi và
triển khai, rồi tự mở Tự Động Chiến Đấu khi xác minh đội hình xong.

`--dry-run` chỉ in ứng viên và thời gian quét. Lệnh chạy thật click hết ứng viên đủ chắc
trong từng lượt, chụp ngay sau click rồi đọc lại tới khi số triển khai giảm đúng hoặc hết
thời gian chờ; nếu còn ứng viên
thì quét lại với cùng runtime đã nạp. Kết quả và ảnh trước/sau nằm ở
`output/campaign_e2e/`. Tiến độ và thời gian từng bước hiện ngay trên terminal qua stderr;
JSON kết quả cuối cùng vẫn nằm ở stdout để có thể chuyển tiếp sang file hoặc công cụ khác.
Sau khi hết ứng viên thu hồi đủ chắc chắn, lệnh chạy thật tiếp tục thêm Tatari còn thiếu
và ghi `deployed`, `missing`, `deployment_attempts` trong JSON.
Mỗi ô quét có `reason` (`empty_slot`, `low_score`, `ambiguous_match`, `recommended` hoặc
`recall_candidate`) cùng ứng viên và điểm khớp. Khi không có ứng viên chắc chắn, không đọc
được mã màn hoặc số triển khai sai sau click, tool lưu `diagnosis_*.json` và ảnh cùng tên
trong đúng thư mục log Chiến dịch. File ghi điểm của ba mốc trang chủ, mẫu mã màn, từng ký tự
số triển khai và lý do giữ lại từng ô Tatari.

Đội hình được chuẩn hóa thành `CampaignFormation` với lưới 5 × 5 và đường dẫn ảnh Tatari
cục bộ. `CampaignFormationResolver` thử các nguồn theo thứ tự: bản JSON đóng gói trước,
sau đó trang Critter Formations nếu màn không có trong bản lưu hoặc nguồn trước gặp lỗi.
Nguồn mới chỉ cần triển khai `get(chapter, stage)` trả về `CampaignFormation | None` rồi
thêm vào resolver. Lỗi từng nguồn được giữ trong kết quả tra cứu để hiển thị trong log.

Để nhập mã màn và xem object đội hình được đề xuất, chạy:

```bash
bun run campaign:positions -- 35-35
bun run campaign:positions -- 35-35 --json
bun run campaign:positions
```

Nếu bỏ mã màn, script sẽ hỏi trên terminal. Mặc định script in bản xem trước dạng mảng
Python gồm các dict `element`, `families`, `placements`. Runtime Python gọi trực tiếp
`get_campaign_deployment_groups()` để nhận tuple các `CampaignElementGroup`, không cần
đọc hoặc parse đầu ra terminal. `--json` chỉ dùng khi muốn truyền kết quả cho tiến trình khác.
Vị trí dùng tọa độ `hàng-cột`, tính từ góc trên trái, bắt đầu từ `1-1`. Kết quả chia theo
**hệ → family → Tatari/vị trí**;
mỗi hệ xuất hiện một lần để có thể chọn bộ lọc hệ, xử lý hết nhóm rồi chuyển sang hệ khác.
Thứ tự hệ và family theo lần xuất hiện đầu tiên trên bàn. Bản JSON có thêm bậc, đường dẫn
ảnh và nguồn dữ liệu để các bước tự động hóa tiếp theo sử dụng. Script đọc dữ liệu đội
hình tham khảo theo mã màn; nó chưa nhận diện từng Tatari đã triển khai từ ảnh chụp màn
hình.

```python
from gametool.campaign_formations import get_campaign_deployment_groups
from gametool.desktop import resource_root

groups = get_campaign_deployment_groups("35-35", resource_root() / "assets")
for group in groups:
    for family in group.families:
        for placement in family.placements:
            print(group.element, family.family, placement.tatari.name, placement.row, placement.column)
```

Ảnh Tatari nằm trong `assets/tatari/`, với tên, bậc và đường dẫn tương đối trong
`manifest.json`. Runtime có thể tra cứu bằng `TatariCatalog`:

```python
from gametool.desktop import resource_root
from gametool.tatari_assets import TatariCatalog

catalog = TatariCatalog(resource_root() / "assets")
reference = catalog.get("Ashlarva", 2)  # Firecoil, bậc 2
same_name = catalog.find_name("Firecoil")
all_images = catalog.entries
```

`reference.image_path` là đường dẫn tuyệt đối đến PNG để nạp bằng OpenCV khi xây dựng bộ
nhận diện. `get()` trả về `None` nếu nhánh hoặc bậc không có trong manifest.
`reference.element` lấy từ `assets/tatari/elements.json`, nhận một trong năm giá trị
`fire`, `water`, `grass`, `rock`, `lightning`. Bảng tĩnh bao phủ 70 dòng tiến hóa và 260 ảnh;
tra cứu theo tên hoặc nhánh/bậc là tra cứu trong bộ nhớ sau khi nạp catalog. Hai dòng
Bonobean và Wattail có đủ ảnh T1–T4 trong thư mục asset. Metadata hệ chỉ dùng sau khi đã
nhận diện được Tatari, chưa tự nhận diện Tatari từ màn hình.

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

Khi chạy Câu Cá, `events.jsonl` trong thư mục output của module ghi nguồn ảnh hiện tại,
lý do WGC chuyển sang ADB, thời gian lấy frame và việc frame sau click là ảnh mới hay cũ.
Khi phiên tạm dừng hoặc lỗi, `errors.jsonl` trỏ đến `traces/trace_*/trace.json` và tối đa
8 ảnh gần nhất. Trace ghi điểm khớp, ngưỡng và lý do từng detector không nhận diện được;
riêng Câu Cá còn có trạng thái thanh tiến độ, nút kết quả và bộ dự đoán thời điểm click.
Tab desktop dùng `%LOCALAPPDATA%\GameTool\fishing\output`; lệnh test dùng
`output/fishing_e2e/` trên Mac hoặc `output/fishing_ldplayer_e2e/` trên Windows.

Có thể chép nguyên thư mục trace từ Windows sang Mac rồi chạy lại phần nhận diện trên
các ảnh đã lưu bằng cùng phiên bản `config/fishing.yaml` và `assets/fishing/`:

```bash
uv run gametool diagnose-trace --config config/fishing.yaml --assets assets \
  --trace /duong/dan/toi/trace_... > output/fishing_e2e/replay.json
```

Lệnh này phát lại **nhận diện trên từng ảnh** để so điểm và lý do; thử click thật và tốc
độ lấy ảnh vẫn cần chạy trên Windows.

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
trong `errors.jsonl`. Thư mục GUI của bốn module lần lượt là `output`,
`cozy_farm/output`, `fishing/output` và `campaign/output` dưới thư mục dữ liệu GameTool. Nút chung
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

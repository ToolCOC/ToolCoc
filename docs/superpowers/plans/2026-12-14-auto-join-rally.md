# Auto Join Tổng Tấn Công Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal** — Thêm phiên Auto Join Tổng Tấn Công cho một LDPlayer trên Windows, từ chat Liên Minh đến khi xác nhận tham gia và quay lại chờ.

**Architecture** — Bộ nhận diện xử lý ảnh chuẩn hóa của ToolCoc. Bộ điều khiển quyết định theo màn hình và kết quả thao tác. Worker nối hai phần với WGC, input đã xác minh, Start/Stop và trạng thái trên desktop.

**Tech Stack** — Python, OpenCV, WGC, PostMessage, ADB dự phòng, Tkinter, pytest và gói Windows onedir hiện có.

**Spec** — [Auto Join Tổng Tấn Công trên WGC](../specs/2026-12-14-auto-join-rally-design.md)

## Global Constraints

- Bản đầu chạy trên Windows với một phiên LDPlayer theo cơ chế chọn cửa sổ hiện có. Người dùng vào Săn Vàng rồi Start. Tool xác nhận bản đồ qua nút **Liên Minh** và tự bấm biểu tượng **Mở chat**. Chat Liên Minh đã mở sẵn thì bắt đầu theo dõi ngay.
- Khi chờ chat, dò nút **Tham gia** xanh trong vùng thẻ. Luồng độc lập kiểm tra chữ **Xác nhận** trên nền xanh, không phụ thuộc tiêu đề popup hay bước hiện tại. Dùng tài nguyên đã chuẩn bị từ gói mẫu và kiểm chứng trên ảnh WGC của ToolCoc.
- Một cú Join cho mỗi lượt xử lý ứng viên, chờ xác nhận tối đa **2,5 giây**. Điều hướng tối đa **3 lần bấm**, cách nhau ít nhất **2,5 giây** và xác định lại nút trên ảnh mới. Ngưỡng chờ mất ảnh hoặc mất nhận diện là **15 giây** liên tục.
- Riêng **Mở chat**, chờ **3 giây** xác nhận sau mỗi cú bấm và chỉ được thử lại **2 lần** sau lần đầu. Dùng cùng quy tắc ở lúc Start và lúc trở về bản đồ.
- Một lượt mở danh sách cuộn tối đa **8 lần**. Khi quay lại chat, cùng nút giữ nguyên có thời hạn hoãn tối đa **90 giây**.
- Dùng tọa độ ảnh chuẩn hóa mặc định của ToolCoc **540 × 960**. Dùng chung hợp đồng `Frame`, `FrameSource` và `InputController`. Không đổi kích thước chuẩn cho module khác.
- Không stage hoặc commit. Chỉ triển khai quét ngược theo giờ ở đợt sau. Bản đầu lưu được giờ xác nhận gần nhất, không thêm OCR giờ, cuộn lịch sử hay nhận diện mũi tên nhảy về cuối chat.

## Review Focus

| Ca kiểm thử trọng tâm | Tác vụ |
|---|---|
| Chat có nhiều nút xanh gây nhiễu, thẻ xám và popup phủ lên nhưng vẫn thấy nút rally phía sau | 1 |
| Start ở bản đồ, chat mở trễ hoặc không mở sau 3 cú bấm | 1, 2 |
| Nút xanh ở thẻ **4/4** và rally khác cùng tọa độ **1/4**. Chỉ bỏ qua thẻ đầy, kể cả sau 90 giây nếu nó vẫn đầy | 1, 2 |
| Ảnh trễ sau click, bản đồ xuất hiện thoáng qua, cùng nút chat hiện lại và có nút mới bên cạnh | 2 |
| Rally mất chỗ giữa hai ảnh, thẻ đổi vị trí và phản hồi của rally khác lọt vào vùng cũ | 2 |
| Danh sách nảy ở cuối, đồng hồ thay đổi, hoặc vẫn cuộn được sau lượt thứ tám | 3 |
| Đổi nguồn WGC sang ADB giữa lúc chờ và lúc tap, hoặc Stop khi còn thao tác chờ | 4 |

## Bản đồ tệp

| Tệp | Trách nhiệm |
|---|---|
| `assets/common/`, `assets/rally/` và `tests/fixtures/rally/` | Nút dùng chung ở `common`. Tiêu đề danh sách và dấu hiệu nút Liên Minh của bản đồ ở `rally`. Fixtures lưu ít khung nhất để chứng minh trạng thái hoặc chuyển màn. [Nguồn từng mẫu](../../../assets/rally/README.md). |
| `src/gametool/rally_vision.py` | Nhận diện màn hình, nút, kết quả và vùng nội dung dùng để xác nhận cuộn. |
| `src/gametool/rally.py` | Luồng tại runtime, lập lịch thao tác, xác minh kết quả, cuộn và sự kiện phiên. |
| `src/gametool/gui.py` | Mục Tổng Tấn Công, preflight, ghép nguồn và input, hiển thị trạng thái và vòng đời worker. |
| `tests/test_rally_vision.py`, `tests/test_rally.py`, `tests/test_rally_gui.py` | Kiểm tra ảnh, luồng bằng thời gian giả và tích hợp desktop. |

## Tác vụ 1 — Xác minh màn hình thật và xây nhận diện

**Interfaces**

- `RallyVision(asset_dir: Path)`
- `RallyVision.screen(frame: Frame) -> RallyScreen`, với các trạng thái `chat`, `detail`, `list`, `map`, `unknown`. Luồng **Xác nhận** xử lý trước bước phân loại này.
- `RallyVision.chat_ready(frame: Frame) -> bool` kiểm tra dấu hiệu chat.
- `RallyVision.confirm_point(frame: Frame) -> Point | None` dò mẫu chữ **Xác nhận** và nền xanh trong vùng game. Hàm này dùng được ngay cả khi chưa phân loại được màn hình.
- `RallyVision.joins(frame: Frame, screen: RallyScreen) -> tuple[RallyTarget, ...]`. `RallyTarget` chứa `point: Point`, `bounds: Rect`, `anchor: bytes` để đối chiếu vùng cục bộ và `slots: tuple[int, int] | None` cho số người và sức chứa đọc được. Kết quả sắp từ trên xuống dưới. Trong chat chỉ tạo ứng viên từ nút xanh hợp lệ. Khi không chắc chắn cặp số nằm trên cùng thẻ hoặc không đọc được cả hai số hợp lệ, để `slots=None`.
- `RallyVision.result(frame: Frame, screen: RallyScreen, target: RallyTarget) -> RallyOutcome`, với `joined`, `unavailable`, `still_available`, `unknown`. Dấu hiệu đầy hoặc hết hạn phân biệt để ghi log khi hình ảnh xác nhận trực tiếp.
- `RallyVision.nav_point(frame: Frame, action: RallyNavigation) -> Point | None`, với `back`, `close_list`, `open_chat`. `RallyVision.list_signature(frame: Frame) -> bytes | None` lấy dấu hiệu bố cục bỏ qua vùng đồng hồ và trạng thái nút.

- [ ] **Thu ảnh WGC tối thiểu cho từng hành vi.** Ghi ảnh trước và sau cú bấm ở chat khi có một rally và khi có nhiều rally. Ghi chi tiết, danh sách nếu mở được, dấu hiệu tham gia trên đúng thẻ, thẻ xám, popup hoàn tất/hủy, bản đồ, nút gửi xanh và một ảnh danh sách trước/sau cuộn. Ghi nút đầy/hết hạn nếu bắt được. Ưu tiên ảnh của đúng LDPlayer, thu ở cấu hình ToolCoc hỗ trợ. Dùng hai ảnh người dùng đưa làm chứng cứ cho thẻ hết hạn và hướng mở rộng.
- [ ] **Ghi lại kết luận từ ảnh trước khi chốt template.** Nếu chưa xác minh được cách mở danh sách, core vẫn nhận nhánh dựa trên trạng thái game và có thể test bằng ảnh/quan sát giả có nhãn. Chưa tuyên bố quét nhiều rally trong nghiệm thu thật. Nếu thiếu ảnh xác nhận Join, ứng viên đó trả về `unknown` và bộ đếm không tăng.
- [ ] **Viết các test ảnh.** `test_chat_only_returns_green_join_in_card_area` trả về đúng các nút Join trong vùng thẻ và loại nút gửi, thẻ xám, nút bị cắt. `test_chat_overlay_blocks_background_join` loại ứng viên phía sau popup. `test_result_is_verified_on_the_same_rally` xác nhận đúng vùng/đối tượng, trả về `unknown` khi chỉ rally khác thay đổi. `test_timers_do_not_change_list_signature` giữ dấu hiệu bố cục khi chỉ vùng đếm ngược đổi.
- [ ] **Thêm test mẫu dùng chung.** `test_common_join_template_matches_all_three_views` nhận ra nút trong chat, danh sách và chi tiết với tỷ lệ theo từng màn hình. `test_green_confirm_matches_without_popup_title` tìm đúng điểm bấm trên popup chưa phân loại, loại **Chấp Nhận**, **Tham gia** và nút **Xác nhận** đã xám.
- [ ] **Thêm test nhận diện bản đồ.** `test_gold_hunt_map_requires_alliance_button_and_targets_chat_icon` dùng ảnh `photo_2026-12-14_13-42-30.jpg` làm tham chiếu. Dùng `rally/map_alliance_label.png` trong vùng thanh nút dưới bên phải để phân loại `map`, rồi dùng `common/btn_open_chat.png` để trả về điểm bấm phía trên. Kiểm tra ảnh chỉ có icon chat nhưng thiếu dấu hiệu bản đồ không đủ để chọn điểm bấm. Ảnh thiếu icon chat dù đã nhận diện bản đồ trả về `None`.
- [ ] **Thêm test bộ đếm slot.** Dùng khung `photo_2026-12-14_13-18-40.jpg` làm căn cứ và lưu phần ảnh cần thiết vào `tests/fixtures/rally/`. `test_chat_reads_full_slots_on_green_join` đọc `(4, 4)` của thẻ xanh đầu tiên. `test_slots_stay_attached_to_the_right_button` không gán `1/4` của thẻ khác cùng tọa độ mục tiêu cho nút xanh phía trên. `test_unreadable_slots_are_unknown` giữ `None` khi vùng số bị cắt hoặc không chắc chắn. Chỉ dùng nhận dạng ký tự trong vùng nhỏ cạnh ứng viên đã phát hiện, không chạy OCR toàn chat.
- [ ] **Chạy test đỏ.** `rtk uv run --extra dev pytest -q tests/test_rally_vision.py`. Xác nhận thất bại vì detector chưa có hoặc chưa trả đúng kết quả.
- [ ] **Hiện thực detector.** Dùng vùng tìm độc lập theo màn hình, lọc HSV rồi đối chiếu một mẫu `common/btn_join.png` ở tỷ lệ đã hiệu chỉnh trên ảnh 540 × 960. Dò **Xác nhận** bằng `common/btn_confirm.png` và kiểm tra nền xanh. Dùng `common/btn_open_chat.png`, `btn_send_chat.png`, `btn_back.png` và `btn_close.png` theo đúng chức năng. Giữ xử lý nút chat nhẹ, lấy dấu hiệu cục bộ khi có ứng viên. Với chi tiết và danh sách, nhận trạng thái sau Join theo ảnh ref. Đối chiếu cùng rally qua vùng ổn định quanh mục, loại phần nút thay đổi. Trả về `unknown` khi vùng che, thẻ đổi hoặc kết quả có thể thuộc mục khác.
- [ ] **Chạy test xanh.** Chạy lại lệnh trên. Xem ảnh mẫu bị loại và các trường hợp rìa khung trước khi bàn giao cho tác vụ luồng.

## Tác vụ 2 — Vòng chờ chat, điều hướng và kết quả Join

**Interfaces**

- `RallyRunner(source: FrameSource, controller: InputController, vision: RallyVision, *, stop: Event, emit: Callable[[RallyEvent], None], monotonic: Callable[[], float], wall_time: Callable[[], datetime])`.
- `RallyRunner.run() -> None` chạy một phiên, phát các sự kiện `state`, `joined`, `skipped`, `unconfirmed`, `paused`, `stopped`. `RallyEvent` chứa số rally đã xác nhận và giờ tham gia thành công gần nhất khi có. Worker sở hữu vòng đời nguồn ảnh.

- [ ] **Viết các test luồng với ảnh/đồng hồ giả.** `test_idle_chat_only_checks_join_region` xác nhận không gọi nhận diện đầy đủ khi chat còn hợp lệ và không tap khi không thấy nút. `test_open_chat_card_waits_for_post_action_frame` bỏ ảnh trước click dù chỉ số mới hơn, bỏ qua bản đồ thoáng qua rồi vào đúng chi tiết. `test_detail_join_increments_once_and_reopens_chat` ghi giờ xác nhận, tăng một lần rồi back và mở chat. `test_join_loss_or_unrelated_change_is_not_success` không tăng và không bấm Join lần hai khi đầy, hết hạn hoặc thẻ khác đổi. `test_nav_retries_three_times_from_fresh_targets` xác nhận đủ ba lần có khoảng chờ và dừng khi mục đã biến mất. `test_same_chat_button_waits_but_new_button_is_eligible` xác nhận thay đổi cục bộ có thể chạy ngay, nút giữ nguyên được thử lại sau 90 giây và trạng thái hoãn có thể giữ nhiều nút cùng lúc. `test_popup_interrupts_pending_action` xác nhận popup rồi nhận diện lại, không phát lại cú Join đang chờ.
- [ ] **Thêm test chống lặp với rally đầy.** `test_full_green_target_never_tapped_and_next_target_is_processed` giữ nguyên nút xanh **4/4** qua nhiều ảnh và qua mốc **90 giây**, xác nhận không bấm thẻ đầy và vẫn bấm thẻ sau còn chỗ. `test_full_target_can_be_reconsidered_when_slot_opens` đọc lại **3/4** trên cùng thẻ trước khi cho phép bấm. `test_unconfirmed_join_does_not_retry_unchanged_target_when_returning_to_chat` giữ cùng dấu hiệu rally qua nhiều lần về chat và mốc 90 giây, xác nhận không gửi Join lần hai khi chỉ đồng hồ đổi.
- [ ] **Thêm test mở chat khi Start.** `test_start_on_map_waits_three_seconds_and_retries_at_most_twice` với đồng hồ giả xác nhận bấm tại mốc **0, 3, 6 giây** và tạm dừng khi hết mốc **9 giây** nếu chat không hiện. `test_open_chat_stops_retry_when_delayed_chat_appears` cho chat hiện ở giây thứ hai và xác nhận chỉ có một lần bấm. `test_open_chat_relocates_icon_and_revalidates_map_before_retry` xác nhận điểm bấm lấy lại từ ảnh mới, ngừng bấm khi dấu hiệu bản đồ mất. `test_start_in_chat_skips_open_chat_action` xác nhận vào vòng chờ ngay nếu chat đã mở. Dùng cùng chính sách khi quay lại từ chi tiết và danh sách.
- [ ] **Chạy test đỏ.** `rtk uv run --extra dev pytest -q tests/test_rally.py`.
- [ ] **Hiện thực state và thời hạn.** Ghi ảnh gốc, vị trí mục, dấu hiệu vùng mục và thời điểm hoàn tất gửi input. Xác nhận phản hồi từ ảnh có timestamp sau mốc đó và thứ tự tiến lên. Lấy hai quan sát phù hợp liên tiếp làm dấu hiệu ổn định ban đầu. Chờ tối đa 2,5 giây để xác nhận Join, tách khỏi thời hạn thử lại điều hướng. Nếu không nhận diện hoặc thiếu ảnh hợp lệ liên tục 15 giây, phát `paused`.
- [ ] **Nối bước mở chat.** Khi màn hình ổn định là `map` và không còn chờ điều hướng mở thẻ, dùng `nav_point(frame, "open_chat")` trên ảnh đã xác nhận bản đồ. Chờ tối đa 3 giây để chat hiện. Mỗi lần thử lại cần ảnh mới cùng bản đồ và icon chat được định vị lại. Sau hai lần thử lại và hết thời gian chờ của lần cuối, phát `paused` với lý do **Không mở được chat Liên Minh**. Nếu chat xuất hiện ở bất kỳ thời điểm nào, hủy lần bấm chưa gửi. Nếu ra màn hình khác, nhận diện lại theo luồng chung.
- [ ] **Thực hiện chống lặp cục bộ.** Chỉ giữ các ứng viên đã mở trên chat trong phiên. Khoá theo dấu hiệu ảnh quanh nút và vị trí tương ứng, loại mục đã hết hạn. Kiểm tra các ứng viên xanh đang thấy để nút ở trên đang hoãn không chặn nút ở dưới.
- [ ] **Thêm luồng xác nhận độc lập.** Gọi `confirm_point` trên ảnh mới trước khi điều phối bước theo màn hình, dùng cùng quyền gửi input với luồng Join. Tạm ngưng bước chính khi tìm thấy nút, bấm đúng vị trí và chờ ảnh mới. Nếu nút còn y nguyên, áp dụng giới hạn thử lại điều hướng. Sau khi nút biến mất hoặc đổi trạng thái, nhận diện lại màn hình. Giữ thông tin cú Join đã gửi để kiểm tra nếu còn hạn. Hết hạn hoặc mất dấu thì phát `unconfirmed` đúng một lần. Test `test_unknown_dialog_confirm_gets_priority` chứng minh popup lạ có nút xanh được xử lý trước bước chính. Test `test_persistent_confirm_button_has_bounded_retries` chứng minh nút giữ nguyên không bị bấm vô hạn.
- [ ] **Loại rally đầy trước khi gửi thao tác.** Nếu số chỗ đọc đáng tin cậy thì chỉ chọn ứng viên có số người nhỏ hơn sức chứa. Lặp lại kiểm tra trên ảnh mới trước cú bấm điều hướng lại hoặc Join. Kiểm tra mọi ứng viên trên phần đang xem để mục đầu đã đầy không chặn mục sau. Với rally từng có kết quả chưa xác nhận, giữ dấu hiệu cục bộ trong phiên để loại mục giữ nguyên qua lần quay lại chat hoặc mở lại danh sách. Chỉ mở lại khi thấy slot trống sau trạng thái đầy hoặc thấy một rally khác. Dấu hiệu dùng để so phải bỏ qua timer, chỉ dùng vị trí để hỗ trợ đối chiếu. Tách hoãn 90 giây của lượt mở hợp lệ khỏi trạng thái đầy hoặc chưa xác nhận.
- [ ] **Chạy test xanh.** Chạy lại `rtk uv run --extra dev pytest -q tests/test_rally.py`. Kiểm tra dãy danh sách ở tác vụ tiếp theo.

## Tác vụ 3 — Quét danh sách và xác định cuối lượt

**Interfaces**

- Mở rộng `RallyRunner.run()` xử lý `list` qua `RallyVision.joins`, `RallyVision.list_signature` và `InputController.swipe`. Sự kiện thoát danh sách phân biệt cuối danh sách, chạm giới hạn và không xác minh được cuộn.

- [ ] **Viết test danh sách.** `test_list_relocates_targets_after_each_join` dùng điểm mới khi các hàng dịch chuyển. `test_list_unconfirmed_does_not_block_next_rally` loại mục chưa xác nhận trong lượt xử lý và vẫn bấm mục bên dưới. `test_list_swipe_waits_for_settle_before_checking_end` bỏ ảnh trước chuyển động, xử lý nảy lại và đọc tiếp khi bố cục đã đổi. `test_list_closes_after_processing_viewport_from_eighth_swipe` xử lý mục mới ở lượt tám, xác nhận tổng đúng tám lần cuộn và báo lý do giới hạn. `test_list_ambiguous_swipe_rechecks_only_once` cho phép cuộn kiểm tra một lần và báo chưa xác nhận nếu vẫn thiếu dấu hiệu. `test_list_repeated_pages_do_not_count_new_joins` không bấm lại một mục đã xử lý mà đối chiếu được khi xuất hiện ở hai vùng xem kế tiếp.
- [ ] **Chạy test đỏ.** `rtk uv run --extra dev pytest -q tests/test_rally.py`.
- [ ] **Hiện thực vòng danh sách.** Lấy danh sách ứng viên mới sau mỗi cú Join. Khi không còn ứng viên hợp lệ, chờ nội dung tải hoặc ổn định rồi cuộn tại dải an toàn xác định từ ảnh thật. So bố cục trước cuộn với hai quan sát ổn định sau cuộn. Chờ tối đa 2,5 giây mỗi lần để phân biệt khung đầu còn đứng yên, chuyển động và nảy lại. Nếu chưa đủ căn cứ, chỉ kiểm tra thêm một lần trong giới hạn tám lượt, sau đó báo chưa xác nhận cuộn. Luôn xử lý vùng vừa lộ trước khi áp giới hạn cho cú cuộn kế tiếp. Đóng danh sách qua cùng luồng thử lại điều hướng của tác vụ 2.
- [ ] **Chạy test xanh.** `rtk uv run --extra dev pytest -q tests/test_rally.py tests/test_rally_vision.py`.

## Tác vụ 4 — Tích hợp desktop và kiểm soát nguồn ảnh/input

**Interfaces**

- Thêm `start_rally(self) -> None` và `run_rally_worker(self) -> None` trong lớp GUI hiện tại. Dùng Stop chung, preflight, queue sự kiện và quy tắc chỉ một worker. Đặt log phiên dưới `data_root() / "rally/output"`.

- [ ] **Viết test tích hợp.** `test_rally_start_and_stop_use_existing_worker_lifecycle` xác nhận không start chồng module, Stop ngừng thao tác và giải phóng nguồn. `test_rally_reobserves_when_capture_or_viewport_changes` đổi nguồn sau quan sát và xác nhận không gửi thao tác cũ vào nguồn mới. `test_rally_fallback_does_not_replay_pending_join` giữ nguyên một lần bấm và có thể xác nhận từ ảnh ADB cùng LDPlayer. `test_rally_gui_count_comes_from_verified_joins` chỉ tăng qua sự kiện `joined`, reset khi Start phiên mới và hiển thị lý do tạm dừng. `test_rally_unsupported_platform_reports_windows_requirement` giữ nguyên các module khác.
- [ ] **Chạy test đỏ.** `rtk uv run --extra dev pytest -q tests/test_rally_gui.py`.
- [ ] **Ghép runtime.** Dùng `discover_ldplayer`, `PinnedViewport`, `WgcSource`, `PostMessageInput` và `AdbFrameSource`/`AdbInput` như worker hiện có. Kiểm tra backend và viewport ngay trước khi gửi input. Khi đường input khác với đường phù hợp cho ảnh đã quan sát, bỏ quyết định và đọc lại từ nguồn khớp. Lưu ý `WindowOrAdbInput` hiện chuyển theo `window_valid`, còn `WgcSource` có thể trả ảnh ADB khi WGC timeout mà viewport vẫn hợp lệ. Không giả định hai giá trị này luôn đồng nghĩa. Giải quyết quy tắc ghép ảnh và input ở adapter của phiên rally, tránh đổi hành vi module khác.
- [ ] **Nối UI và log.** Hiển thị mục **Săn vàng** trong danh sách module. Đặt badge **Mới** có nền tương phản ở góc trên bên phải của ô **Săn vàng**, ở cả trạng thái đang chọn và chưa chọn. Trong mục, hiển thị trạng thái chờ chat, đang mở, đang tham gia, đang quét danh sách và lý do dừng. Đưa sự kiện từ worker qua queue. Ghi backend, chuyển màn, lý do Join/skip hoặc retry, bộ đếm sau xác nhận. Lỗi ảnh hoặc timeout chỉ lưu các khung tối thiểu quanh thao tác nếu cần chẩn đoán. Không ghi mỗi ảnh lúc chờ.
- [ ] **Chạy test xanh.** `rtk uv run --extra dev pytest -q tests/test_rally_gui.py tests/test_rally.py tests/test_windows.py`.

## Tác vụ 5 — Nghiệm thu và kiểm tra gói Windows

- [ ] **Rà soát tài nguyên khi đóng gói.** `scripts/GameTool.spec` đã chép thư mục `assets`. Dùng `resource_root()` để mở `assets/common/` và `assets/rally/` ở bản dev và onedir, rồi kiểm tra chạy được từ thư mục làm việc khác.
- [ ] **Kiểm tra nhãn module.** Mở GUI ở kích thước cửa sổ mặc định, xác nhận mục có đúng chữ **Săn vàng**. Badge **Mới** nằm trong góc trên bên phải của ô, đọc được khi đang chọn module khác và không che nhãn hay cản thao tác chọn.
- [ ] **Kiểm tra Windows/LDPlayer.** Chạy thử Start từ bản đồ và từ chat mở sẵn, mở chat trễ, chat không có thẻ xanh, một rally, nhiều rally nếu game mở danh sách, thẻ xám hoặc đổi trạng thái trong lúc bấm, popup hoàn tất/hủy, cuộn hết danh sách, mất viewport và Stop khi đang chờ. Với mỗi ca ghi màn hình trước/sau, số cú bấm và số lần Join đã xác nhận. Mọi nhánh thiếu bằng chứng thực tế phải ghi rõ trong kết quả nghiệm thu.
- [ ] **Xác nhận phạm vi.** Đọc giờ để cuộn lịch sử, điều kiện kích hoạt quét ngược và nút nhảy về tin mới nhất nằm trong spec mở rộng. Plan này chỉ lưu giờ tham gia thành công và chạy trên chat đang hiển thị.
- [ ] **Chạy kiểm tra repo.** `rtk bun run test`, `rtk bun run lint`, `rtk bun run typecheck`. Chỉ ghi đạt khi cả ba lệnh trả mã 0. Dùng `rtk git status --short` và `rtk git diff` để bàn giao thay đổi chưa commit.

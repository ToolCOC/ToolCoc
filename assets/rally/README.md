# Mẫu nhận diện Tổng Tấn Công

Các ảnh có tên PNG ở cột nguồn lấy từ thư mục `ttc/assets/templates` của gói TongTanCong do người dùng cung cấp và giữ nguyên kích thước. Mẫu nút **Liên Minh** cắt từ ảnh bản đồ. Bước hiện thực detector sẽ kiểm tra tỷ lệ và vùng dò trên ảnh WGC chuẩn hóa của ToolCoc.

| Asset ToolCoc | Ảnh nguồn | Nội dung |
|---|---|---|
| `assets/common/btn_join.png` | `join_chat.png` | Nút **Tham gia**, một mẫu cho chat, danh sách và chi tiết. |
| `assets/common/btn_confirm.png` | `screen_result.png` | Nút **Xác nhận** xanh cho luồng độc lập. |
| `assets/common/btn_open_chat.png` | `screen_map.png` | Nút **Mở chat** trên bản đồ. |
| `assets/common/btn_send_chat.png` | `screen_chat.png` | Nút **Gửi** dùng làm dấu hiệu đang ở chat. |
| `assets/common/btn_back.png` | `screen_detail.png` | Nút **Quay lại**. |
| `assets/rally/list_header.png` | `screen_list.png` | Tiêu đề **Tổng Tấn Công** đặc trưng cho danh sách. |
| `assets/rally/map_alliance_label.png` | `photo_2026-12-14_13-42-30.jpg` | Chữ **Liên Minh** trên nút dưới cùng bên phải, dùng để xác nhận bản đồ Săn Vàng. |
| `assets/rally/slot_people.png` | `photo_2026-12-14_13-18-40.jpg` | Biểu tượng số người, dùng làm mốc đọc hai số ngay bên phải. |
| `assets/rally/full_slots_label.png` | `photo_2026-12-14_13-18-40.jpg` | Mẫu chữ số và dấu gạch chéo từ **4/4**. Bộ đọc tách từng ký tự và tính theo sức chứa đọc được. |
| `assets/rally/already_joined_label.png` | `photo_2026-12-14_13-18-40.jpg` | Chữ **Đã tham gia**, dùng để xác minh kết quả trên đúng rally. |
| `assets/rally/pending_approval_label.png` | `tests/fixtures/rally/detail_pending_approval.png` | Chữ **Chờ chấp thuận** trên màn chi tiết sau khi game nhận lượt tham gia. |
| `assets/rally/map_best_achievement_label.png` | `tests/fixtures/rally/map_tile_details.jpg` | Chữ **Thành tích tốt nhất** để nhận diện bảng chi tiết ô đất trước khi tìm nút **X**. |

Nút **Close X** dùng `assets/common/btn_close.png` và mask có sẵn trong ToolCoc. Close X chỉ dùng để đóng màn hình đã biết.

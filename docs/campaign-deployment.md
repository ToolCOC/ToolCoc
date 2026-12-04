# Nhận diện và kiểm tra triển khai Chiến dịch

## Quy tắc chọn thẻ

Đội hình mẫu xác định **family** và ô (hàng, cột). Chọn một Tatari có cùng family trong túi;
tier và tên tiến hóa cụ thể không cần trùng mẫu. Ví dụ Armorjaw T3 và Maskfry T1 đều thuộc
family Maskfry. Một thẻ của family Snowcub, như Polarpaw, không được dùng thay cho family đó.

Chỉ chấp nhận nhãn thẻ khi hình ảnh có đủ bằng chứng. Phép so khớp phần dưới sprite là đường
dự phòng cho thẻ bị che mặt; family đó vẫn phải nằm trong các ứng viên mạnh nhất và đạt điểm
tối thiểu khi so toàn chân dung. Nếu ảnh toàn chân dung không đủ ủng hộ, bỏ qua thẻ và tiếp
tục tìm thay vì đoán family. Khi thay đổi quy tắc nhận diện, đổi phiên bản cache để loại
nhãn đã học từ bộ nhận diện cũ.

## Quy tắc xác nhận kéo

Sau mỗi lượt kéo, số **Đã triển khai** phải tăng đúng một **và** ô mới xuất hiện trên bàn 5 × 5
phải trùng ô mẫu. Chỉ số lượng tăng chưa chứng minh Tatari đã vào đúng ô. Nếu ảnh chưa cho phép
xác định ô, lấy thêm một khung hình để xác nhận; nếu vẫn không xác định được, dừng và ghi lỗi
`slot unverified`. Nếu ô quan sát được khác ô mẫu, dừng với lỗi `wrong slot`, lưu ô mong đợi,
ô quan sát được, số lượng và các lần kéo. Không đánh dấu thẻ đã triển khai hoặc ghi cache khi
chưa xác nhận. Khi đã có một Tatari mà huy hiệu chưa đủ rõ để phân loại camera, dùng tọa độ
lưới trung gian thay vì mặc định lưới phóng to.

Để tìm ô mới, trước tiên dùng ngưỡng huy hiệu mạnh như trước. Nếu có nhiều ô mạnh cùng thay
đổi, kết quả vẫn là chưa xác định vì bàn có thể đang dịch chuyển. Chỉ khi không có ô mạnh nào,
chấp nhận một huy hiệu yếu hơn nếu nó mới xuất hiện, tăng rõ so với ảnh trước và là ứng viên
duy nhất. Cách này giữ được lượt kéo đúng khi màu huy hiệu biến đổi theo hiệu ứng hình ảnh.
Khi camera đổi tỉ lệ sau lượt kéo, ô lân cận và các ô đã có Tatari có thể sáng giả, làm phép
so huy hiệu không xác định được ô mới. Lúc đó nhận diện nhân vật tại **ô đích**: chỉ xác nhận
nếu ứng viên tốt nhất có điểm và khoảng cách với ứng viên thứ hai đủ cao, đồng thời đúng
family của thẻ vừa kéo. Nếu nhận diện mạnh nhưng sai family, từ chối lượt kéo ngay cả khi ô
trông đúng. Nếu vẫn không đủ bằng chứng, dừng và ghi chẩn đoán; không đoán theo bộ đếm.

## Sự cố 32-55 ngày 2026-12-04

Ở các khung hình `tests/fixtures/campaign_32-55_before_wrong_slot.jpg` và
`tests/fixtures/campaign_32-55_after_wrong_slot.jpg`, thẻ Polarpaw (family Snowcub) bị nhận
nhầm là Maskfry do phần dưới sprite cho điểm cao giả. Tool kéo thẻ này cho ô mẫu Armorjaw
(3, 1), nhưng Tatari xuất hiện ở (2, 1). Bộ đếm tăng từ 1/15 lên 2/15 nên phiên bản cũ đã
coi lượt kéo thành công. Lượt sau muốn đặt Clawzor ở (2, 1) và gặp ô đã bị chiếm.

Bài kiểm tra hồi quy dùng đúng cặp khung hình này để chặn nhầm family và xác nhận ô mới là
(2, 1), cùng bài kiểm tra riêng cho trường hợp bộ đếm tăng nhưng ô mới sai hoặc không rõ.
Lần chạy tiếp theo tại cùng màn cho thấy Tideon đã ở đúng ô (4, 3) và bộ đếm tăng 0/15→1/15,
nhưng ảnh PNG sau kéo chỉ có 37 pixel huy hiệu, dưới ngưỡng cũ 50. Cặp
`campaign_32-55_low_badge_before.jpg` và `campaign_32-55_low_badge_after.png` giữ lại ca này;
test yêu cầu nhận đúng (4, 3) mà vẫn từ chối ca nhiều ô đổi do bàn tự sắp lại.
Ở lượt sau nữa, Clawzor vào đúng ô (2, 1) và bộ đếm tăng 2/15→3/15, nhưng camera đổi tỉ lệ;
huy hiệu ở (2, 2) và các ô cũ tạo ứng viên giả. Cặp `campaign_32-55_clawzor_before.jpg` và
`campaign_32-55_clawzor_after.jpg` kiểm tra đường nhận diện nhân vật tại ô đích, trong khi
cặp Polarpaw cũ bảo đảm cùng đường đó không chấp nhận sai family.
Chạy `bun run test`, `bun run lint`, và `bun run typecheck` trước khi phát hành thay đổi
nhận diện hay kéo đội hình.

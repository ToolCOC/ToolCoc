# Auto Join Tổng Tấn Công trên WGC

## Phạm vi bản đầu

Thêm mục **Săn vàng** vào danh sách tính năng của ToolCoc trên Windows. Đặt badge **Mới** có nền tương phản ở góc trên bên phải của ô **Săn vàng** để người dùng thấy ngay trong danh sách, kể cả khi chưa mở mục. Trong mục **Săn vàng**, người dùng có thể bật Auto Join Tổng Tấn Công.

Người dùng vào bản đồ Săn Vàng trong game rồi bấm **Start** trên ToolCoc. Tool tự mở chat Liên Minh nếu đang ở bản đồ. Nếu chat Liên Minh đã mở, tool bắt đầu chờ nút Join. WGC là nguồn ảnh chính. Tool dùng luồng điều khiển cửa sổ và ADB dự phòng hiện có cho cùng một phiên LDPlayer đã chọn. Bộ đếm tham gia thuộc phiên Auto hiện tại.

### Bước đầu · Xác nhận bản đồ và mở chat

Dò chữ **Liên Minh** trên nút ở góc dưới bên phải để xác nhận bản đồ Săn Vàng. Sau đó dò và bấm biểu tượng bong bóng **Mở chat** phía trên nút Liên Minh. Nếu chat chưa hiện sau **3 giây**, dùng ảnh mới xác nhận vẫn ở bản đồ và định vị lại nút chat trước khi bấm lại. Tối đa **2 lần thử lại** sau cú bấm đầu. Sau lần cuối, vẫn chờ đủ 3 giây để game phản hồi trước khi tạm dừng và báo **Không mở được chat Liên Minh**. Khi chat xuất hiện, dừng retry ngay. Khi quay về bản đồ sau một lượt rally, dùng lại quy tắc mở chat này.

Khi chờ ở chat, chỉ dò nút **Tham gia** màu xanh trong phần có thể chứa thẻ. Dùng màu để lọc ứng viên, rồi đối chiếu mẫu nút. Loại ô nhập, nút gửi và thanh thông báo khỏi vùng dò. Nút xám, thẻ hết hạn và nội dung tin nhắn tự bị loại. Vòng chờ không đọc giờ chat, tên người gửi hoặc nội dung từng thẻ. Kiểm tra nhẹ dấu hiệu vẫn ở chat và dấu hiệu popup để quay về nhận diện màn hình khi cần.

Nút xanh là ứng viên để kiểm tra. Chỉ với từng nút xanh tìm được, đọc cả số người và sức chứa ngay trên nút nếu có thể gắn vùng đó với đúng thẻ. Ví dụ thẻ **Cồn Cát (10, 6)** hiển thị **4/4** mà nút vẫn xanh. Cùng quy tắc áp dụng khi sức chứa là **8**, **12**, **30** hoặc số khác. Nếu đọc chắc chắn số người đã bằng hoặc vượt số chỗ, bỏ qua ngay rồi xét nút xanh tiếp theo. Nếu không đọc rõ số chỗ, giữ giới hạn thử của luồng bên dưới. Khi sắp bấm Join ở chi tiết hoặc danh sách, áp dụng lại quy tắc này nếu màn hình có bộ đếm slot.

```mermaid
flowchart TD
    Start["Vào Săn Vàng → Start"] --> Entry{"Đang ở đâu?"}
    Entry -->|Bản đồ có nút Liên Minh| OpenChat["Bấm biểu tượng Mở chat"]
    Entry -->|Đã ở chat Liên Minh| Chat
    Entry -->|Chưa nhận diện được| WaitEntry["Chờ ảnh mới"]
    WaitEntry -->|Còn thời gian| Entry
    WaitEntry -->|Quá hạn| Pause
    OpenChat -->|Chat đã hiện| Chat
    OpenChat -->|Sau 3 giây vẫn ở bản đồ| ChatRetry["Thử lại tối đa 2 lần"]
    ChatRetry -->|Chat đã hiện| Chat
    ChatRetry -->|Hết lượt thử| Pause
    Chat{"Có nút Tham gia xanh chưa bị bỏ qua?"}
    Chat -->|Chưa| Frame["Chờ ảnh WGC mới"] --> Chat
    Chat -->|Có| Slots{"Đọc rõ rally đã đầy?"}
    Slots -->|Có| Skip["Bỏ qua nút này và xét nút tiếp theo"] --> Chat
    Slots -->|Không| Open["Bấm thẻ rồi chờ màn hình phản hồi"]
    Open --> Screen{"Game mở màn hình nào?"}
    Screen -->|Chi tiết| One["Nếu còn nút xanh, bấm Join và xác minh kết quả"]
    One --> Back["Về bản đồ"] --> Entry
    Screen -->|Danh sách| List{"Còn rally khả dụng trong phần đang xem?"}
    List -->|Có| Join["Bấm một rally → xác minh → đọc lại danh sách"] --> List
    List -->|Không và còn lượt cuộn| Scroll["Cuộn xuống và chờ danh sách ổn định"]
    Scroll -->|Có mục mới, kể cả lần cuộn thứ 8| List
    Scroll -->|Cuối danh sách hoặc không xác minh được cuộn| Back
    List -->|Không và đã đủ 8 lượt cuộn| Back
    Screen -->|Không đổi| Retry["Kiểm tra lại nút rồi thử điều hướng có giới hạn"]
    Retry -->|Có phản hồi| Screen
    Retry -->|Nút không còn| Chat
    Retry -->|Hết lượt thử| Pause["Tạm dừng và báo lý do"]
```

### Kết quả sau khi tham gia

| Game hiển thị | Hành vi |
|---|---|
| **Đang chờ** hoặc **Đã tham gia** trên đúng rally đang xử lý | Tăng bộ đếm đúng một lần và lưu giờ xác nhận gần nhất trong phiên. Ở chi tiết thì về bản đồ và mở lại chat. Ở danh sách thì tiếp tục rally kế tiếp. |
| **Đầy**, **Đã hết hạn**, hoặc nút mất khả dụng trong khi vẫn xác định được đúng rally | Bỏ qua. Chỉ báo lý do cụ thể khi có dấu hiệu đã được xác minh trong game. |
| Nút vẫn xanh, phản hồi bị che, hoặc thẻ dịch chuyển và không còn xác định được kết quả | Khi quá hạn, ghi **Chưa xác nhận**. Kết thúc lượt ở chi tiết. Ở danh sách, tạm bỏ qua mục đó và xử lý mục khác. |

### Luồng xác nhận độc lập

Khi Auto đang chạy, kiểm tra **Xác nhận** trên ảnh mới trước khi xử lý bước theo màn hình. Nếu chữ khớp mẫu và nền nút xanh, bấm vào chính vị trí vừa dò. Quy tắc áp dụng cho mọi popup trong vùng game, kể cả khi chưa nhận diện được màn hình hoặc tiêu đề popup. Chỉ dùng mẫu chữ **Xác nhận**. Nút xanh có chữ khác không thuộc luồng này.

Luồng dùng cùng quyền gửi input với Join và điều hướng, mỗi lần chỉ một cú bấm. Chờ ảnh mới để xem nút đã biến mất hoặc đổi trạng thái. Nếu cùng nút vẫn giữ nguyên thì thử lại theo giới hạn điều hướng, sau đó tạm dừng nếu vẫn kẹt. Khi xác nhận xong, nhận diện lại màn hình. Nếu có cú Join đang chờ kết quả, giữ ứng viên để đối chiếu trong thời hạn còn lại. Bấm **Xác nhận** không cộng số rally đã tham gia.

Các mẫu nút dùng chung nằm trong `assets/common/`. Dùng một mẫu **Tham gia** cho chat, danh sách và chi tiết, với tỷ lệ theo màn hình. Mẫu **Close X** và mask vẫn dùng cho thao tác đóng màn hình đã biết. Các mẫu đặc trưng ở `assets/rally/` gồm tiêu đề danh sách và nút **Liên Minh** dùng để xác nhận bản đồ Săn Vàng.

Mỗi lượt xử lý chỉ gửi một cú Join và chờ xác nhận tối đa **2,5 giây**. Điều hướng mở thẻ, đóng danh sách hoặc xác nhận popup được thử tối đa **3 lần bấm**, cách nhau ít nhất **2,5 giây** khi màn hình chưa phản hồi. Riêng **Mở chat** dùng mốc **3 giây** ở bước đầu. Mỗi lần thử lại phải định vị lại nút trên ảnh mới. Bản đồ lóe lên khi mở thẻ vẫn thuộc quá trình chuyển màn hình, nên chưa mở chat lại ngay.

### Chống lặp và xử lý mất ảnh

- Mỗi lần chỉ theo dõi một thao tác đang chờ phản hồi. Dùng ảnh được chụp sau thao tác và màn hình hoặc vùng nút đã ổn định để quyết định bước kế tiếp. Sau khi cuộn, so sánh vị trí phần nội dung ổn định của các mục và bỏ qua bộ đếm thay đổi. Mỗi lượt mở danh sách cuộn tối đa **8 lần** và vẫn xử lý các mục vừa lộ ra ở lượt cuối. Nếu danh sách giữ nguyên mà chưa rõ là đã tới cuối hay thao tác bị bỏ qua, có thể cuộn kiểm tra lại một lần trong giới hạn. Ghi **Chưa xác nhận cuộn** khi vẫn thiếu căn cứ.
- Khi mở lại chat sau một lượt có phản hồi hợp lệ, nếu cùng nút vẫn hiện y nguyên thì hoãn mở lại thẻ đó tối đa **90 giây**. Mốc này chỉ áp dụng cho lượt mở lại thông thường. Rally vẫn đầy hoặc từng bấm Join nhưng chưa xác nhận được kết quả chỉ được xét lại khi slot mở hoặc dấu hiệu cục bộ cho thấy đây là rally khác. Nút vẫn xanh, đồng hồ chạy và chuyển qua lại giữa các màn hình không mở lại quyền thử. Những ứng viên khác vẫn được xét ngay. Bản đầu không quét lịch sử chat.
- Khi mất ảnh hoặc vùng game thay đổi, chờ ảnh mới đã xác minh đúng phiên và vùng game trước khi bấm. Khi chuyển sang ADB dự phòng, định vị lại từ ảnh mới. Không gửi lại một cú Join chỉ vì nguồn ảnh đã đổi.
- Nếu thiếu ảnh hợp lệ hoặc chưa nhận diện được màn hình liên tục **15 giây**, tạm dừng và hiển thị lý do. Người dùng có thể về bản đồ Săn Vàng hoặc mở chat Liên Minh rồi Start lại. Stop hủy thao tác chưa gửi và đóng nguồn ảnh.

### Cần xác minh trong game

- Ghi lại khi bấm một thẻ mà đồng thời có nhiều rally. Nếu game chỉ mở chi tiết, nhánh danh sách chỉ được dùng khi có cách mở danh sách thật sự được ghi nhận. Quy tắc 90 giây không đảm bảo bao phủ rally đã trôi.
- Xác minh dấu hiệu **Đang chờ**, **Đã tham gia**, **Đầy**, **Đã hết hạn** ở từng màn hình. Ảnh hiện có cho thấy nút xanh **4/4** trên chat, thẻ **Đã tham gia**, thẻ **Đã hết hạn**, mốc giờ chat và nút nhảy về tin mới nhất. Vẫn cần ảnh trước và sau một cú Join để xác minh tín hiệu tăng bộ đếm.
- Xác minh vùng nút và thao tác cuộn trong ảnh WGC của LDPlayer ở cấu hình ToolCoc hiện hỗ trợ. Các ngưỡng 2,5 giây, 15 giây, 90 giây và 8 lượt cuộn là giá trị khởi điểm để kiểm tra khi chạy thật.

## Mở rộng sau bản đầu · Quét ngược chat theo giờ

Khi tin nhắn mới đẩy thẻ rally ra khỏi vùng hiển thị, cho phép tool kiểm tra các tin nhắn gần đây mà nó có thể đã bỏ lỡ. Thời hạn rally dùng trong thiết kế là **5 phút**.

1. Lấy thời điểm tham gia thành công gần nhất làm mốc. Nếu phiên hiện tại chưa tham gia thành công lần nào, lấy thời điểm bật Auto. Trừ 5 phút để xác định giới hạn quét ngược của lượt này.
2. Từ phần chat mới nhất, cuộn từng đoạn lên trên để đọc các mốc giờ và tìm thẻ còn nút **Tham gia**. Mốc giờ có thể đứng giữa các nhóm tin nhắn. Tiếp tục tới khi đã kiểm tra đoạn chạm mốc giới hạn hoặc đã hết lịch sử. Nếu không tìm được thẻ khả dụng trong khoảng đó, kết thúc lượt.
3. Nếu tìm thấy thẻ khả dụng, dùng luồng tham gia hiện có. Kiểm tra trạng thái thẻ tại thời điểm bấm vì rally có thể đã hết hạn trong lúc cuộn.
4. Khi kết thúc lượt, nếu nút mũi tên kép ở góc dưới bên phải khung chat đang hiện, dùng nút đó để nhảy về tin nhắn mới nhất. Nếu đã ở cuối chat, tiếp tục theo dõi tại chỗ.

```mermaid
flowchart TD
    A["Đang ở tin mới nhất"] --> B["Tính mốc giới hạn quét ngược"]
    B --> C["Cuộn lên và kiểm tra đoạn chat vừa thấy"]
    C --> D{"Có thẻ còn nút Tham gia?"}
    D -->|Có| E["Dùng flow tham gia hiện có"]
    D -->|Chưa| F{"Đã tới mốc giới hạn hoặc đầu lịch sử?"}
    F -->|Chưa| C
    F -->|Rồi| G["Nhảy về tin mới nhất khi nút mũi tên hiện"]
    E --> G
    G --> A
```

Ảnh tham chiếu cho thấy các mốc giờ `12:27`, `12:32` nằm giữa các cụm chat, thẻ xám ghi **Đã hết hạn**, và nút mũi tên kép màu tím phía trên ô nhập chat khi đang xem tin cũ.

Khi lập plan bản đầu, chỉ ghi nhận đây là phần mở rộng. Đọc giờ chat, kích hoạt lượt quét ngược, chống cuộn lặp khi thiếu mốc giờ và nhảy về tin mới nhất sẽ được thiết kế và triển khai ở một đợt riêng.

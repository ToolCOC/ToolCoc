<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->

## Kiểm tra trước khi hoàn tất

Trước khi báo một task đã hoàn tất, AI agent phải chạy tại máy làm việc và đạt tất cả lệnh sau:

```bash
rtk bun run test
rtk bun run lint
rtk bun run typecheck
```

Chỉ báo "done" khi mọi lệnh trả về mã 0. Nếu môi trường không chạy được một lệnh, nêu rõ lệnh và lý do; không được báo kiểm tra đã pass. GitHub Actions build không chạy hoặc cài các gói chỉ phục vụ kiểm thử.

## Debug bằng log khung hình

Khi điều tra lỗi từ chuỗi ảnh, xác định thao tác và thời điểm lỗi từ event trước. Chỉ mở các khung ngay trước, trong và sau thao tác đó nếu chúng giúp phân biệt nguyên nhân. Chỉ mở rộng khoảng xem khi bằng chứng còn thiếu; không mặc định quét hoặc chạy nhận dạng trên toàn bộ khung hình. Nêu rõ những khung đã dùng để kết luận.

## Sửa lỗi tận gốc

Khi được yêu cầu sửa lỗi, truy nguyên từ triệu chứng đến nguyên nhân gốc và sửa ở tầng sở hữu quy tắc đó. Xem xét các trường hợp khác đi qua cùng luồng, kể cả chuyển trạng thái, thử lại và dữ liệu cũ; chọn giải pháp xử lý chung dù cần refactor. Không vá riêng cho một ảnh, một màn hoặc một giá trị nếu cùng nguyên nhân còn có thể gây lỗi ở trường hợp khác. Thêm kiểm thử hồi quy cho nguyên nhân và các nhánh liên quan trước khi báo hoàn tất.

Khi người dùng chỉ yêu cầu chẩn đoán, nêu lý do và bằng chứng; không tự sửa mã cho lỗi đó.

Khi có ảnh chụp gây lỗi, lưu các khung liên quan tối thiểu vào `tests/fixtures` và tạo kiểm thử với kết quả mong muốn để lần sửa sau không làm lỗi tái phát. Nếu người dùng chưa yêu cầu sửa lỗi, đánh dấu bài kiểm thử lỗi đã biết bằng `xfail(strict=True)` và bỏ dấu này khi sửa; không viết kiểm thử xác nhận hành vi sai hiện tại là đúng. Không đưa cả chuỗi khung hình vào repository khi chỉ vài khung quanh thao tác đủ tái hiện lỗi.

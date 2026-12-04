# Thiết kế: Hiểu lệnh tự nhiên cho TurtleBot 4

## Mục tiêu và phạm vi

Mở rộng luồng giọng nói và nhập văn bản hiện có để hiểu các cách diễn đạt tự nhiên bằng Gemini. Phạm vi là điều hướng và giao hàng của TurtleBot 4; không điều khiển tay gắp, vật thể, UR3 hay thêm hành động robot mới.

## Phương án

Đã chọn Gemini trả về ý định có cấu trúc, sau đó bộ điều phối hiện có quyết định các bước. Phương án Gemini tạo danh sách hành động trực tiếp linh hoạt hơn nhưng dễ tạo sai thứ tự xác nhận và điều hướng; không dùng ở phiên bản này. Bộ phân tích theo mẫu hiện có được giữ làm dự phòng khi dịch vụ phân tích không khả dụng.

## Luồng xử lý

Micro → Gemini phiên âm → văn bản; hoặc người dùng nhập văn bản → bộ hiểu lệnh Gemini → JSON → validator → `VoiceCommand` → `RuntimeController` / bộ điều phối hiện có → Nav2. Cả hai đầu vào dùng cùng một pipeline. Một tác vụ giao hàng vẫn phải tuân thủ FSM hiện tại, xác nhận cử chỉ và vùng home đã cấu hình.

Gemini nhận câu lệnh cùng danh sách vùng và alias hợp lệ; không nhận quyền gọi Nav2. Chỉ cho phép intent `GO_TO`, `FROM_TO`, `DELIVER`; schema giới hạn `intent`, `source_id`, `destination_id` và trạng thái không rõ/thiếu thông tin. Giá trị vùng phải khớp ID thực trong semantic map, không chấp nhận tọa độ, skill hay trường lạ từ mô hình. `GO_TO` yêu cầu đích và không có nguồn; `FROM_TO` yêu cầu cả nguồn và đích; `DELIVER` yêu cầu đích và có thể không có nguồn khi câu yêu cầu giao từ vị trí hiện tại. JSON lỗi, vùng không tồn tại, đa nghĩa, thiếu thông tin, nhiều điểm hoặc hành động không được hỗ trợ phải bị từ chối, hiển thị lỗi rõ ràng và không gửi goal. Chỉ thị nhúng trong câu nói không được thay đổi schema hay danh sách hành động cho phép.

Khi dịch vụ Gemini phân tích không khả dụng hoặc hết thời gian, thử bộ phân tích cũ; chỉ thực thi nếu bộ cũ phân tích đầy đủ và hợp lệ. Không dùng fallback để biến đầu ra JSON sai, mơ hồ hoặc vùng không tồn tại thành lệnh khác. UI báo khi dùng fallback hoặc khi người dùng cần nói/nhập lại; phiên bản đầu không tự giả định vùng còn thiếu. Trước khi thực thi kết quả Gemini, UI hiển thị ý định, nguồn và đích đã hiểu và yêu cầu người dùng xác nhận hoặc hủy; ID hợp lệ không chứng minh mô hình đã hiểu đúng. Lệnh theo bộ phân tích cũ giữ hành vi hiện tại.

## Tích hợp và kiểm thử

Tách Gemini intent client và validator khỏi ROS để có thể giả lập; cấu hình model và timeout riêng với phiên âm, không lưu API key trong repo. Công việc gọi mạng chạy ngoài UI thread và ngoài operation mà `close_admission()` phải chờ đồng bộ; shutdown/cancel đóng admission, chờ có giới hạn và vô hiệu hóa kết quả đến muộn trước xác nhận hay gửi goal. Giữ hợp đồng listener, các lệnh cũ, thông báo lỗi và hành vi giao hàng hiện tại.

Test tự động không cần mạng: nhiều cách diễn đạt, ba intent và alias; JSON sai, skill/trường lạ, vùng lạ, thiếu/đa nghĩa; Gemini lỗi/timeout và fallback; không gửi goal khi validator từ chối; chặn kết quả muộn khi shutdown; luồng UI và regression delivery. Kiểm thử Gemini live, microphone, camera và Gazebo được ghi riêng là chưa nghiệm thu cho tới khi chạy thực tế.

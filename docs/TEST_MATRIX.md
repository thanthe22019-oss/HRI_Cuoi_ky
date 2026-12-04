# Ma trận kiểm thử

Chạy lại bộ test theo [README](../README.md). Kết quả test tự động phản ánh logic và các adapter giả lập; không thay cho kiểm thử webcam, Gemini live, Gazebo hoặc robot thật.

| Nhóm | Kịch bản | Trạng thái |
|---|---|---|
| Tự động | Parser, validator, FSM, bridge, UI offscreen, Nav2 adapter | Chạy lại trên commit hiện tại để ghi kết quả |
| Bản đồ | A/B/C/home có polygon và goal hợp lệ | Cần xác minh bằng `validate_regions` và Map Editor trên môi trường demo |
| Giọng nói | Micro → transcript → Gemini hiểu lệnh → hộp xác nhận | Cần ghi nhận bằng key và micro đang dùng |
| Cử chỉ | Nhận đúng THUMB_UP, OPEN_PALM, CLOSED_FIST; đo nhận nhầm | Cần ghi nhận với webcam và ánh sáng thực tế |
| Giao hàng | A → xác nhận → B → xác nhận → home | Cần video/log phiên chạy |
| Pause/hủy | OPEN_PALM, THUMB_UP, CLOSED_FIST trong chặng đi lấy/giao | Cần video/log phiên chạy |
| Ngoại lệ | Vùng lạ, từ chối xác nhận, timeout | Cần ghi nhận không gửi goal ngoài ý muốn |

Kịch bản, câu lệnh và cột ghi kết quả nằm tại [KICH_BAN_KIEM_THU.md](KICH_BAN_KIEM_THU.md).

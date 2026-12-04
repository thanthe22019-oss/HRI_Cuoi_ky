# Tiến trình Gemini intent

- Worktree: `.worktrees/gemini-intent`, branch `feature/gemini-intent`, base `d50b60c`.
- Thiết kế: `docs/superpowers/specs/2026-12-04-gemini-intent-design.md`.
- Kế hoạch: `docs/superpowers/plans/2026-12-04-gemini-intent.md`.
- Baseline trước thay đổi: 402 passed, 12 skipped.
- Đã triển khai Gemini client, validator, fallback có giới hạn, xác nhận UI, chặn kết quả muộn và xử lý hủy. Review bổ sung kiểm tra key JSON trùng và giới hạn một yêu cầu đang chạy.
- Full suite sau sửa review: 424 passed, 12 skipped, 2 warnings. ROS colcon build: 1 package finished.
- Gemini API live, microphone, camera, Gazebo/Nav2 và vùng home thực tế vẫn chưa được kiểm thử hoặc nghiệm thu.
- Sửa tranh chấp executor: gesture bridge dùng executor riêng; thêm test vòng đời executor và câu fallback “Hãy di chuyển từ A sang B”. Full suite 426 passed, 12 skipped; ROS build thành công. Cần kiểm thử lại goal thật trên Gazebo, vì spin đồng thời trong sandbox không có DDS mạng và chưa chứng minh action ROS end-to-end.
- Xác nhận cho cả fallback và Gemini; trạng thái riêng hiển thị nhóm lỗi dịch vụ đã lọc bí mật. Full suite 434 passed, 12 skipped. Chưa kiểm thử Gemini live/GUI sau thay đổi này.
- Ngày 2026-12-04: `gemini-2.5-flash` trả HTTP 404 với key được thử; `gemini-flash-lite-latest` trả JSON hợp lệ và phân tích đúng ba câu người dùng cung cấp (A/B). Đổi model phân tích; full suite 434 passed, 12 skipped. Chưa kiểm thử lại UI/Gazebo sau đổi model; khả dụng model phụ thuộc tài khoản và thời điểm.
- Thêm cửa sổ chẩn đoán gesture tùy chọn `gesture_show_window:=true` để xem nhãn gốc/score và nhãn sau lọc; không đổi ngưỡng hoặc điều khiển. Full suite 437 passed, 12 skipped; chưa thử webcam/GUI thực tế, chờ người dùng cung cấp quan sát Open_Palm.
- Người dùng quan sát Open_Palm cao nhất khoảng 0.60. Cấu hình thử `open_palm_threshold: 0.55`, giữ debounce 0.3 s, không đổi ngưỡng cử chỉ khác; cần test webcam để đo độ ổn định và nhận nhầm trước khi nghiệm thu.
- Main có bản thiết kế staged và kế hoạch untracked; bản đầy đủ đang ở worktree này.

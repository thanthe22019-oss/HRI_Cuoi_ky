# Hướng dẫn demo

Thực hiện theo [kịch bản kiểm thử](KICH_BAN_KIEM_THU.md), bắt đầu bằng kiểm tra vùng, Nav2 và webcam. Các lệnh build, cấu hình API và launch nằm trong [README](../README.md).

Trình tự demo đề xuất:

1. Cho thấy Map Editor có các vùng A, B, C và `home`; chạy `validate_regions`.
2. Mở Gazebo/RViz, undock, đặt 2D Pose Estimate và chờ Nav2 sẵn sàng.
3. Mở cửa sổ chẩn đoán gesture và kiểm tra `THUMB_UP`, `OPEN_PALM`, `CLOSED_FIST` khi robot đứng yên.
4. Nói hoặc nhập lệnh giao hàng A → B, xem và chấp nhận hộp xác nhận.
5. Xác nhận lấy hàng và giao hàng bằng hai lần `THUMB_UP` riêng biệt; quan sát robot về home.
6. Với nhiệm vụ mới, thử `OPEN_PALM`/`THUMB_UP` tạm dừng/tiếp tục và `CLOSED_FIST` hủy trong chặng đi lấy hoặc giao.
7. Thử vùng không tồn tại và chọn No ở hộp xác nhận; kiểm tra không có goal mới.

Kiểm tra giao tiếp ROS trong terminal khác:

```bash
source /opt/ros/humble/setup.bash
ros2 topic echo /detected_gesture
```

Để xem nguồn xuất lệnh vận tốc, dùng `ros2 topic info /cmd_vel --verbose`. Không chạy thêm node điều khiển cử chỉ cũ song song. Chỉ đánh dấu đạt khi đã quan sát thực tế; không ghi API key vào video/log. `OPEN_PALM` không phải dừng khẩn phần cứng.

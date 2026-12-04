# Kịch bản kiểm thử TurtleBot 4 giao hàng đa phương thức

Kịch bản áp dụng cho mô phỏng TurtleBot 4, Nav2, webcam máy tính và Gemini.
Chỉ đánh dấu **ĐẠT** sau khi trực tiếp quan sát; không suy ra kết quả webcam,
Gemini hay Gazebo từ test tự động. `OPEN_PALM` là tạm dừng phần mềm, không
phải nút dừng khẩn cấp. Chuẩn bị khả năng dừng mô phỏng trong khi thử.

## 1. Chuẩn bị

Mở terminal tại thư mục gốc của repository đã clone và chạy các lệnh bên dưới
từ thư mục đó. Trước khi bắt đầu, build và thiết lập môi trường theo README.

- Đóng các phiên launch trùng lặp; chỉ chạy một simulation và một node dùng webcam.
- Đảm bảo bản đồ và vùng trong `config/regions.yaml` phù hợp môi trường; `home`
  phải tồn tại và có goal hợp lệ. Chạy:

  ```bash
  source /opt/ros/humble/setup.bash
  source install/setup.bash
  ros2 run tb4_voice_control validate_regions config/regions.yaml
  ```

- Nếu chưa cài môi trường: `./scripts/setup_speech_venv.sh` và
  `./scripts/setup_gesture_venv.sh` (cần Internet).
- Ngưỡng OPEN_PALM thử nghiệm là 0.55; thời gian giữ 0.3 giây. Chờ xác nhận
  pickup/dropoff tối đa 30 giây theo `config/delivery.yaml`.

## 2. Khởi động

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
read -rsp 'Gemini API key: ' GEMINI_API_KEY
echo
export GEMINI_API_KEY
ros2 launch tb4_voice_control voice_navigation.launch.py \
  start_nav2:=true start_voice_ui:=true start_gesture:=true \
  gesture_show_window:=true gesture_camera_index:=0 \
  gesture_model_path:="$PWD/.gesture-model/gesture_recognizer.task"
```

Nếu Gazebo/Nav2 đã chạy riêng, thay `start_nav2:=true` bằng `start_nav2:=false`.
Chờ robot sẵn sàng, undock nếu còn dock, đặt `2D Pose Estimate` trên RViz và
chờ localization/Nav2 active. Không mở thêm node gesture để tránh chiếm webcam.

Trong terminal khác:

```bash
source /opt/ros/humble/setup.bash
ros2 topic echo /detected_gesture
```

## 3. Quan sát camera, không gửi lệnh robot

Cho lần lượt tay ra khỏi khung hình, giơ ngón cái, xòe bàn tay và nắm tay.
Giữ mỗi cử chỉ đủ ổn định; đưa tay ra khỏi khung hình giữa các lần thử.
Kiểm tra preview và topic thể hiện `THUMB_UP`, `OPEN_PALM`, `CLOSED_FIST`
đúng với cử chỉ. Topic có thể chỉ phát một sự kiện khi giữ tay, không phát
liên tục. Ghi lại điểm confidence và số lần nhận đúng/nhầm; không đánh giá
ngưỡng 0.55 ổn định chỉ từ một lần. `source_healthy: false` là lỗi nguồn,
không phải xác nhận.

## 4. Kiểm thử theo kịch bản

| ID | Thao tác | Kết quả mong đợi | Kết quả thực tế |
|---|---|---|---|
| T1 | Nhập `Đi đến khu vực B`, chọn No ở hộp xác nhận. | Robot không nhận goal. | CHƯA THỬ |
| T2 | Nhập lại, chọn Yes. | Robot đến đúng B. | CHƯA THỬ |
| T3 | Nói `Robot ơi, đi đến khu vực A giúp mình`. | Transcript, ý định và đích đúng; xác nhận rồi robot đến A. Ghi nguồn phân tích Gemini hay dự phòng. | CHƯA THỬ |
| T4 | Nhập `Đi đến khu vực Z`. | Báo lỗi; không gửi goal. | CHƯA THỬ |
| T5 | Giao hàng từ A đến B. | Xác nhận lệnh → robot đến A → THUMB_UP → đến B → đưa tay ra → THUMB_UP lần nữa → về home. | CHƯA THỬ |
| T6 | Nhiệm vụ mới; khi đang đi đến A hoặc B, xòe OPEN_PALM. | UI báo tạm dừng; robot dừng chặng. Đưa tay ra rồi THUMB_UP: tiếp tục chặng. | CHƯA THỬ |
| T7 | Nhiệm vụ mới; khi đang đi đến A hoặc B, nắm CLOSED_FIST. | Nhiệm vụ bị hủy; sau khi Nav2 xử lý hủy, robot được yêu cầu về home. | CHƯA THỬ |
| T8 | Nhiệm vụ mới; đến điểm chờ, không xác nhận quá 30 giây. | Nhiệm vụ hết thời gian và yêu cầu về home. | CHƯA THỬ |
| T9 | Thử OPEN_PALM, THUMB_UP, CLOSED_FIST và không có tay nhiều lần khi robot đứng yên. | Ghi nhận đúng/nhầm và độ trễ; không có cử chỉ giả. | CHƯA THỬ |

Không dùng OPEN_PALM hay CLOSED_FIST như cơ chế dừng khẩn; đặc biệt chưa
nghiệm thu hành vi hai cử chỉ trong chặng RETURN_HOME. Khi thu thập bằng chứng,
ghi transcript, trạng thái UI, topic gesture, vị trí robot và thời gian. Không
ghi hoặc chia sẻ API key. Model Gemini có thể thay đổi khả dụng theo tài khoản.

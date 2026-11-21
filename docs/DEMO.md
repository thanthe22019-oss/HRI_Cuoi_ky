# Checklist demo multimodal delivery

Checklist này phân biệt setup có thể kiểm tra tự động với bằng chứng cần Map
Editor, camera, Nav2/Gazebo hoặc robot. Chỉ đánh dấu PASS khi quan sát và lưu
bằng chứng tương ứng.

## Setup operator

1. Build package theo README; source `/opt/ros/humble/setup.bash` rồi
   `install/setup.bash` trong mọi terminal dùng ROS.
2. Tạo riêng hai môi trường: `./scripts/setup_speech_venv.sh` và
   `./scripts/setup_gesture_venv.sh`. Không cài dependency perception vào Python
   hệ thống ROS. Chuẩn bị key Gemini trong shell nếu demo voice; không lưu key.
3. Mở Map Editor: `ros2 run tb4_voice_control map_editor config/regions.yaml`.
   Tạo/sửa polygon và goal trên occupancy map thật. Vẽ `home` đúng vị trí home
   vật lý/simulation, kiểm tra polygon không chồng lấn và goal nằm trên ô
   free-space, lưu file. Chạy
   `ros2 run tb4_voice_control validate_regions config/regions.yaml`; chỉ tiếp
   tục nếu exit code 0. Không suy đoán tọa độ home. Map home thật hiện
   **MANUAL PENDING**.
4. Khởi chạy TurtleBot 4 Gazebo/Nav2 qua launch chính, hoặc đặt
   `start_nav2:=false` nếu stack đã chạy. Chờ mô phỏng, undock robot và trong
   RViz chọn **2D Pose Estimate** tại pose hiện tại. Chờ AMCL có pose và
   `bt_navigator` active trước khi gửi lệnh.
5. Chạy Voice UI và bật gesture tùy chọn:

   ```bash
   ros2 launch tb4_voice_control voice_navigation.launch.py \
     start_gesture:=true gesture_camera_index:=0 \
     gesture_model_path:=.gesture-model/gesture_recognizer.task
   ```

   `start_gesture` mặc định false. Dùng camera index tương ứng thiết bị thực;
   `gesture_config` mặc định là `config/gesture.yaml`. Recognizer chỉ publish
   `/detected_gesture`. Không chạy `robot_behavior_node` hay
   `emotion_controller_node`; các node đó điều khiển `/cmd_vel` trực tiếp.
   Kiểm tra publisher bằng `ros2 topic info /cmd_vel --verbose` và
   `ros2 topic info /detected_gesture --verbose`.

## Kịch bản

- Nhập “Giao hàng từ khu vực A đến khu vực B”, xác nhận điều hướng pickup,
  chờ một lần `THUMB_UP`, sau đó Nav2 đi dropoff.
- Nhập điểm đến đơn, xác nhận chỉ chờ một lần `THUMB_UP` rồi về home.
- Nhập vùng không tồn tại; xác nhận UI báo lỗi và không phát goal mới.
- Khi đang chạy, dùng `OPEN_PALM` để pause/resume theo UI; dùng
  `CLOSED_FIST` để hủy và yêu cầu Nav2 quay về home nếu home hợp lệ.
- Ngắt camera hoặc che camera; xác nhận nguồn gesture unhealthy không được xem
  là xác nhận hợp lệ.
- Nếu có vật cản trong Gazebo, quan sát Nav2 replanning.

Chỉ thử cử chỉ sau khi xác nhận trên topic rằng recognizer còn sống và UI nhận
được event; luôn giữ khả năng dừng qua Nav2/operator. `OPEN_PALM` là pause
workflow, không phải emergency stop phần cứng.

## Bằng chứng cần lưu

- screenshot Map Editor sau save/reload và `validate_regions` exit 0;
- terminal/ảnh Nav2 thể hiện pose AMCL và các route;
- log/topic evidence cho gesture events và publisher `/cmd_vel`;
- video có voice, pickup/dropoff/home, pause/resume, cancel, unknown-region và
  camera-loss nếu các kịch bản đã thực sự chạy;
- ghi nhận lỗi và cấu hình camera/Gazebo; không chứa API key hoặc audio riêng tư.

Tại thời điểm cập nhật, chưa có GUI/operator session, camera hay Nav2/Gazebo
acceptance evidence trong phiên này. Map home, validation thủ công, gesture
camera, publisher inspection, route video và hardware acceptance đều
**PENDING**. Không thay các trạng thái trong `TEST_MATRIX.md` nếu evidence chưa
được bổ sung.

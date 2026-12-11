# TurtleBot 4 — giao hàng bằng giọng nói và cử chỉ

Dự án mô phỏng robot TurtleBot 4 nhận lệnh tiếng Việt, xác định khu vực trên bản đồ và điều hướng bằng Nav2. Người dùng có thể xác nhận lấy/giao hàng, tạm dừng hoặc yêu cầu hủy nhiệm vụ bằng cử chỉ tay qua webcam. Mã ROS package trong repository có tên `tb4_voice_control`.

## Chức năng

- Chỉnh vùng bản đồ thủ công bằng Map Editor; mỗi vùng có tên, alias, đa giác và goal.
- Nhấn giữ để nói: Gemini chuyển âm thanh thành chữ, sau đó một model Gemini phân tích ý định và khu vực. Bộ phân tích theo mẫu là phương án dự phòng khi dịch vụ hiểu lệnh không khả dụng.
- Hiển thị câu lệnh đã hiểu và yêu cầu người dùng xác nhận trước khi gửi goal.
- Điều hướng đến một vùng, đi từ vùng A đến B hoặc giao hàng: lấy → giao → về `home`.
- Webcam/MediaPipe phát sự kiện `THUMB_UP`, `OPEN_PALM`, `CLOSED_FIST`; Nav2 là thành phần điều hướng robot.

## Điều kiện tiên quyết

- Ubuntu 22.04 và kho APT ROS 2 Humble đã được cấu hình; script dưới đây có thể cài ROS 2 Desktop, `colcon`, TurtleBot 4 Simulator và Nav2 từ kho đó.
- Python 3.10 cùng PyQt5, OpenCV, NumPy, Pillow và PyYAML tương thích ROS.
- Microphone, webcam và màn hình khi thử trực tiếp; kết nối Internet và Google Gemini API key có quota và quyền dùng model được cấu hình.
- Các script thiết lập tải thư viện và model MediaPipe; không cần GPU NVIDIA cho Gemini API.

Tại thư mục gốc repository, kiểm tra các package hệ thống, môi trường Python
cho Gemini/MediaPipe và file model:

```bash
./scripts/setup_prerequisites.sh --check
```

Nếu báo thiếu, chạy lệnh sau để tự động cài các package APT còn thiếu và thiết
lập môi trường giọng nói/cử chỉ khi cần:

```bash
./scripts/setup_prerequisites.sh --install
```

Lệnh cài cần Internet và có thể yêu cầu mật khẩu Ubuntu qua `sudo` khi thiếu
package APT. Script không cấu hình kho APT của ROS hoặc cài driver NVIDIA; nếu
APT không tìm thấy package `ros-humble-*`, hãy thiết lập kho theo [hướng dẫn
ROS 2 Humble](https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debians.html),
rồi chạy lại. Trên máy đã cài ROS từ source, việc kiểm tra APT có thể vẫn báo
thiếu package Debian. Microphone, webcam và API key cần được kiểm tra riêng.

Kiểm tra package và thiết bị:

```bash
source /opt/ros/humble/setup.bash
ros2 pkg prefix turtlebot4_ignition_bringup
ros2 pkg prefix nav2_bringup
arecord -l
ls /dev/video*
```

## Build và thiết lập môi trường

Tại thư mục clone repository:

```bash
source /opt/ros/humble/setup.bash
colcon build --base-paths . --packages-select tb4_voice_control --symlink-install
source install/setup.bash
```

Hai script `setup_speech_venv.sh` và `setup_gesture_venv.sh` vẫn có thể chạy
riêng khi chỉ muốn thiết lập một thành phần.

## Map Editor

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run tb4_voice_control map_editor config/regions.yaml
ros2 run tb4_voice_control validate_regions config/regions.yaml
```

Vẽ/chỉnh polygon, đặt ID, tên, alias và goal trên ô trống. Giao hàng cần vùng có ID `home` trùng `home_region_id` trong `config/delivery.yaml`. Bản đồ mẫu đã có A, B, C và home; hãy kiểm tra các goal có phù hợp thế giới mô phỏng của bạn trước khi chạy.

`config/goals.yaml` là danh sách goal riêng cho CLI `navigate_goals`, không tự đồng bộ với các vùng được chỉnh trong Map Editor; kiểm tra và cập nhật riêng trước khi dùng CLI đó.

## Gemini API và cấu hình

Nhập API key trong terminal chạy launch, không ghi key vào repo hoặc gửi trong chat:

```bash
read -rsp 'Gemini API key: ' GEMINI_API_KEY
echo
export GEMINI_API_KEY
```

`config/voice.yaml` cấu hình riêng model phiên âm và `intent_model` phân tích lệnh. Khả dụng của model, quota và độ trễ phụ thuộc tài khoản và dịch vụ. Khi phân tích Gemini không khả dụng, UI báo dự phòng; lệnh theo mẫu vẫn cần xác nhận. Lệnh không rõ hoặc vùng không tồn tại bị từ chối.

## Chạy mô phỏng: khởi động Nav2, UI và webcam

Sau khi build và export key trong cùng terminal:

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 launch tb4_voice_control voice_navigation.launch.py \
  start_nav2:=true start_voice_ui:=true start_gesture:=true \
  gesture_show_window:=true gesture_camera_index:=0 \
  gesture_model_path:="$PWD/.gesture-model/gesture_recognizer.task"
```

Nếu Gazebo/Nav2 đã chạy, dùng `start_nav2:=false`. Chỉ chạy một node gesture cho mỗi webcam. Khi simulation sẵn sàng, undock nếu cần, đặt **2D Pose Estimate** trong RViz và chờ localization/Nav2 active. Lệnh undock được gửi một lần từ terminal khác:

```bash
source /opt/ros/humble/setup.bash
ros2 action send_goal /undock irobot_create_msgs/action/Undock '{}'
```

### Hiển thị vùng trong RViz (mô phỏng)

Để chạy bản đồ warehouse, RViz và marker cùng lúc trên domain riêng:

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
unset ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT
export ROS_DOMAIN_ID=42 ROS_LOCALHOST_ONLY=1
ros2 launch tb4_voice_control sim_regions.launch.py
```

Nếu simulation đã chạy trên cùng domain, dùng `start_sim:=false` để mở RViz và
marker mà không tạo thêm simulation. RViz tự mở mục **Khu vuc** từ cấu hình
`config/regions.rviz`; không cần thêm MarkerArray thủ công. Đường viền là vùng,
chữ là tên vùng và mũi tên
biểu thị vị trí, hướng của goal. Robot được hiển thị bằng RobotModel/TF của RViz.
Do hạn chế hiển thị chữ có dấu của text marker RViz, nhãn được hiện không dấu;
tên gốc trong file vùng và UI vẫn giữ nguyên.
Đây là bản chỉ đọc: node marker không gửi goal hay lệnh vận tốc. Nếu sửa vùng,
khởi động lại node để nạp lại file; bản thử cần dùng đúng map của file vùng.

## Chạy với robot thật

Launch riêng `real_voice_navigation.launch.py` dùng thời gian thực, không khởi
động Gazebo hoặc Nav2. Trước khi chạy, kết nối PC với robot, kiểm tra ROS/DDS,
pin, TF, cảm biến và phương án dừng vật lý. Tắt các launch mô phỏng đang dùng
cùng ROS domain để tránh kết nối nhầm. Bản này chưa được nghiệm thu trên robot
thật; thử trước ở khu vực thông thoáng, tốc độ thấp và có người giám sát.

Tạo bản đồ của phòng thật, tạo file vùng riêng tương ứng và kiểm tra các goal
trước khi chạy. File này phải có vùng `home` nếu dùng giao hàng. Không dùng tọa
độ vùng warehouse mẫu cho robot thật. Khởi chạy localization và Nav2 riêng
(hoặc dùng hệ thống đã chạy trong lab); ví dụ với ROS Humble, trong hai terminal:

```bash
ros2 launch turtlebot4_navigation localization.launch.py map:=/duong/dan/lab_map.yaml
```

```bash
ros2 launch turtlebot4_navigation nav2.launch.py
```

Trong RViz đặt initial pose và kiểm tra Nav2 active. Từ thư mục dự án, nhập API
key như phần trên rồi chạy ứng dụng với file vùng của bản đồ thật:

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run tb4_voice_control validate_regions /duong/dan/regions_lab.yaml
ros2 launch tb4_voice_control real_voice_navigation.launch.py \
  regions_file:=/duong/dan/regions_lab.yaml
```

Thay các đường dẫn ví dụ bằng file thực tế. Nếu cần thử cử chỉ bằng webcam của
laptop, thêm `start_gesture:=true gesture_show_window:=true` và chọn
`gesture_camera_index` phù hợp. Camera OAK-D qua ROS topic và namespace robot
chưa được triển khai trong launch này. Kiểm tra navigation trên RViz trước;
không xem cử chỉ hoặc hủy goal qua Wi-Fi là nút dừng khẩn cấp.

## Demo bằng giọng nói

Nhấn giữ nút nói rồi thả hoặc nhập văn bản. Ví dụ: `Đi đến khu vực A`, `Đi đến phòng thí nghiệm`, `Di chuyển từ khu vực A đến khu vực B`, `Giao hàng từ khu vực A đến khu vực B`. Xem transcript, ý định, nguồn và đích; chọn **Yes** chỉ khi thông tin đúng.

Với giao hàng A → B: robot đến A → `THUMB_UP` xác nhận lấy hàng → đến B → hạ tay rồi `THUMB_UP` xác nhận giao → về home. Trong chặng đi lấy/giao, `OPEN_PALM` yêu cầu tạm dừng, `THUMB_UP` tiếp tục; `CLOSED_FIST` yêu cầu hủy và về home. Mỗi bước chờ xác nhận mặc định 30 giây.

Xem [kịch bản demo và test chi tiết](docs/KICH_BAN_KIEM_THU.md), gồm kiểm tra camera, xác nhận No/Yes, vùng sai, tạm dừng và hủy.

**Giới hạn an toàn:** `OPEN_PALM` là tạm dừng phần mềm, không phải dừng khẩn cấp. Ngưỡng `open_palm_threshold: 0.55` là giá trị thử nghiệm; đo nhận đúng/nhầm trên webcam của bạn. Hành vi `OPEN_PALM`/`CLOSED_FIST` trong chặng `RETURN_HOME` chưa được nghiệm thu như các chặng đi lấy/giao. Luôn có phương án dừng mô phỏng/robot độc lập.

## Xử lý lỗi

| Hiện tượng | Kiểm tra |
|---|---|
| UI báo dự phòng | Xem nhóm lỗi phân tích lệnh, key/quyền, model, mạng và quota. Không gửi key khi nhờ hỗ trợ. |
| Không nhận cử chỉ | Xem preview, `ros2 topic echo /detected_gesture`, camera index và tiến trình khác đang chiếm webcam. |
| Không undock hoặc thiếu TF | Kiểm tra phiên launch trùng, E-Stop, `ros2 control list_controllers` và `ros2 run tf2_ros tf2_echo odom base_link`. |
| Không điều hướng | Kiểm tra undock, initial pose, lifecycle Nav2, lỗi trong terminal và hộp xác nhận. |
| Vùng không hợp lệ | Chạy `validate_regions`; mở lại Map Editor và kiểm tra goal. |

## Cấu trúc repository

```text
config/              Cấu hình vùng, giọng nói, giao hàng và gesture
docs/                Hướng dẫn demo và kịch bản kiểm thử thủ công
launch/              Khởi động simulation, Nav2 và ứng dụng
maps/                Bản đồ occupancy grid
scripts/             Thiết lập môi trường và chạy các node
tb4_voice_control/   Mã nguồn Python, UI, parser, gesture và Nav2
```

Giấy phép: [Apache-2.0](LICENSE).

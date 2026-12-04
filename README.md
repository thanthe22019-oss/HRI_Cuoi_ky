# tb4_voice_control

`tb4_voice_control` là gói ROS 2 Humble cho TurtleBot 4 Simulation, kết hợp
trình phân vùng bản đồ thủ công, nhận dạng tiếng Việt qua Gemini API và điều
hướng semantic qua Nav2. Bản đồ occupancy gốc không
bị thay đổi; polygon, tên/alias và goal được lưu riêng trong
`config/regions.yaml`.

## Điều kiện tiên quyết

- Ubuntu 22.04, ROS 2 Humble, `colcon`, Nav2 và TurtleBot 4 Simulator;
- Python 3.10 với PyQt5, OpenCV, NumPy, Pillow và PyYAML từ Ubuntu/ROS;
- micro đầu vào cho push-to-talk;
- Internet, Gemini API key có giới hạn quyền và quota khả dụng.

Kiểm tra môi trường trước khi demo:

```bash
source /opt/ros/humble/setup.bash
arecord -l
ros2 pkg prefix turtlebot4_ignition_bringup
ros2 pkg prefix nav2_bringup
```

## Build và kiểm thử

```bash
source /opt/ros/humble/setup.bash
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export QT_QPA_PLATFORM=offscreen  # chỉ cần cho test Qt không có màn hình
pytest -q
colcon build --base-paths . --packages-select tb4_voice_control --symlink-install
colcon test --base-paths . --packages-select tb4_voice_control \
  --event-handlers console_direct+
colcon test-result --verbose
source install/setup.bash
```

Luôn source `/opt/ros/humble/setup.bash` rồi `install/setup.bash` trong terminal
mới. Dùng cùng `ROS_DOMAIN_ID` và `RMW_IMPLEMENTATION` ở mọi terminal.

## Map Editor

Mở editor bằng file vùng mẫu hoặc trực tiếp bằng `map.yaml`:

```bash
ros2 run tb4_voice_control map_editor config/regions.yaml
# hoặc
ros2 run tb4_voice_control map_editor maps/map.yaml
```

Vẽ polygon bằng click, Enter để đóng; chọn/kéo đỉnh để chỉnh; đặt goal và hướng
yaw trên canvas. Editor kiểm tra polygon tự cắt/chồng lấn, alias trùng, goal
ngoài vùng hoặc trên ô không free trước khi lưu. Xuất ảnh nộp bài bằng:

```bash
ros2 run tb4_voice_control render_segmented_map \
  config/regions.yaml artifacts/segmented_map.png
ros2 run tb4_voice_control validate_regions config/regions.yaml
```

## Thiết lập nhận dạng Gemini API

Ứng dụng dùng Gemini phiên âm và một lời gọi Gemini riêng để hiểu câu lệnh tự
nhiên. `intent_model` và `intent_timeout_seconds` trong `config/voice.yaml`
điều chỉnh model/timeout của bước hiểu lệnh. UI hiển thị lệnh, nguồn và đích;
robot chỉ thực hiện sau khi người dùng xác nhận. Nếu Gemini hiểu lệnh không
khả dụng, UI thử bộ lệnh theo mẫu cũ và vẫn yêu cầu xác nhận trước khi chạy;
trạng thái phân tích lệnh hiển thị nhóm lỗi dự phòng mà không tiết lộ API key.
JSON lỗi hoặc vùng không hợp lệ bị từ chối. Nút hủy vô hiệu hóa kết quả đang chờ;
yêu cầu mạng cũ có thể tiếp tục
đến timeout trước khi nhận yêu cầu mới. Không nhập khóa API vào mã nguồn.

Speech dependency được cách ly trong `.venv-speech`, không đưa vào rosdep:

```bash
./scripts/setup_speech_venv.sh
export GEMINI_API_KEY='YOUR_RESTRICTED_KEY'
source install/setup.bash
./scripts/run_voice_control.sh --help
./scripts/run_voice_control.sh
```

Script in phiên bản `google-genai`, `numpy`, `sounddevice`, thiết bị micro và
chỉ trạng thái có/không có key. Key chỉ export trong shell hiện tại; không ghi
key vào repository hoặc chia sẻ trong chat. Âm thanh micro được gửi tới Google;
cần Internet và quota cho mỗi lần nhận dạng. Cấu hình mặc định dùng
`gemini-3.5-transcribe`, tiếng Việt, mono 16 kHz và tối đa 15 giây. `numpy<2` giữ
tương thích ABI với OpenCV/ROS. `--help` hoặc mở UI chưa chứng minh nhận dạng.

SDK được giới hạn `google-genai>=2.33,<2.34` cho Python 3.10/ROS Humble.
Adapter dùng Generate Content API với WAV inline trong RAM, `store=False`,
`automatic_continuation=False`, timeout mặc định 120 giây và không tự retry.
Không đặt retry options: transport của phiên bản này thực hiện đúng một lần.
Adapter đọc các đoạn `audio_transcription.text` theo thứ tự ở candidate đầu,
ghép bằng một dấu cách và vẫn hỗ trợ `response.text` khi không có đoạn chuyên
biệt. Transcript rỗng là hợp lệ; HTTP 504 được báo là timeout để thử lại.
Kiểm thử SDK thật hoàn toàn offline (synthetic key + `httpx.MockTransport`):

```bash
PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}" \
  .venv-speech/bin/python -m pytest -q test/test_speech_sdk.py --run-speech-sdk
```

Kiểm thử này không xác nhận model/quota hoặc chất lượng nhận dạng bằng key thật.
Suite mặc định bỏ qua 11 test SDK; phải chạy lệnh riêng trên khi nghiệm thu
hoặc trong CI. Khi bật cờ, thiếu SDK 2.33.x là lỗi, không phải skip.

Để dọn dependency cũ, tự đổi tên `.venv-speech` rồi chạy lại setup để tạo venv
mới; sau khi xác nhận venv mới hoạt động, tự xóa bản cũ nếu muốn. Setup không
tự gỡ package bổ sung. Không commit venv hoặc bản ghi âm.

## Khởi động Nav2

Một lệnh có thể mở simulator/Nav2 warehouse và Voice Runtime UI:

```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 launch tb4_voice_control voice_navigation.launch.py
```

Nếu simulator/Nav2 đã chạy ở terminal khác, tránh khởi động bản thứ hai:

```bash
ros2 launch tb4_voice_control voice_navigation.launch.py \
  start_nav2:=false start_voice_ui:=true use_sim_time:=true
```

Chỉ chạy Nav2 để kiểm tra baseline:

```bash
ros2 launch tb4_voice_control voice_navigation.launch.py \
  start_nav2:=true start_voice_ui:=false
```

Các argument khác gồm `world`, `map`, `rviz`, `regions_file` và
`voice_config`. Với robot thật/Nav2 dùng wall clock, đặt `start_nav2:=false
use_sim_time:=false`. Sau khi simulation mở: undock, đặt **2D Pose Estimate**
đúng trong RViz và chờ AMCL cùng `bt_navigator` active.

### Thiết lập vùng home và bật gesture

Sau khi build và source workspace, tạo `home` trực tiếp từ map trong Map Editor:

```bash
ros2 run tb4_voice_control map_editor config/regions.yaml
ros2 run tb4_voice_control validate_regions config/regions.yaml
```

Vẽ polygon quanh vị trí home thực, tránh chồng lấn vùng khác; đặt goal ở vùng
free-space, kiểm tra hướng rồi lưu. Chạy validator thành công trước khi demo.
Không chỉnh tay hoặc đoán tọa độ: trong checkout này home thật chưa được ghi,
nên Map Editor và validation thực vẫn **PENDING**.

Gesture runtime dùng môi trường riêng và nhận dạng cử chỉ; nó chỉ phát
`/detected_gesture`, trong khi điều khiển vận động thuộc Nav2. Cài môi trường
recognizer sau khi ROS/workspace được build:

```bash
./scripts/setup_gesture_venv.sh
ros2 launch tb4_voice_control voice_navigation.launch.py \
  start_gesture:=true gesture_camera_index:=0 \
  gesture_model_path:=.gesture-model/gesture_recognizer.task
```

Mặc định `start_gesture:=false`. Dùng `start_nav2:=false` nếu Nav2 đã chạy;
giữ `use_sim_time` đồng nhất với Nav2. `gesture_config` mặc định trỏ tới
`config/gesture.yaml`.

Để quan sát nhãn gốc và điểm tin cậy từ MediaPipe, thêm
`gesture_show_window:=true` vào lệnh launch. Cửa sổ hiển thị nhãn gốc,
điểm confidence và kết quả sau lọc; phím `q` chỉ đóng cửa sổ xem, không
dừng node nhận diện. Chế độ xem mặc định tắt và không lưu ảnh. Ngưỡng thử
`open_palm_threshold: 0.55` và thời gian giữ `debounce_seconds: 0.3` nằm
trong `config/gesture.yaml`; kiểm tra nhận nhầm bằng webcam trước khi demo.
Chỉ chạy một node nhận diện trên mỗi webcam; OPEN_PALM không phải dừng khẩn.

Trước và trong demo, xác nhận publisher `/cmd_vel` chỉ thuộc stack điều hướng:

```bash
ros2 topic info /cmd_vel --verbose
ros2 topic info /detected_gesture --verbose
```

Không launch `robot_behavior_node` từ dự án hand-gesture hoặc
`emotion_controller_node` từ face-recognition: chúng phát `/cmd_vel` trực tiếp
và xung đột với quyền điều khiển Nav2.

## Demo bằng giọng nói

Giữ nút **Giữ để nói**, nói rồi thả. Ba lệnh bắt buộc:

- “Đi đến khu vực A.”
- “Đi đến phòng thí nghiệm.”
- “Di chuyển từ khu vực A đến khu vực B.”

UI hiển thị transcript, intent, lộ trình, chặng và feedback Nav2. Khi đang đi,
nút nói và nhập text bị khóa; **Hủy lộ trình** dừng chuỗi hiện tại. Nhập text
vẫn dùng được để tách lỗi parser khỏi lỗi micro/Gemini. Quy trình quay và danh
sách cảnh cần lưu nằm ở [docs/DEMO.md](docs/DEMO.md); trạng thái bằng chứng nằm
ở [docs/TEST_MATRIX.md](docs/TEST_MATRIX.md).

## Xử lý lỗi

| Triệu chứng | Kiểm tra / khắc phục |
|---|---|
| Gemini lỗi hoặc không nhận dạng | Kiểm tra key đã export trong shell, Internet và quota; không chia sẻ giá trị key. |
| Không có input device | Chạy `arecord -l`, kiểm tra quyền/thiết bị; vẫn dùng ô nhập text để test parser/Nav2. |
| Thiếu `.venv-speech` | Chạy `./scripts/setup_speech_venv.sh`; không cài speech package vào Python ROS hệ thống. |
| Wrapper không tìm thấy workspace | Chạy từ workspace colcon chuẩn, hoặc đặt `TB4_VOICE_CONTROL_ROOT=/đường/dẫn/repo`. |
| Nav2 chưa sẵn sàng | Undock, đặt initial pose, kiểm tra `ros2 lifecycle get /bt_navigator` và `/navigate_to_pose`. |
| Vùng không tồn tại/mơ hồ | Kiểm tra tên hợp lệ trên UI và alias trong `regions.yaml`; không goal nào được gửi. |
| Map/vùng không hợp lệ | Chạy `validate_regions`; giữ `map.yaml` và `map.pgm` cạnh nhau. |
| UI không mở | Kiểm tra `DISPLAY`, PyQt5; chỉ đặt `QT_QPA_PLATFORM=offscreen` khi chạy test tự động. |

## Cấu trúc repository

```text
artifacts/                 segmented_map.png
config/                    regions.yaml, voice.yaml, goals.yaml
docs/                      hướng dẫn demo, test matrix và evidence công khai
launch/                    Nav2/SLAM baseline và voice_navigation.launch.py
maps/                      Occupancy Grid gốc (.yaml + .pgm)
scripts/                   setup speech/gesture venv và chạy các runtime
tb4_voice_control/         geometry, editor, parser, speech, runtime, Nav2
test/                      kiểm thử pytest/ament không cần GPU hay micro
```

## Trạng thái bàn giao

Kiểm thử tự động và các artifact cục bộ được lưu kèm mã nguồn. Kiểm thử Gemini
với key thật, micro, TurtleBot 4 Simulation end-to-end, video và GitHub public chỉ
được đánh dấu đạt sau khi chạy trên đúng phần cứng/dịch vụ; xem test matrix để
phân biệt rõ `AUTOMATED PASS` và `MANUAL/HARDWARE PENDING`. Báo cáo học thuật
HTML/PDF đang được hoãn vì yêu cầu nội dung đã thay đổi và không thuộc phạm vi
đóng gói runtime hiện tại.

Mã nguồn này được tách từ baseline `tb4_nav2` tại commit
`3625002e8059ae84ce604ee4039ae7b0cb3c22bd`; repository gốc không bị sửa.
Giấy phép Apache-2.0 nằm trong `LICENSE`.

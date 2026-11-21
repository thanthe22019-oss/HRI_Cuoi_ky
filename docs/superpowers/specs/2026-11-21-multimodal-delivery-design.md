# Thiết kế: Mở rộng TB4 Voice Control thành robot giao hàng đa phương thức

**Trạng thái:** Bản thiết kế chờ phê duyệt  
**Ngày:** 2026-11-21  
**Phạm vi nguồn:** `tb4_voice_control`, tham khảo có chọn lọc từ
`../tb4_hand_gesture` và `../tbe4_face_recognition`.

## Mục tiêu

Mở rộng hệ thống điều hướng giọng nói hiện có thành robot giao hàng mô phỏng
trên TurtleBot 4. Người dùng có thể nói lệnh giao từ một khu vực semantic đến
một khu vực khác; robot dùng Nav2 đi đến điểm lấy hàng, chờ xác nhận bằng cử
chỉ, đi giao, chờ xác nhận và tự về trạm chờ. Bản đồ, vùng semantic, alias,
Gemini speech và điều hướng thông thường đã có phải tiếp tục hoạt động.

## Phạm vi phiên bản đầu

- Dùng `config/regions.yaml` hiện có làm nguồn chân lý cho polygon, alias và
  pose; không tạo `zones.yaml` song song.
- Bổ sung một vùng `home` hợp lệ bằng Map Editor, cùng cấu hình delivery
  (timeout xác nhận, tên vùng home và camera).
- Nhận lệnh Gemini-only bằng tiếng Việt, bao gồm lệnh điều hướng hiện có và
  intent giao hàng: điểm lấy `pickup` (có thể vắng) và điểm giao `dropoff`.
- Điều phối theo finite-state machine: `IDLE`, `NAV_TO_PICKUP`,
  `WAIT_PICKUP_CONFIRM`, `NAV_TO_DROPOFF`, `PAUSED`,
  `WAIT_DROPOFF_CONFIRM`, `RETURN_HOME`, `FAILED`/`CANCELED`.
- Tận dụng MediaPipe gesture recognition và temporal filtering từ
  `tb4_hand_gesture`, chỉ ở dạng node nhận diện/sự kiện.
  `THUMB_UP` xác nhận hoặc tiếp tục, `OPEN_PALM` dừng khẩn, `CLOSED_FIST`
  hủy nhiệm vụ và trở về `home`.
- Thực hiện trước trên TurtleBot 4 Gazebo; chuẩn bị cấu hình cho robot thật,
  nhưng không tuyên bố nghiệm thu phần cứng khi chưa chạy tại lab.

## Không thuộc phạm vi phiên bản đầu

- Nhận diện khuôn mặt/biểu cảm từ `tbe4_face_recognition`. Đây là extension
  HRI sau khi luồng giao hàng cơ bản ổn định.
- Faster-Whisper, Vosk, hoặc xử lý speech bằng GPU. Speech vẫn là Gemini API
  theo kiến trúc hiện tại.
- Chạy `robot_behavior_node` của gesture hoặc `emotion_controller_node` của
  face project: cả hai xuất trực tiếp `/cmd_vel` và không tương thích khi Nav2
  đang điều hướng.
- Gom cả ba repository thành một workspace/repository ngay từ đầu. Mã hiện có
  được tích hợp chọn lọc vào `tb4_voice_control`; các repo bài thực hành cũ
  vẫn độc lập và có thể chạy riêng.
- Camera OAK-D, nhận dạng người nhận hàng, hoặc nhiều điểm giao trong một câu.

## Các phương án đã cân nhắc

1. **Mở rộng trực tiếp `tb4_voice_control` (chọn).** Giữ editor, Gemini,
   parser, route executor, Nav2 launch và Voice UI; thêm delivery coordinator
   và gesture event source. Đây là đường ngắn nhất để có một demo thống nhất
   mà không nhân bản semantic-map hay backend Nav2.
2. **Tạo package giao hàng độc lập.** Kiến trúc có vẻ tách bạch nhưng phải tạo
   bridge/config/import giữa package mới và voice control, làm chậm milestone
   đầu mà không tăng giá trị demo.
3. **Refactor ngay thành shared perception library.** Hợp lý khi có cả gesture
   và face cùng chạy, nhưng hiện face chưa thuộc phạm vi nên thêm rủi ro và
   xung đột webcam không cần thiết.

## Kiến trúc được đề xuất

```text
Map Editor ──> regions.yaml ──> region validation / parser
                                   │
Gemini push-to-talk ──> delivery command ──┐
                                           v
Gesture camera + MediaPipe ─> gesture event ─> Delivery Coordinator (FSM)
                                                    │
                                                    v
                                            existing Nav2 backend
                                                    │
                                                    v
                                            NavigateToPose / Nav2
```

Nav2 là chủ thể duy nhất phát lệnh chuyển động. Gesture node chỉ publish sự
kiện có lọc thời gian. Delivery Coordinator nằm trên `RuntimeController` /
`RouteExecutor`, chỉ yêu cầu một chặng Nav2 tại một thời điểm và giữ context
của chặng đó. Khi pause hoặc cancel, coordinator gọi `RouteExecutor.cancel()`
và chờ cleanup của backend hoàn tất trước khi cho phép goal kế tiếp. Resume
không tiếp tục action cũ: nó gửi lại goal của chặng đang dở sau khi cleanup
đã quiescent. Cleanup bị từ chối hoặc quá hạn sẽ khóa task ở lỗi cần can thiệp,
không gửi thêm goal. Không node mới nào được publish `/cmd_vel`.

Voice UI hiện có sẽ hiển thị transcript, task delivery, trạng thái FSM, chặng
hiện tại, lỗi vùng không tồn tại và các nút hủy/dừng an toàn. Trạng thái hoặc
event ROS có thể dùng `std_msgs/String` với JSON có version để dễ quan sát;
logic lõi dùng dataclass/enum độc lập ROS để kiểm thử được mà không cần Gazebo.

Gesture adapter chốt topic `/detected_gesture` với JSON versioned gồm `label`,
`sequence`, `monotonic_stamp` và `source_healthy`. Adapter tạo event theo cạnh
thay đổi/latch (không gửi lại một `THUMB_UP` đang được giữ); FSM chỉ tiêu thụ
một event hợp lệ cho mỗi state. `camera_index`, debounce, event freshness,
timeout chờ xác nhận và timeout một chặng Nav2 nằm trong `delivery.yaml` và có
ROS parameter override. Camera không mở, mất heartbeat hoặc nhận diện không
rõ tuyệt đối không được hiểu là xác nhận. Nếu camera mất khi robot đang chạy,
coordinator yêu cầu pause có kiểm soát; nếu đang chờ xác nhận, task giữ nguyên
cho tới timeout hoặc khi camera hồi phục.

## Hợp đồng hành vi

| Tình huống | Hành vi cần có |
| --- | --- |
| `pickup` có mặt | Nav2 đi pickup, chờ `THUMB_UP`, rồi đi dropoff. |
| Chỉ có `dropoff` | Đi thẳng dropoff; không giả định robot đang mang hàng. |
| Tới điểm giao | Chờ `THUMB_UP`, sau đó tự về `home`. |
| `OPEN_PALM` khi Nav2 chạy | Pause có kiểm soát: hủy goal, chờ cleanup rồi chuyển `PAUSED`. |
| `THUMB_UP` ở `PAUSED` | Gửi lại goal của chặng đang dở. |
| `CLOSED_FIST` hoặc quá timeout | Hủy chặng hiện tại, chờ cleanup rồi quay về `home` nếu Nav2 sẵn sàng. |
| Vùng không tồn tại/mơ hồ | Báo lỗi, ở `IDLE`, không gửi goal Nav2. |

`OPEN_PALM` là pause an toàn theo Nav2, không phải emergency-stop cấp phần
cứng. Một emergency-stop thật, nếu robot/lab yêu cầu, là hạng mục riêng cần
giao ước phần cứng rõ ràng. Nếu `home` thiếu/không hợp lệ, Nav2 chưa sẵn sàng,
hoặc cleanup không xong, coordinator kết thúc ở `FAILED`/`CANCELED`, phát lỗi
và không tự thử lại. `CLOSED_FIST` ở `IDLE` hoặc sau khi đã về `home` chỉ được
ghi nhận, không tạo chuyển động.

## Milestone đề xuất

### M0 — Baseline và hợp đồng tích hợp

Xác nhận suite hiện có, chốt message/schema delivery, thêm cấu hình delivery
và vùng `home` bằng editor. Chốt state transition, cleanup deadline, leg
deadline, gesture edge/latch và camera heartbeat. Hoàn thành khi validation
map/region pass và mọi test cũ vẫn xanh.

### M1 — Lệnh giao hàng và điều phối Nav2 không cử chỉ

Mở rộng parser, tạo delivery FSM và dùng backend Nav2 hiện có cho
pickup → dropoff → home. Hoàn thành khi có test unit cho transition,
unknown-region, timeout và hủy; demo text command được trên Gazebo.

### M2 — Gesture event source an toàn

Đưa có chọn lọc gesture recognizer/filter từ bài 6 vào runtime mới, chạy
recognition-only qua webcam, publish event có debounce và không publish
`/cmd_vel`. Hoàn thành khi test nhãn/temporal filter pass và xác minh ROS chỉ
có Nav2 điều khiển robot.

### M3 — Ghép FSM đa phương thức vào UI

Nối event gesture với FSM, cập nhật Voice UI và launch recognition-only.
Hoàn thành khi happy path, pause/resume sau cleanup, cancel, camera loss và
timeout được kiểm thử tự động và quay được trên Gazebo.

### M4 — Nghiệm thu mô phỏng và chuẩn bị lab

Chạy end-to-end ba lệnh giọng nói, lưu bằng chứng test/video; kiểm tra
undock, AMCL, lifecycle Nav2, namespace/topic và thông số tốc độ an toàn cho
robot thật. Đây là mốc kết thúc code của đề tài trước khi viết báo cáo.

### M5 — Mở rộng sau nghiệm thu

Thêm face recognition qua một camera pipeline chung (không để hai process
cùng mở `/dev/video0`), nhận diện người nhận, nhiều điểm đến và OAK-D/ROS
phân tán. Mốc này tách riêng để không làm trì hoãn delivery core.

## Tiêu chí hoàn thành phiên bản đầu

1. Map có tối thiểu `home`, A, B, C và validate được.
2. Gemini nhận và parser xử lý lệnh giao từ A đến B, lệnh giao một điểm và
   lệnh khu vực không tồn tại.
3. Nav2 thực hiện đúng tuần tự pickup, dropoff và home trong Gazebo.
4. `THUMB_UP`, `OPEN_PALM`, `CLOSED_FIST` tạo đúng tác động FSM sau debounce.
5. Chỉ Nav2/stack điều hướng sở hữu đường chuyển động; không có publisher
   interaction song song trên `/cmd_vel`.
6. Test unit, test integration không Gazebo, và checklist manual Gazebo được
   ghi rõ là PASS/PENDING theo bằng chứng thực tế.

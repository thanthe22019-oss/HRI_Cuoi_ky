# Ma trận kiểm thử và nghiệm thu

Trạng thái dùng hai nhóm tách biệt:

- `AUTOMATED PASS`: được chứng minh bằng pytest/colcon trên checkout hiện tại;
- `MANUAL/HARDWARE PENDING`: chưa có bằng chứng runtime, không được suy ra từ test giả.

## Kiểm thử tự động

| Hạng mục | Bằng chứng | Trạng thái |
|---|---|---|
| Geometry, vùng, parser, executor, UI offscreen | `docs/evidence/automated-proof-2026-11-21.txt`: 382 passed, 12 skipped | AUTOMATED PASS |
| Build và ament tests | `docs/evidence/automated-proof-2026-11-21.txt`: build passed; 394 tests, 0 failures, 12 skipped | AUTOMATED PASS |
| Generate Content trên google-genai 2.33.x | `../../.venv-speech/bin/python -m pytest -q test/test_speech_sdk.py --run-speech-sdk`: 11 passed; WAV inline, store=False, timeout, không continuation/retry; HTTP mock 200/429/5xx/network/timeout | AUTOMATED PASS (offline; không xác nhận dịch vụ thật) |
| Installed assets + entry points | manifest + installed share inspection | AUTOMATED PASS (2026-11-03) |
| Launch graph | `test/test_delivery_launch.py`: opt-in recognizer runner, camera/model parameters, no direct behavior/emotion controller | AUTOMATED PASS (checkout tests) |
| CLI vùng/ảnh/voice help | 6/6 `--help`; validation + render | AUTOMATED PASS (2026-11-03) |

## Nghiệm thu phần cứng và simulation

| # | Kịch bản | Bằng chứng bắt buộc | Trạng thái hiện tại |
|---:|---|---|---|
| 1 | Editor sửa/lưu/reload 3 vùng | screenshot + YAML/ảnh xuất | MANUAL/HARDWARE PENDING |
| 2 | “Đi đến khu vực A” tới A | transcript + Nav2 result + RViz | MANUAL/HARDWARE PENDING |
| 3 | “Đi đến phòng thí nghiệm” tới vùng alias | transcript + result | MANUAL/HARDWARE PENDING |
| 4 | FROM_TO ngoài A đi A rồi B | log hai chặng + RViz | MANUAL/HARDWARE PENDING |
| 5 | FROM_TO khi ở A chỉ đi B | log đúng một chặng | MANUAL/HARDWARE PENDING |
| 6 | Vùng không tồn tại không gửi goal | UI error + action log | MANUAL/HARDWARE PENDING |
| 7 | Khóa lệnh mới và Cancel dừng route | video/UI + cancel result | MANUAL/HARDWARE PENDING |
| 8 | Nav2 tránh vật cản | RViz/path + video | MANUAL/HARDWARE PENDING |
| 9 | Gemini API nhận 3 câu | transcript đúng + độ trễ từng yêu cầu với key thật | MANUAL/HARDWARE PENDING |
| 10 | Micro push-to-talk | device list + ba lần thu | MANUAL/HARDWARE PENDING |
| 11 | GitHub public + video | URL public/release | MANUAL/HARDWARE PENDING — auth/network |
| 12 | Map Editor tạo home thật và validate regions | ảnh editor sau reload + validator exit 0 | MANUAL PENDING — chưa có GUI/operator session; `config/regions.yaml` chưa sửa |
| 13 | Gesture camera + delivery workflow, `/cmd_vel` publisher inspection | topic verbose output + Nav2/Gazebo video | MANUAL/HARDWARE PENDING — chưa chạy thiết bị hoặc simulator trong phiên này |
| 14 | Delivery A→B với hai thumbs-up; một-point delivery tới lab; unknown-region rejection; open-palm pause/resume; fist cancel/return home; camera-loss behavior | Gazebo runtime log/video + `ros2 topic info /cmd_vel --verbose` publisher list | PENDING — chưa thực hiện trong phiên này; Task 8 UI implementation còn awaiting external Antigravity track (“Antigravity is not connected in this session”) |
| 15 | Task 8 UI integration | UI branch/change and integration evidence | PENDING — external Antigravity implementation is not present in this checkout |

Báo cáo học thuật HTML/PDF: **DEFERRED / OUT OF CURRENT SCOPE** do yêu cầu nội
dung đã thay đổi; không được suy diễn là đã hoàn tất từ các test runtime.

Chi tiết môi trường hiện tại và quy tắc bổ sung evidence ở `evidence/README.md`.

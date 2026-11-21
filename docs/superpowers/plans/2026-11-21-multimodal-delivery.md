# Multimodal TurtleBot 4 Delivery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** Extend tb4_voice_control with Vietnamese Gemini-driven delivery tasks, gesture-confirmed pickup/dropoff, and safe Nav2 pause/resume in TurtleBot 4 Gazebo.

**Architecture:** Keep the semantic map editor, regions.yaml, Gemini speech, ordinary navigation and Nav2 backend. Add a pure delivery state machine plus a coordinator that owns exactly one Nav2 leg at a time and waits for gesture events between legs. Port only recognition/filter logic from tb4_hand_gesture; no interaction component may publish /cmd_vel.

**Tech Stack:** Python 3.10, ROS 2 Humble, Nav2, nav2_simple_commander, PyQt5, OpenCV, MediaPipe Gesture Recognizer, PyYAML, pytest, TurtleBot 4 Ignition/Gazebo, Gemini google-genai.

**Spec:** docs/superpowers/specs/2026-11-21-multimodal-delivery-design.md

## Execution Split

- **Local core track:** Tasks 1–7, 9 and 10 are implemented and verified in
  this repository. It owns configuration, parser, state machine, Nav2
  coordination, gesture protocol/recognition, launch and evidence.
- **Antigravity UI track:** Task 8 is assigned externally after local Tasks 5
  and 6 freeze the controller and gesture interfaces. Its complete contract is
  in docs/ANTIGRAVITY_UI_HANDOFF.md. It may modify only the UI/Qt-worker paths
  listed in that handoff and must not add navigation, ROS motion or AI logic.

## Global Constraints

- Preserve GO_TO and FROM_TO behavior and all current test contracts.
- Use config/regions.yaml as the sole semantic-map source; do not create zones.yaml.
- Gemini API-only remains speech; do not add Faster-Whisper, Vosk, CUDA speech or credentials.
- The home region must be present, free-space valid and map-validated before delivery admission; its absence must not disable ordinary GO_TO/FROM_TO startup.
- Nav2 is the sole motion owner. Do not launch robot_behavior_node or emotion_controller_node, and never publish /cmd_vel from delivery/gesture code.
- OPEN_PALM is a controlled Nav2 pause, not a hardware emergency stop. Resume follows confirmed cleanup and sends a new goal.
- Gesture dependencies live in .venv-gesture; Gemini remains .venv-speech. Never commit venvs, task model, recordings, video or keys.
- Finish and prove Gazebo delivery before hardware. Face recognition, OAK-D, multi-stop delivery and recipient ID are post-M4 scope.
- Preserve unrelated changes, especially report/Bao_cao_Bai_Thuc_Hanh_7_TB4_Voice_23020730/HUONG_DAN_CHUP_ANH.md.

## Review Focus

- Unknown/invalid home configuration rejects a task before any backend call; Task 1 tests it.
- Partial/ambiguous delivery text produces a typed parser error and no goal; Task 2 tests it.
- A held THUMB_UP emits only one consumable event; Task 6 tests it.
- Pending Nav2 cleanup prevents resume and return-home dispatch; Task 4 tests it.
- Camera loss pauses an active leg and never confirms a wait state; Tasks 4 and 8 test it.

---

## File Structure

| Path | Responsibility |
| --- | --- |
| config/delivery.yaml | Home region, timeouts, camera and event freshness. |
| delivery_config.py | Strict delivery configuration validation. |
| delivery.py | ROS-free task, state, event and transition model. |
| delivery_coordinator.py | Async Nav2-leg coordinator and cleanup lifecycle. |
| gesture_protocol.py | Versioned event JSON and edge/latch gate. |
| gesture_filter.py | ROS-free temporal MediaPipe label filter. |
| gesture_recognition_node.py | Webcam recognizer publishing only /detected_gesture. |
| runtime_controller.py, qt_workers.py, voice_app.py | Dispatch, subscriber bridge and delivery UI. |
| launch, scripts, requirements-gesture.txt | Recognition-only launch and isolated venv. |
| test/test_delivery_*.py, test/test_gesture_*.py | Pure and adapter coverage without Gazebo/webcam. |

### Task 1: Delivery configuration and semantic preflight

**Files:**
- Create: config/delivery.yaml
- Create: tb4_voice_control/delivery_config.py
- Create: test/test_delivery_config.py
- Modify: tb4_voice_control/voice_app.py
- Modify: setup.py

**Interfaces:**
- Consumes: SemanticMap from regions.py and existing map validation.
- Produces: DeliveryConfig(home_region_id: str, confirmation_timeout_seconds: float, navigation_timeout_seconds: float, camera_index: int, gesture_timeout_seconds: float), load_delivery_config(path: Path) -> DeliveryConfig, and validate_delivery_regions(config: DeliveryConfig, semantic_map: SemanticMap) -> None.

- [ ] **Step 1: Write failing validation tests**

~~~python
def test_unknown_home_is_rejected_before_delivery_admission(tmp_path, semantic_map):
    with pytest.raises(ValueError, match='home_region_id'):
        validate_delivery_regions(load_delivery_config(
            write_yaml(tmp_path, {'home_region_id': 'missing'})), semantic_map)

def test_non_positive_confirmation_timeout_is_rejected(tmp_path, semantic_map):
    with pytest.raises(ValueError, match='confirmation_timeout_seconds'):
        load_delivery_config(write_yaml(tmp_path, {'home_region_id': 'home',
            'confirmation_timeout_seconds': 0}), semantic_map)
~~~

- [ ] **Step 2: Run the focused test**

Run: pytest -q test/test_delivery_config.py

Expected: FAIL because delivery_config does not exist.

- [ ] **Step 3: Implement config loading and runtime preflight**

Require finite positive timeouts, non-negative camera index and a non-empty home ID. Install delivery.yaml with home, 30-second confirmation, 180-second leg, camera 0 and 0.75-second freshness defaults. Add --delivery-config to voice_app parsing. Validate map membership/free-space only when a DELIVER command is admitted, so ordinary navigation still starts before the operator creates home.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_delivery_config.py test/test_install_assets.py test/test_voice_app.py

Expected: PASS; malformed configuration fails before ROS/backend startup, while a syntactically valid but missing home blocks only delivery admission.

~~~bash
git add config/delivery.yaml tb4_voice_control/delivery_config.py tb4_voice_control/voice_app.py setup.py test/test_delivery_config.py
git commit -m "feat: validate delivery runtime configuration"
~~~

### Task 2: Deterministic delivery language grammar

**Files:**
- Modify: tb4_voice_control/command_parser.py
- Modify: test/test_command_parser.py

**Interfaces:**
- Consumes: current alias index and complete-destination resolver.
- Produces: Intent.DELIVER; for this intent VoiceCommand.source_id is optional pickup and destination_id is required dropoff.

- [ ] **Step 1: Write failing grammar tests**

~~~python
@pytest.mark.parametrize(('utterance', 'pickup', 'dropoff'), [
    ('Giao hàng từ A đến B', 'zone_a', 'zone_b'),
    ('Mang tài liệu đến phòng thí nghiệm', None, 'zone_b'),
    ('Giao đến B', None, 'zone_b'),
])
def test_delivery_grammar(utterance, pickup, dropoff):
    command = parse_command(utterance, semantic_map())
    assert (command.intent, command.source_id, command.destination_id) == (
        Intent.DELIVER, pickup, dropoff)
~~~

- [ ] **Step 2: Run parser tests to prove delivery is absent**

Run: pytest -q test/test_command_parser.py

Expected: FAIL because Intent.DELIVER is absent.

- [ ] **Step 3: Implement only the normalized prefixes giao hàng từ, mang hàng đến, mang tài liệu đến, and giao đến**

Reuse complete alias parsing and current stable CommandError codes. Do not infer a pickup or silently accept unsupported natural-language variants.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_command_parser.py

Expected: PASS; Đi từ A đến B is still FROM_TO, not delivery.

~~~bash
git add tb4_voice_control/command_parser.py test/test_command_parser.py
git commit -m "feat: parse semantic delivery commands"
~~~

### Task 3: Pure delivery state machine

**Files:**
- Create: tb4_voice_control/delivery.py
- Create: test/test_delivery_state_machine.py

**Interfaces:**
- Produces: DeliveryState, DeliveryTask(pickup_id: str | None, dropoff_id: str, home_id: str), DeliveryEvent, DeliveryAction, DeliveryMachine.start(task), and DeliveryMachine.apply(event, now).

- [ ] **Step 1: Write failing transition tests**

~~~python
def test_pickup_delivery_waits_then_sends_dropoff():
    machine = DeliveryMachine(confirmation_timeout_seconds=30)
    assert machine.start(DeliveryTask('a', 'b', 'home')) == (Navigate('a'),)
    assert machine.apply(NavSucceeded(), 1) == (WaitForGesture('pickup'),)
    assert machine.apply(ThumbUp(), 2) == (Navigate('b'),)

def test_no_pickup_delivery_starts_at_dropoff():
    assert DeliveryMachine(30).start(DeliveryTask(None, 'b', 'home')) == (Navigate('b'),)
~~~

- [ ] **Step 2: Run the failing state-machine test**

Run: pytest -q test/test_delivery_state_machine.py

Expected: FAIL because delivery.py is absent.

- [ ] **Step 3: Implement deterministic reducer**

Model IDLE, NAV_TO_PICKUP, WAIT_PICKUP_CONFIRM, NAV_TO_DROPOFF, PAUSED, WAIT_DROPOFF_CONFIRM, RETURN_HOME, CANCELED and FAILED. Fist/confirmation timeout requests cancellation then exactly one home goal after confirmed cleanup. Camera loss pauses only active navigation and never confirms a wait. Terminal events are no-ops.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_delivery_state_machine.py

Expected: PASS for happy path, no-pickup, pause/resume intent, timeout, fist, camera loss and backend failure.

~~~bash
git add tb4_voice_control/delivery.py test/test_delivery_state_machine.py
git commit -m "feat: add delivery state machine"
~~~

### Task 4: Asynchronous delivery coordinator and Nav2 cleanup

**Files:**
- Create: tb4_voice_control/delivery_coordinator.py
- Create: test/test_delivery_coordinator.py
- Modify: tb4_voice_control/nav2_backend.py only if bounded cleanup wait is missing

**Interfaces:**
- Consumes: Task 3 actions and backend execute(region, cancel_event, on_progress) -> RouteState, cleanup_state and wait_for_cleanup(timeout).
- Produces: DeliveryCoordinator.start(task) -> bool, on_gesture(event), on_camera_health(healthy), cancel(), wait(timeout), state, and on_state/on_progress/on_error callbacks.

- [ ] **Step 1: Write pending-cleanup tests with a blocking fake backend**

~~~python
def test_pause_waits_for_cleanup_before_resume_goal():
    coordinator, backend = coordinator_with_pending_cleanup()
    coordinator.start(DeliveryTask(None, 'b', 'home'))
    backend.wait_until_execute_entered()
    coordinator.on_gesture(GestureEvent.open_palm(1))
    coordinator.on_gesture(GestureEvent.thumb_up(2))
    assert backend.region_calls == ['b']
    backend.confirm_cleanup()
    assert wait_until(lambda: backend.region_calls == ['b', 'b'])
~~~

- [ ] **Step 2: Run failing coordinator tests**

Run: pytest -q test/test_delivery_coordinator.py

Expected: FAIL because the coordinator does not exist.

- [ ] **Step 3: Implement one owner for every delivery task**

Create one task worker, execute one region per backend call and pass gestures to the reducer through a condition. OPEN_PALM cancels the action, waits for QUIESCENT cleanup, then enters PAUSED. A later fresh THUMB_UP starts a new action for the interrupted region. Never issue a second backend call while cleanup is PENDING; force-aborted cleanup becomes locked failure with no home/resume dispatch.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_delivery_coordinator.py test/test_nav2_backend.py test/test_route_executor.py

Expected: PASS for pickup/dropoff/home, direct delivery, pause/resume, cancellation, timeout, camera loss and cleanup lockout.

~~~bash
git add tb4_voice_control/delivery_coordinator.py tb4_voice_control/nav2_backend.py test/test_delivery_coordinator.py
git commit -m "feat: coordinate delivery legs with Nav2 cleanup"
~~~

### Task 5: Runtime-controller integration

**Files:**
- Modify: tb4_voice_control/runtime_controller.py
- Modify: test/test_runtime_controller.py
- Modify: tb4_voice_control/route_executor.py only for a narrow shared lifecycle hook

**Interfaces:**
- Consumes: Intent.DELIVER and DeliveryCoordinator.
- Produces: process_text dispatches GO_TO, FROM_TO and DELIVER; cancel, wait, shutdown, is_busy and current listeners remain compatible; a new delivery_state listener publishes DeliveryState.

- [ ] **Step 1: Write runtime integration tests**

~~~python
def test_delivery_text_runs_pickup_dropoff_home(tmp_path):
    runtime, backend, events = delivery_runtime(tmp_path)
    runtime.process_text('giao hàng từ A đến B')
    assert wait_until(lambda: backend.calls == ['a'])
    runtime.on_gesture(GestureEvent.thumb_up(1))
    assert wait_until(lambda: backend.calls == ['a', 'b'])
    runtime.on_gesture(GestureEvent.thumb_up(2))
    assert wait_until(lambda: backend.calls == ['a', 'b', 'home'])
~~~

- [ ] **Step 2: Run failing runtime tests**

Run: pytest -q test/test_runtime_controller.py

Expected: FAIL because delivery intent is not dispatched.

- [ ] **Step 3: Add one shared admission gate**

Create the delivery coordinator with the same backend/regions, forward state/progress/errors and forbid normal navigation while delivery is live and vice versa. cancel and wait must select/join the active mode. Do not change existing listener payloads.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_runtime_controller.py test/test_command_parser.py test/test_route_executor.py

Expected: PASS; ordinary FROM_TO stays a normal two-leg route.

~~~bash
git add tb4_voice_control/runtime_controller.py tb4_voice_control/route_executor.py test/test_runtime_controller.py
git commit -m "feat: route delivery tasks through runtime controller"
~~~

### Task 6: Gesture protocol and temporal filter

**Files:**
- Create: tb4_voice_control/gesture_protocol.py
- Create: tb4_voice_control/gesture_filter.py
- Create: test/test_gesture_protocol.py
- Create: test/test_gesture_filter.py

**Interfaces:**
- Produces: GestureLabel, GestureEvent(label, sequence, monotonic_stamp, source_healthy), encode_event, decode_event, GestureEventGate.observe(label, now), and GestureFilter.update(...).

- [ ] **Step 1: Write failing edge/latch tests**

~~~python
def test_held_thumb_emits_once_until_release():
    gate = GestureEventGate(freshness_timeout=0.75)
    assert gate.observe(GestureLabel.THUMB_UP, 1.0).sequence == 1
    assert gate.observe(GestureLabel.THUMB_UP, 1.1) is None
    gate.observe(GestureLabel.NO_HAND, 1.2)
    assert gate.observe(GestureLabel.THUMB_UP, 1.3).sequence == 2
~~~

- [ ] **Step 2: Run the failing pure tests**

Run: pytest -q test/test_gesture_protocol.py test/test_gesture_filter.py

Expected: FAIL because gesture modules are absent.

- [ ] **Step 3: Implement the versioned event contract and selective Bài 6 port**

Use JSON version 1 with finite timestamp and positive sequence validation. Keep Bài 6 thresholds: thumb 0.55, general 0.75, stop 0.60 and hold 0.3 seconds. Port no Wave behavior or motion class. Unhealthy/stale events decode defensively but cannot be confirmation events.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_gesture_protocol.py test/test_gesture_filter.py

Expected: PASS for debounce, malformed JSON, duplicate suppression, release/re-arm and health/freshness.

~~~bash
git add tb4_voice_control/gesture_protocol.py tb4_voice_control/gesture_filter.py test/test_gesture_protocol.py test/test_gesture_filter.py
git commit -m "feat: add safe gesture event protocol"
~~~

### Task 7: Recognition-only MediaPipe ROS adapter

**Files:**
- Create: tb4_voice_control/gesture_recognition_node.py
- Create: config/gesture.yaml
- Create: requirements-gesture.txt
- Create: scripts/setup_gesture_venv.sh
- Create: scripts/run_gesture_recognition.sh
- Create: test/test_gesture_recognition_node.py
- Modify: setup.py, package.xml, .gitignore

**Interfaces:**
- Consumes: Task 6 protocol/filter and camera/model parameters.
- Produces: console script gesture_recognition and /detected_gesture std_msgs/String events only.

- [ ] **Step 1: Write fake-camera/fake-recognizer tests**

~~~python
def test_recognizer_publishes_only_versioned_gesture_events(fake_camera, fake_recognizer):
    node = GestureRecognitionNode(camera=fake_camera, recognizer=fake_recognizer)
    node.process_frame()
    assert decode_event(node.publisher.messages[-1]).label is GestureLabel.THUMB_UP
    assert not node.has_publisher('/cmd_vel')
~~~

- [ ] **Step 2: Run the failing node test**

Run: pytest -q test/test_gesture_recognition_node.py

Expected: FAIL because the adapter does not exist.

- [ ] **Step 3: Implement recognizer and isolated setup**

Reuse only V4L2 capture, official MediaPipe task API, mirror/overlay and model-download practices from tb4_hand_gesture. Allow injected camera/recognizer for tests. Publish an explicit unhealthy event before resource release on model/camera failure. Create .venv-gesture with system ROS packages, pinned requirements and model SHA-256 metadata; never use sudo.

- [ ] **Step 4: Verify and commit**

Run: pytest -q test/test_gesture_recognition_node.py test/test_install_assets.py test/test_package_identity.py

Expected: PASS; tests prove there is no /cmd_vel publisher.

~~~bash
git add tb4_voice_control/gesture_recognition_node.py config/gesture.yaml requirements-gesture.txt scripts/setup_gesture_venv.sh scripts/run_gesture_recognition.sh setup.py package.xml .gitignore test/test_gesture_recognition_node.py
git commit -m "feat: add recognition-only gesture node"
~~~

### Task 8: Gesture subscriber bridge and delivery UI

**Owner:** Antigravity UI track. Start only after local Tasks 5 and 6 are
reviewed clean and their public interfaces match the handoff document.

**Files:**
- Modify: tb4_voice_control/qt_workers.py
- Modify: tb4_voice_control/voice_app.py
- Modify: test/test_voice_app.py
- Create: test/test_gesture_runtime_bridge.py

**Interfaces:**
- Consumes: Task 6 events, RuntimeController.on_gesture(event), and delivery_state listener.
- Produces: ROS/Qt-safe subscriber bridge and visible delivery task/state labels.

- [ ] **Step 1: Write failing offscreen bridge/UI tests**

~~~python
def test_window_shows_waiting_pickup_and_pause(window):
    window._show_delivery_state(DeliveryState.WAIT_PICKUP_CONFIRM)
    assert 'xác nhận lấy hàng' in window.delivery_label.text().lower()
    window._show_delivery_state(DeliveryState.PAUSED)
    assert 'tạm dừng' in window.delivery_label.text().lower()
~~~

- [ ] **Step 2: Run failing UI tests**

Run: QT_QPA_PLATFORM=offscreen pytest -q test/test_voice_app.py test/test_gesture_runtime_bridge.py

Expected: FAIL because delivery label and bridge are absent.

- [ ] **Step 3: Implement defensive subscription and status rendering**

Keep the ROS subscription on the runtime/navigation side, never the widget or MediaPipe process. Reject stale, malformed and unhealthy messages, forward accepted edges to RuntimeController.on_gesture, and render Vietnamese pickup/dropoff wait, pause, returning-home, cancel and failure states. Preserve current microphone, ordinary navigation, cancel button and bounded shutdown behavior.

- [ ] **Step 4: Verify and commit**

Run: QT_QPA_PLATFORM=offscreen pytest -q test/test_voice_app.py test/test_gesture_runtime_bridge.py test/test_runtime_controller.py

Expected: PASS; typed Gemini/microphone errors and normal navigation remain intact.

~~~bash
git add tb4_voice_control/qt_workers.py tb4_voice_control/voice_app.py test/test_voice_app.py test/test_gesture_runtime_bridge.py
git commit -m "feat: display and consume delivery gesture states"
~~~

### Task 9: Launch integration, map setup and operator workflow

**Files:**
- Modify: launch/voice_navigation.launch.py, README.md, docs/DEMO.md, docs/TEST_MATRIX.md
- Modify: config/regions.yaml only after the operator creates a real home pose in Map Editor
- Create: test/test_delivery_launch.py

**Interfaces:**
- Produces: start_gesture, gesture_show_window, gesture_camera_index and gesture_model_path launch arguments, each with safe defaults.

- [ ] **Step 1: Write failing launch topology test**

~~~python
def test_launch_starts_recognizer_not_direct_motion_controller():
    description = generate_launch_description()
    assert has_argument(description, 'start_gesture')
    assert command_contains(description, 'run_gesture_recognition.sh')
    assert not command_contains(description, 'robot_behavior_node')
    assert not command_contains(description, 'emotion_controller_node')
~~~

- [ ] **Step 2: Run failing launch test**

Run: pytest -q test/test_delivery_launch.py

Expected: FAIL because gesture arguments are absent.

- [ ] **Step 3: Implement launch and documents**

Default start_gesture to false, then conditionally execute only the recognizer runner with explicit camera/config/model arguments. Document build, both venvs, Map Editor home creation, validation, Gazebo/Nav2 startup, undock, AMCL pose, voice/gesture launch, demo scenarios and publisher verification. Mark unrun hardware/video evidence PENDING.

- [ ] **Step 4: Create and validate the actual home region**

Run: ros2 run tb4_voice_control map_editor config/regions.yaml

Expected: operator creates a non-overlapping home polygon and free-space goal, saves it, then ros2 run tb4_voice_control validate_regions config/regions.yaml exits 0.

- [ ] **Step 5: Verify and commit**

Run: pytest -q test/test_delivery_launch.py test/test_install_assets.py && git diff --check

Expected: PASS; launch has no behavior/emotion /cmd_vel controller.

~~~bash
git add launch/voice_navigation.launch.py README.md docs/DEMO.md docs/TEST_MATRIX.md config/regions.yaml test/test_delivery_launch.py
git commit -m "feat: launch multimodal delivery workflow"
~~~

### Task 10: Full regression and honest Gazebo evidence

**Files:**
- Modify: PROJECT_STATUS.md, docs/TEST_MATRIX.md
- Create: docs/evidence/automated-proof-YYYY-MM-DD.txt

**Interfaces:**
- Produces: dated automated proof and a matrix distinguishing automated PASS, manual Gazebo PASS, live-Gemini-dependent PASS and PENDING hardware work.

- [ ] **Step 1: Run portable unit/UI suite**

Run:

~~~bash
source /opt/ros/humble/setup.bash
export PYTHONPATH=.:$PYTHONPATH
export QT_QPA_PLATFORM=offscreen
pytest -q
~~~

Expected: all non-optional tests pass; record exact totals.

- [ ] **Step 2: Run offline Gemini SDK contract test**

Run:

~~~bash
PYTHONPATH=.:$PYTHONPATH .venv-speech/bin/python -m pytest -q test/test_speech_sdk.py --run-speech-sdk
~~~

Expected: PASS with MockTransport/synthetic key only; do not transmit audio or store a real key.

- [ ] **Step 3: Run package build and test**

Run:

~~~bash
source /opt/ros/humble/setup.bash
colcon build --base-paths . --packages-select tb4_voice_control --symlink-install
colcon test --base-paths . --packages-select tb4_voice_control --event-handlers console_direct+
colcon test-result --verbose
~~~

Expected: zero errors/failures apart from explicitly documented skips.

- [ ] **Step 4: Record manual Gazebo acceptance without overstating results**

Exercise delivery A to B with two thumbs-up, one-point delivery to the laboratory, unknown-region rejection, open-palm pause/resume, fist cancellation/return home and camera-loss behavior. Run ros2 topic info /cmd_vel --verbose and record that no gesture/face controller is an extra publisher. Mark only observed scenarios PASS.

- [ ] **Step 5: Run hygiene checks and commit evidence**

Run:

~~~bash
git diff --check
git status --short
rg -n --hidden --glob '!.git/**' --glob '!.venv-*/*' 'AIza[0-9A-Za-z_-]{20,}|GEMINI_API_KEY=' .
~~~

Expected: no whitespace errors and no credential value. Stage only Task 10 evidence/status files.

~~~bash
git add PROJECT_STATUS.md docs/TEST_MATRIX.md docs/evidence/automated-proof-*.txt
git commit -m "test: record multimodal delivery acceptance"
~~~

## Self-Review

- **Spec coverage:** Tasks 1–2 cover config/command semantics; Tasks 3–5 cover FSM, Nav2 lifecycle and runtime admission; Tasks 6–8 cover gesture safety/UI; Task 9 covers launch/map setup; Task 10 covers evidence. Face/OAK-D/multi-stop are explicitly deferred.
- **Step scan:** Every task starts from a failing executable test, defines interfaces, runs a focused verification command and uses an isolated commit.
- **Type consistency:** VoiceCommand keeps source_id/destination_id for compatibility; DeliveryTask names them pickup/dropoff. GestureEvent is defined in Task 6, published in Task 7 and consumed in Tasks 4, 5 and 8. DeliveryCoordinator is the delivery backend owner.
- **Review Focus:** Every global risk has a named owning test task.
- **Proportion:** The plan fixes interfaces, tests and safety decisions without embedding production implementation.

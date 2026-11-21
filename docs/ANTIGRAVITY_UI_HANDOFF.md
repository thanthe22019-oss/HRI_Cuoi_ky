# Antigravity UI Handoff — TB4 Multimodal Delivery

## Objective

Implement only the PyQt/Qt bridge and visual status for the delivery flow in
the existing tb4_voice_control application. This is Task 8 of
docs/superpowers/plans/2026-11-21-multimodal-delivery.md.

## Required local-core interfaces

Begin after local core exposes:

- RuntimeController.process_text(text), cancel(), wait(timeout), shutdown()
  and on_gesture(event).
- Existing listeners: transcript, command, route, state, progress and error.
- New listener: delivery_state, carrying DeliveryState.
- GestureEvent JSON decoded through gesture_protocol; stale, malformed and
  source_healthy=false events must not reach RuntimeController.on_gesture.

If any named interface is unavailable, report the mismatch; do not invent a
parallel controller or edit the FSM/Nav2 implementation.

## Files in scope

- Modify: tb4_voice_control/qt_workers.py
- Modify: tb4_voice_control/voice_app.py
- Modify: test/test_voice_app.py
- Create: test/test_gesture_runtime_bridge.py

Do not modify delivery.py, delivery_coordinator.py, nav2_backend.py,
route_executor.py, command_parser.py, launch files, dependency scripts or
configuration files without returning the work to the local-core track.

## Required behavior

1. Add a ROS/Qt-safe gesture subscription bridge on the runtime/navigation
   side. It decodes the versioned gesture payload, rejects malformed, stale or
   unhealthy events, then calls RuntimeController.on_gesture only for accepted
   events.
2. Add read-only UI fields for delivery task and delivery state.
3. Render Vietnamese status for waiting pickup confirmation, waiting dropoff
   confirmation, controlled pause, returning home, cancellation and failure.
4. Preserve transcript, ordinary GO_TO/FROM_TO navigation, microphone
   push-to-talk, the current cancel button and bounded shutdown behavior.
5. The widget and bridge must never publish /cmd_vel, call BasicNavigator
   directly, instantiate MediaPipe or own a camera.

## Tests required before handoff back

Run:

~~~bash
QT_QPA_PLATFORM=offscreen pytest -q test/test_voice_app.py test/test_gesture_runtime_bridge.py test/test_runtime_controller.py
~~~

Add an offscreen test that checks WAIT_PICKUP_CONFIRM and PAUSED labels, and a
bridge test proving stale/malformed events are not forwarded. Report the exact
command result and changed files. Do not use a microphone, webcam, Gemini key,
Nav2 server or Gazebo in these tests.

## Acceptance checklist

- The UI shows delivery status without freezing.
- Holding a gesture produces at most the event behavior supplied by the local
  event gate; the UI must not synthesize gesture edges.
- Error display still includes typed RuntimeErrorInfo and valid-region help.
- Existing non-delivery UI tests stay green.

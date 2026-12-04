"""Qt queued-signal bridges for speech, gesture events, and runtime control."""

import math
import threading
import time

from PyQt5.QtCore import pyqtSignal, pyqtSlot, QObject, QThread, QTimer

from tb4_voice_control.audio_capture import AudioCaptureError
from tb4_voice_control.delivery_coordinator import GestureEvent
from tb4_voice_control.gesture_protocol import decode_event, GestureEventGate
from tb4_voice_control.speech import SpeechModelError


GESTURE_TOPIC = '/detected_gesture'


class GestureRuntimeBridge(QObject):
    """Decode /detected_gesture payloads and forward only fresh healthy edges."""

    gesture_accepted = pyqtSignal(object)

    def __init__(self, controller, *, node=None,
                 topic: str = GESTURE_TOPIC,
                 freshness_timeout: float | None = None,
                 clock=None,
                 event_gate: GestureEventGate | None = None,
                 message_type=None,
                 parent: QObject | None = None,
                 auto_subscribe: bool = True):
        """Configure the gesture event gate and optional ROS node subscription."""
        super().__init__(parent)
        self._controller = controller
        self.topic = topic
        self._node = node
        self._message_type = message_type
        self._clock = clock or time.monotonic
        if freshness_timeout is None:
            config = getattr(controller, 'delivery_config', None)
            freshness_timeout = getattr(
                config, 'gesture_timeout_seconds', 0.75)
        self._gate = event_gate or GestureEventGate(
            freshness_timeout=freshness_timeout)
        self._accepting = threading.Event()
        self._accepting.set()
        self._lock = threading.Lock()
        self._last_health_stamp: float | None = None
        self._camera_healthy = True
        self._subscription = None
        self._executor = None
        if auto_subscribe:
            self.start()

    @property
    def freshness_timeout(self) -> float:
        """Return the configured event freshness window in seconds."""
        return self._gate.freshness_timeout

    @property
    def subscription(self):
        """Return the underlying ROS subscription handle if attached."""
        return self._subscription

    def has_publisher(self, topic: str) -> bool:
        """Report that the bridge owns zero ROS publishers, including /cmd_vel."""
        return False

    @pyqtSlot()
    def start(self) -> None:
        """Create the ROS subscription on the owning worker thread if needed."""
        if not self._accepting.is_set():
            return
        with self._lock:
            if (not self._accepting.is_set()
                    or self._subscription is not None
                    or self._node is None
                    or not hasattr(self._node, 'create_subscription')):
                return
            if self._message_type is None:
                try:
                    from std_msgs.msg import String as resolved_type
                except Exception:  # noqa: B902 - optional ROS message import
                    resolved_type = str
            else:
                resolved_type = self._message_type
            self._subscription = self._node.create_subscription(
                resolved_type, self.topic, self.receive_message, 10)
            if not callable(getattr(self._node, 'spin_once', None)):
                from rclpy.executors import SingleThreadedExecutor

                self._executor = SingleThreadedExecutor()
                self._executor.add_node(self._node)

    @pyqtSlot(object)
    def receive_message(self, message) -> bool:
        """Decode one ROS String message or JSON payload and forward valid edges."""
        if not self._accepting.is_set():
            return False
        payload = getattr(message, 'data', message)
        if not isinstance(payload, str):
            return False
        try:
            decoded = decode_event(payload)
        except (TypeError, ValueError):
            return False
        now = self._clock()
        if (isinstance(now, bool) or not isinstance(now, (int, float))
                or not math.isfinite(now)):
            return False
        now_value = float(now)
        stamp_value = float(decoded.monotonic_stamp)
        with self._lock:
            if not self._accepting.is_set():
                return False
            age = now_value - stamp_value
            fresh = 0.0 <= age <= self._gate.freshness_timeout
            if not decoded.source_healthy:
                if fresh and (
                        self._last_health_stamp is None
                        or stamp_value >= self._last_health_stamp):
                    self._last_health_stamp = stamp_value
                    if self._camera_healthy:
                        self._camera_healthy = False
                        on_health = getattr(
                            self._controller, 'on_camera_health', None)
                        if callable(on_health):
                            on_health(False)
                return False
            accepted = self._gate.observe_event(decoded, now_value)
            if accepted is None:
                return False
            self._last_health_stamp = float(accepted.monotonic_stamp)
            if not self._camera_healthy:
                self._camera_healthy = True
                on_health = getattr(self._controller, 'on_camera_health', None)
                if callable(on_health):
                    on_health(True)
            coordinator_event = GestureEvent(
                label=accepted.label.value.lower(),
                timestamp=float(accepted.monotonic_stamp),
            )
        self._controller.on_gesture(coordinator_event)
        self.gesture_accepted.emit(coordinator_event)
        return True

    handle_message = receive_message
    on_message = receive_message
    process_message = receive_message
    receive_payload = receive_message
    __call__ = receive_message

    @pyqtSlot()
    def spin_once(self, timeout_sec: float = 0.0) -> None:
        """Spin the attached ROS subscription node non-blockingly when active."""
        if self._node is None or not self._accepting.is_set():
            return
        spin = getattr(self._node, 'spin_once', None)
        if callable(spin):
            spin(timeout_sec)
            return
        try:
            import rclpy

            if rclpy.ok() and self._executor is not None:
                self._executor.spin_once(timeout_sec=timeout_sec)
        except Exception:  # noqa: B902 - defensive ROS spin boundary
            pass

    def close_admission(self) -> None:
        """Stop admitting new gesture events during shutdown."""
        self._accepting.clear()

    @pyqtSlot()
    def close(self) -> None:
        """Stop admission and destroy any attached ROS subscription."""
        self._accepting.clear()
        with self._lock:
            subscription, self._subscription = self._subscription, None
        if (subscription is not None and self._node is not None
                and hasattr(self._node, 'destroy_subscription')):
            self._node.destroy_subscription(subscription)
        executor, self._executor = self._executor, None
        if executor is not None:
            executor.remove_node(self._node)
            executor.shutdown()

    detach = close


GestureSubscriptionBridge = GestureRuntimeBridge
GestureBridge = GestureRuntimeBridge


class SpeechWorker(QObject):
    """Own microphone and transcription operations on one dedicated QThread."""

    transcript = pyqtSignal(str)
    error = pyqtSignal(str, str)
    recording_changed = pyqtSignal(bool)

    def __init__(self, recorder, transcriber, sample_rate: int):
        """Retain adapters without touching audio or loading a model."""
        super().__init__()
        self._recorder = recorder
        self._transcriber = transcriber
        self._sample_rate = sample_rate
        self._recording = False
        self._accepting = threading.Event()
        self._accepting.set()

    def close_admission(self):
        """Reject queued starts before the UI begins bounded shutdown."""
        self._accepting.clear()

    @pyqtSlot()
    def start_recording(self):
        """Start push-to-talk capture and publish typed device failures."""
        if self._recording or not self._accepting.is_set():
            return
        try:
            self._recorder.start()
        except Exception as error:  # noqa: B902 - device adapter boundary
            self.error.emit('microphone_error', str(error))
            return
        self._recording = True
        self.recording_changed.emit(True)

    @pyqtSlot()
    def stop_and_transcribe(self):
        """Stop capture, run inference, then emit only the resulting text."""
        if not self._recording:
            return
        if not self._accepting.is_set():
            try:
                self._recorder.stop()
            except Exception:  # noqa: B902 - shutdown owns final cleanup
                pass
            self._recording = False
            self.recording_changed.emit(False)
            return
        try:
            samples = self._recorder.stop()
            self._recording = False
            self.recording_changed.emit(False)
            result = self._transcriber.transcribe(samples, self._sample_rate)
        except AudioCaptureError as error:
            self._recording = False
            self.recording_changed.emit(False)
            self.error.emit('microphone_error', str(error))
            return
        except SpeechModelError as error:
            self.error.emit('model_error', str(error))
            return
        except Exception as error:  # noqa: B902 - injected speech boundary
            self.error.emit('speech_error', str(error))
            return
        if self._accepting.is_set():
            self.transcript.emit(result.text)

    @pyqtSlot()
    def shutdown(self):
        """Close an active stream without starting transcription, then stop."""
        self._accepting.clear()
        if self._recording:
            try:
                self._recorder.stop()
            except Exception:  # noqa: B902 - cleanup must still finish
                pass
            self._recording = False
            self.recording_changed.emit(False)
        QThread.currentThread().quit()


class NavigationWorker(QObject):
    """Run command admission and ROS gesture bridging off the UI thread."""

    transcript = pyqtSignal(str)
    command = pyqtSignal(object)
    route = pyqtSignal(object)
    state = pyqtSignal(object)
    progress = pyqtSignal(object)
    error = pyqtSignal(object)
    delivery_state = pyqtSignal(object)

    def __init__(self, controller, *, gesture_node=None,
                 freshness_timeout: float | None = None, clock=None,
                 spin_interval_ms: int = 20):
        """Subscribe to controller events and own the child gesture bridge."""
        super().__init__()
        self._controller = controller
        self._gesture_node = gesture_node
        self._accepting = threading.Event()
        self._accepting.set()
        self.gesture_bridge = GestureRuntimeBridge(
            controller, node=gesture_node,
            freshness_timeout=freshness_timeout, clock=clock,
            parent=self, auto_subscribe=False)
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(max(1, int(spin_interval_ms)))
        self._spin_timer.timeout.connect(self.spin_ros_once)
        self._unsubscribe = [
            controller.add_listener('transcript', self.transcript.emit),
            controller.add_listener('command', self.command.emit),
            controller.add_listener('route', self.route.emit),
            controller.add_listener('state', self.state.emit),
            controller.add_listener('progress', self.progress.emit),
            controller.add_listener('error', self.error.emit),
        ]
        if 'delivery_state' in getattr(controller, 'EVENTS', ()):
            self._unsubscribe.append(
                controller.add_listener(
                    'delivery_state', self.delivery_state.emit))

    @pyqtSlot()
    def start(self) -> None:
        """Initialize the ROS subscription and spin timer on the worker thread."""
        if not self._accepting.is_set():
            return
        self.gesture_bridge.start()
        if self._gesture_node is not None and not self._spin_timer.isActive():
            self._spin_timer.start()

    @pyqtSlot()
    def spin_ros_once(self) -> None:
        """Spin the attached gesture ROS node on the navigation worker thread."""
        if self._accepting.is_set():
            self.gesture_bridge.spin_once()

    @pyqtSlot(str)
    def process_text(self, text):
        """Send typed and transcribed text through the same controller API."""
        if self._accepting.is_set():
            self._controller.process_text(text)

    @pyqtSlot(object, str)
    def process_command(self, command, text):
        """Send an explicitly confirmed command to the runtime."""
        if self._accepting.is_set():
            self._controller.process_command(command, text)

    @pyqtSlot(object)
    def receive_gesture(self, message) -> bool:
        """Forward a ROS gesture message or JSON string through the event gate."""
        if not self._accepting.is_set():
            return False
        return self.gesture_bridge.receive_message(message)

    handle_gesture = receive_gesture
    on_gesture_message = receive_gesture
    process_gesture = receive_gesture

    @pyqtSlot()
    def cancel(self):
        """Request cooperative cancellation without waiting or calling Nav2."""
        self._controller.cancel()

    @pyqtSlot(str, str)
    def report_error(self, code, message):
        """Route adapter errors through the controller's typed channel."""
        if self._accepting.is_set():
            self._controller.report_error(code, message)

    def close_admission(self):
        """Synchronize with controller planning and reject queued commands."""
        self._accepting.clear()
        self.gesture_bridge.close_admission()
        self._controller.close_admission()

    @pyqtSlot()
    def shutdown(self) -> None:
        """Stop the worker spin timer, close the bridge, and quit the thread."""
        self._accepting.clear()
        if self._spin_timer.isActive():
            self._spin_timer.stop()
        self.gesture_bridge.close()
        current_thread = QThread.currentThread()
        if current_thread is self.thread():
            current_thread.quit()

    def detach(self):
        """Disconnect controller callbacks during bounded window shutdown."""
        self.gesture_bridge.close()
        callbacks, self._unsubscribe = self._unsubscribe, []
        for unsubscribe in callbacks:
            unsubscribe()

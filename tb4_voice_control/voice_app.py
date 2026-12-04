"""Vietnamese push-to-talk runtime window for semantic Nav2 navigation."""

import argparse
from pathlib import Path
import sys
import threading

from PyQt5.QtCore import pyqtSignal, QThread, QTimer
from PyQt5.QtWidgets import (
    QApplication, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QTextEdit, QVBoxLayout, QWidget)

from tb4_voice_control.audio_capture import AudioRecorder
from tb4_voice_control.command_parser import CommandError, Intent, parse_command
from tb4_voice_control.delivery import DeliveryState, DeliveryTask
from tb4_voice_control.delivery_config import load_delivery_config
from tb4_voice_control.intent_planner import (
    GeminiIntentPlanner, IntentServiceError, IntentValidationError)
from tb4_voice_control.map_model import load_occupancy_map
from tb4_voice_control.qt_workers import NavigationWorker, SpeechWorker
from tb4_voice_control.region_validation import validate_semantic_map
from tb4_voice_control.regions import load_regions
from tb4_voice_control.route_executor import LegProgress
from tb4_voice_control.runtime_controller import (
    RuntimeController, RuntimeErrorInfo, RuntimeState)
from tb4_voice_control.speech import GeminiTranscriber
import yaml


class VoiceControlWindow(QMainWindow):
    """Display command stages while keeping external work off the UI thread."""

    start_recording_requested = pyqtSignal()
    stop_recording_requested = pyqtSignal()
    text_requested = pyqtSignal(str)
    gesture_requested = pyqtSignal(object)
    cancel_requested = pyqtSignal()
    adapter_error = pyqtSignal(str, str)
    speech_shutdown_requested = pyqtSignal()
    navigation_shutdown_requested = pyqtSignal()
    confirmed_command = pyqtSignal(object, str)
    intent_result = pyqtSignal(int, str, object, str)
    force_abort_finished = pyqtSignal(int, bool)

    def __init__(self, controller: RuntimeController, recorder, transcriber, *,
                 sample_rate: int = 16000,
                 connection_status: str = 'Nav2 chưa kiểm tra',
                 speech_status: str = 'Gemini API chưa kiểm tra', shutdown_ros=None,
                 shutdown_timeout_ms: int = 2000, gesture_node=None,
                 intent_planner=None):
        """Construct widgets and two worker loops with injected adapters."""
        super().__init__()
        self._controller = controller
        self._intent_planner = intent_planner
        self._intent_epoch = 0
        self._intent_pending = False
        self._intent_inflight = False
        self._shutdown_ros = shutdown_ros or (lambda: None)
        self._shutdown_timeout_ms = max(1, int(shutdown_timeout_ms))
        self._shutdown_started = False
        self._shutdown_done = False
        self._shutdown_retry_pending = False
        self._cleanup_epoch = 0
        self._force_abort_epoch = None
        self._runtime_state = RuntimeState.IDLE
        self._delivery_state = DeliveryState.IDLE
        self._region_names = {
            region.id: region.name
            for region in controller.semantic_map.regions
        }
        self.setWindowTitle('TurtleBot 4 — Điều hướng bằng giọng nói')
        self.resize(760, 680)

        self.connection_label = QLabel(connection_status)
        self.speech_label = QLabel(speech_status)
        self.intent_service_label = QLabel('Gemini hiểu lệnh: chưa kiểm tra')
        self.intent_service_label.setWordWrap(True)
        self.transcript_view = QTextEdit()
        self.transcript_view.setReadOnly(True)
        self.transcript_view.setPlaceholderText(
            'Bản ghi giọng nói sẽ xuất hiện ở đây')
        self.intent_label = QLabel('Chưa có lệnh')
        self.delivery_task_label = QLabel('Chưa có nhiệm vụ giao hàng')
        self.delivery_task_label.setWordWrap(True)
        self.task_label = self.delivery_task_label
        self.delivery_label = QLabel('Sẵn sàng giao hàng')
        self.delivery_label.setWordWrap(True)
        self.delivery_state_label = self.delivery_label
        self.route_list = QLabel('Chưa có lộ trình')
        self.route_list.setWordWrap(True)
        self.leg_label = QLabel('Chưa có chặng đang chạy')
        self.progress_label = QLabel('Chưa có phản hồi Nav2')
        self.status_label = QLabel('Sẵn sàng nhận lệnh')
        self.error_label = QLabel('')
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet('color: #b00020;')
        self.valid_regions_label = QLabel(
            ', '.join(controller.valid_region_names))
        self.valid_regions_label.setWordWrap(True)

        self.record_button = QPushButton('Giữ để nói')
        self.text_input = QLineEdit()
        self.text_input.setPlaceholderText('Ví dụ: Đi đến phòng thí nghiệm')
        self.send_button = QPushButton('Gửi lệnh văn bản')
        self.cancel_button = QPushButton('Hủy lộ trình')
        self.cancel_button.setEnabled(False)
        self.force_abort_button = QPushButton('Buộc dừng chờ Nav2')
        self.force_abort_button.hide()

        root = QWidget()
        layout = QVBoxLayout(root)
        status_group = QGroupBox('Trạng thái hệ thống')
        status_form = QFormLayout(status_group)
        status_form.addRow('Kết nối:', self.connection_label)
        status_form.addRow('Nhận dạng:', self.speech_label)
        status_form.addRow('Phân tích lệnh:', self.intent_service_label)
        status_form.addRow('Khu vực hợp lệ:', self.valid_regions_label)
        layout.addWidget(status_group)
        layout.addWidget(QLabel('Transcript'))
        layout.addWidget(self.transcript_view)
        command_group = QGroupBox('Lệnh và lộ trình')
        command_form = QFormLayout(command_group)
        command_form.addRow('Intent:', self.intent_label)
        command_form.addRow('Nhiệm vụ giao hàng:', self.delivery_task_label)
        command_form.addRow('Trạng thái giao hàng:', self.delivery_label)
        command_form.addRow('Hàng đợi:', self.route_list)
        command_form.addRow('Chặng hiện tại:', self.leg_label)
        command_form.addRow('Tiến độ:', self.progress_label)
        command_form.addRow('Kết quả:', self.status_label)
        command_form.addRow('Lỗi:', self.error_label)
        layout.addWidget(command_group)
        controls = QHBoxLayout()
        controls.addWidget(self.record_button)
        controls.addWidget(self.cancel_button)
        controls.addWidget(self.force_abort_button)
        layout.addLayout(controls)
        text_controls = QHBoxLayout()
        text_controls.addWidget(self.text_input, 1)
        text_controls.addWidget(self.send_button)
        layout.addLayout(text_controls)
        self.setCentralWidget(root)

        self._speech_thread = QThread(self)
        self._speech_worker = SpeechWorker(recorder, transcriber, sample_rate)
        self._speech_worker.moveToThread(self._speech_thread)
        self.start_recording_requested.connect(
            self._speech_worker.start_recording)
        self.stop_recording_requested.connect(
            self._speech_worker.stop_and_transcribe)
        self.speech_shutdown_requested.connect(self._speech_worker.shutdown)
        self._speech_worker.transcript.connect(self.text_requested.emit)
        self._speech_worker.error.connect(self.adapter_error.emit)
        self._speech_worker.recording_changed.connect(self._recording_changed)
        self._speech_thread.start()

        self._navigation_thread = QThread(self)
        self._navigation_worker = NavigationWorker(
            controller, gesture_node=gesture_node)
        self.gesture_bridge = self._navigation_worker.gesture_bridge
        self._navigation_worker.moveToThread(self._navigation_thread)
        self._navigation_thread.started.connect(self._navigation_worker.start)
        if intent_planner is None:
            self.text_requested.connect(self._navigation_worker.process_text)
        else:
            self.text_requested.connect(self._start_intent)
        self.intent_result.connect(self._finish_intent)
        self.confirmed_command.connect(self._navigation_worker.process_command)
        self.gesture_requested.connect(self._navigation_worker.receive_gesture)
        self.cancel_requested.connect(self._navigation_worker.cancel)
        self.adapter_error.connect(self._navigation_worker.report_error)
        self.navigation_shutdown_requested.connect(
            self._navigation_worker.shutdown)
        self._navigation_worker.transcript.connect(self._show_transcript)
        self._navigation_worker.command.connect(self._show_command)
        self._navigation_worker.route.connect(self._show_route)
        self._navigation_worker.state.connect(self._show_state)
        self._navigation_worker.progress.connect(self._show_progress)
        self._navigation_worker.error.connect(self._show_error)
        self._navigation_worker.delivery_state.connect(
            self._show_delivery_state)
        self._navigation_thread.start()

        self.record_button.pressed.connect(self.start_recording_requested.emit)
        self.record_button.released.connect(self.stop_recording_requested.emit)
        self.send_button.clicked.connect(self._submit_text)
        self.text_input.returnPressed.connect(self._submit_text)
        self.cancel_button.clicked.connect(self._cancel)
        self.force_abort_button.clicked.connect(self._force_abort)
        self.force_abort_finished.connect(self._force_abort_finished)

    def _force_abort(self):
        epoch = self._cleanup_epoch
        if QMessageBox.warning(
                self, 'Chưa xác nhận hủy',
                'Nav2 chưa xác nhận hủy từ xa. Buộc dừng sẽ khóa điều hướng '
                'trong phiên này. Tiếp tục?',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if (epoch != self._cleanup_epoch
                or self._controller.state is not RuntimeState.CLEANING):
            return
        self._force_abort_epoch = epoch
        self.force_abort_button.setEnabled(False)

        def abort():
            result = self._controller.force_abort_cleanup()
            self.force_abort_finished.emit(epoch, result)

        threading.Thread(target=abort, daemon=True).start()

    def _force_abort_finished(self, epoch, aborted):
        if self._force_abort_epoch == epoch:
            self._force_abort_epoch = None
        if (not aborted and epoch == self._cleanup_epoch
                and self._controller.state is RuntimeState.CLEANING):
            self.force_abort_button.setEnabled(True)

    def _submit_text(self):
        self.text_requested.emit(self.text_input.text())

    def _cancel(self):
        if self._intent_pending:
            self._intent_epoch += 1
            self._intent_pending = False
            self.status_label.setText('Đã hủy lệnh.')
            self._refresh_controls()
        else:
            self.cancel_requested.emit()

    def _start_intent(self, text):
        if self._shutdown_started or self._intent_inflight or self._controller.is_busy:
            return
        text = str(text or '').strip()
        if not text:
            self.adapter_error.emit('empty_transcript', 'Không nhận được câu lệnh.')
            return
        self._intent_epoch += 1
        epoch = self._intent_epoch
        self._intent_pending = True
        self._intent_inflight = True
        self._show_transcript(text)
        self.status_label.setText('Đang phân tích câu lệnh...')
        self._refresh_controls()

        def infer():
            try:
                command = self._intent_planner.plan(text, self._controller.semantic_map)
                kind = 'proposal'
            except IntentServiceError as error:
                command, kind = error.category, 'fallback'
            except IntentValidationError:
                command, kind = None, 'invalid'
            except Exception:
                command, kind = None, 'invalid'
            try:
                self.intent_result.emit(epoch, text, command, kind)
            except RuntimeError:
                pass  # Window was destroyed while the request was in flight.

        threading.Thread(target=infer, daemon=True).start()

    def _finish_intent(self, epoch, text, command, kind):
        self._intent_inflight = False
        if self._shutdown_started or epoch != self._intent_epoch:
            if not self._shutdown_started:
                self._refresh_controls()
            return
        self._intent_pending = False
        self._refresh_controls()
        if kind == 'fallback':
            descriptions = {
                'setup': 'thiếu key hoặc chưa cài SDK',
                'authentication': 'key hoặc quyền truy cập',
                'quota': 'quota hoặc giới hạn yêu cầu',
                'model': 'model không khả dụng',
                'timeout': 'hết thời gian chờ',
                'network': 'lỗi kết nối mạng',
                'unavailable': 'dịch vụ không khả dụng',
            }
            reason = descriptions.get(command, descriptions['unavailable'])
            self.intent_service_label.setText(f'Dự phòng: {reason}; kiểm tra Gemini.')
            try:
                command = parse_command(text, self._controller.semantic_map)
            except CommandError as error:
                self.adapter_error.emit(error.code, str(error))
                return
            kind = 'fallback_proposal'
        if kind != 'proposal':
            if kind != 'fallback_proposal':
                self.intent_service_label.setText('Gemini: kết quả không hợp lệ.')
                self.adapter_error.emit('invalid_command',
                                        'Không hiểu rõ lệnh hoặc khu vực; vui lòng nói lại.')
                return
        else:
            self.intent_service_label.setText('Gemini: phân tích lệnh thành công.')
        source = self._region_names.get(command.source_id, command.source_id or 'vị trí hiện tại')
        destination = self._region_names.get(command.destination_id, command.destination_id)
        response = QMessageBox.question(
            self, 'Xác nhận lệnh',
            f'{"Bộ lệnh dự phòng" if kind == "fallback_proposal" else "Gemini"}\n'
            f'{command.intent.value}\nTừ: {source}\nĐến: {destination}\nThực hiện?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if (response == QMessageBox.Yes and not self._shutdown_started
                and epoch == self._intent_epoch):
            self.confirmed_command.emit(command, text)
        else:
            self.status_label.setText('Đã hủy lệnh.')

    def _recording_changed(self, recording):
        label = 'Thả để nhận dạng' if recording else 'Giữ để nói'
        self.record_button.setText(label)
        if recording:
            self.status_label.setText('Đang thu âm...')

    def _show_transcript(self, text):
        self.transcript_view.setPlainText(text)
        self.error_label.clear()

    def _show_command(self, command):
        destination = self._region_names.get(command.destination_id,
                                             command.destination_id)
        if command.intent is Intent.GO_TO:
            text = f'GO_TO — đi đến {destination}'
        elif command.intent is Intent.DELIVER:
            home_id = getattr(
                getattr(self._controller, 'delivery_config', None),
                'home_region_id', 'home')
            if command.source_id is not None:
                source = self._region_names.get(
                    command.source_id, command.source_id)
                text = f'DELIVER — giao hàng từ {source} đến {destination}'
            else:
                text = f'DELIVER — giao hàng đến {destination}'
            self._show_delivery_task(
                DeliveryTask(command.source_id, command.destination_id, home_id))
        else:
            source = self._region_names.get(
                command.source_id, command.source_id)
            text = f'FROM_TO — từ {source} đến {destination}'
        self.intent_label.setText(text)

    def _show_delivery_task(self, task: DeliveryTask | None):
        if task is None:
            self.delivery_task_label.setText('Chưa có nhiệm vụ giao hàng')
            return
        dropoff = self._region_names.get(task.dropoff_id, task.dropoff_id)
        home = self._region_names.get(task.home_id, task.home_id)
        if task.pickup_id is not None:
            pickup = self._region_names.get(task.pickup_id, task.pickup_id)
            text = f'Lấy hàng: {pickup} → Giao hàng: {dropoff} → Về: {home}'
        else:
            text = f'Giao hàng: {dropoff} → Về: {home}'
        self.delivery_task_label.setText(text)

    def _show_route(self, route):
        names = [self._region_names.get(identifier, identifier)
                 for identifier in route]
        text = ' → '.join(names) if names else 'Robot đã ở đích'
        self.route_list.setText(text)

    def _show_progress(self, progress: LegProgress):
        name = self._region_names.get(progress.region_id, progress.region_id)
        self.leg_label.setText(
            f'{progress.leg_index}/{progress.leg_count}: {name}')
        details = []
        if progress.distance_remaining is not None:
            details.append(f'còn {progress.distance_remaining:.2f} m')
        if progress.elapsed_seconds is not None:
            details.append(f'{progress.elapsed_seconds:.1f} s')
        self.progress_label.setText(
            ' — '.join(details) or 'Đang gửi goal tới Nav2')

    def _refresh_controls(self):
        delivery_active = self._delivery_state in (
            DeliveryState.NAV_TO_PICKUP,
            DeliveryState.WAIT_PICKUP_CONFIRM,
            DeliveryState.NAV_TO_DROPOFF,
            DeliveryState.PAUSED,
            DeliveryState.WAIT_DROPOFF_CONFIRM,
            DeliveryState.RETURN_HOME,
        )
        navigating = (
            self._runtime_state is RuntimeState.NAVIGATING or delivery_active)
        busy = (navigating or self._intent_inflight or self._runtime_state is RuntimeState.CLEANING
                or self._shutdown_started or self._controller.navigation_disabled)
        self.record_button.setEnabled(not busy)
        self.text_input.setEnabled(not busy)
        self.send_button.setEnabled(not busy)
        self.cancel_button.setEnabled(
            (navigating or self._intent_pending) and not self._shutdown_started)
        self.force_abort_button.setVisible(
            self._runtime_state is RuntimeState.CLEANING)

    def _show_state(self, state: RuntimeState):
        self._runtime_state = state
        if state is RuntimeState.CLEANING:
            self._cleanup_epoch += 1
            self.force_abort_button.setEnabled(True)
        self._refresh_controls()
        labels = {
            RuntimeState.IDLE: 'Sẵn sàng nhận lệnh',
            RuntimeState.NAVIGATING: 'Robot đang di chuyển',
            RuntimeState.CLEANING: 'Đang chờ Nav2 xác nhận xử lý hủy',
            RuntimeState.SUCCEEDED: 'Điều hướng thành công',
            RuntimeState.CANCELED: 'Đã hủy lộ trình',
            RuntimeState.ERROR: 'Có lỗi — chưa gửi thêm goal',
        }
        self.status_label.setText(labels[state])

    def _show_delivery_state(self, state: DeliveryState):
        self._delivery_state = state
        labels = {
            DeliveryState.IDLE: 'Sẵn sàng giao hàng',
            DeliveryState.NAV_TO_PICKUP: 'Đang di chuyển đến điểm lấy hàng',
            DeliveryState.WAIT_PICKUP_CONFIRM: (
                'Đang chờ xác nhận lấy hàng (THUMB_UP)'),
            DeliveryState.NAV_TO_DROPOFF: 'Đang di chuyển đến điểm giao hàng',
            DeliveryState.PAUSED: (
                'Đã tạm dừng có kiểm soát — chờ THUMB_UP để tiếp tục'),
            DeliveryState.WAIT_DROPOFF_CONFIRM: (
                'Đang chờ xác nhận nhận hàng / giao hàng (THUMB_UP)'),
            DeliveryState.RETURN_HOME: 'Đang về home (trạm chờ)',
            DeliveryState.CANCELED: 'Đã hủy nhiệm vụ giao hàng',
            DeliveryState.FAILED: 'Lỗi giao hàng — nhiệm vụ thất bại',
        }
        label = labels[state]
        self.delivery_label.setText(label)
        self.status_label.setText(label)
        self._refresh_controls()

    def _show_error(self, error: RuntimeErrorInfo):
        valid = ', '.join(error.valid_regions)
        suffix = f' Khu vực hợp lệ: {valid}.' if valid else ''
        self.error_label.setText(f'[{error.code}] {error.message}{suffix}')

    def shutdown(self):
        """Stop admission and finalize only after every owned worker exits."""
        if self._shutdown_done:
            return True
        if not self._shutdown_started:
            self._shutdown_started = True
            self._intent_epoch += 1
            self._intent_pending = False
            self.record_button.setEnabled(False)
            self.text_input.setEnabled(False)
            self.send_button.setEnabled(False)
            self.cancel_button.setEnabled(False)
            self._speech_worker.close_admission()
            self._navigation_worker.close_admission()
            self.speech_shutdown_requested.emit()
            self.navigation_shutdown_requested.emit()
            self._controller.cancel()
        return self._try_finish_shutdown(wait=True)

    def _try_finish_shutdown(self, *, wait=False):
        """Use bounded waits, deferring close until all owned work is gone."""
        if self._shutdown_done:
            return True
        wait_seconds = self._shutdown_timeout_ms / 1000.0 if wait else 0.0
        wait_ms = self._shutdown_timeout_ms if wait else 0
        route_stopped = self._controller.wait(wait_seconds)
        navigation_stopped = (
            not self._navigation_thread.isRunning()
            or self._navigation_thread.wait(wait_ms))
        speech_stopped = (
            not self._speech_thread.isRunning()
            or self._speech_thread.wait(wait_ms))
        if route_stopped and navigation_stopped and speech_stopped:
            self._navigation_worker.detach()
            self._shutdown_done = True
            self._shutdown_retry_pending = False
            self._shutdown_ros()
            return True
        self.status_label.setText(
            'Đang chờ tác vụ nền dừng an toàn trước khi đóng...')
        if not self._shutdown_retry_pending:
            self._shutdown_retry_pending = True
            QTimer.singleShot(20, self._retry_shutdown)
        return False

    def _retry_shutdown(self):
        self._shutdown_retry_pending = False
        if self._shutdown_done:
            return
        if self._try_finish_shutdown():
            self.close()

    def closeEvent(self, event):
        """Clean up the process before accepting window close."""
        if self.shutdown():
            event.accept()
        else:
            event.ignore()


def _default_config_path(filename):
    """Resolve installed data first and retain source-checkout usability."""
    try:
        from ament_index_python.packages import get_package_share_directory

        share = Path(get_package_share_directory('tb4_voice_control'))
        return share / 'config' / filename
    except Exception:  # noqa: B902 - source checkout fallback
        return Path(__file__).resolve().parents[1] / 'config' / filename


def _parse_runtime_arguments(argv=None):
    """Parse application options while preserving ROS arguments for rclpy."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regions', type=Path,
                        default=_default_config_path('regions.yaml'))
    parser.add_argument('--voice-config', type=Path,
                        default=_default_config_path('voice.yaml'))
    parser.add_argument('--delivery-config', type=Path,
                        default=_default_config_path('delivery.yaml'))
    ros_arguments = (list(sys.argv) if argv is None
                     else [sys.argv[0], *argv])
    from rclpy.utilities import remove_ros_args

    application_arguments = remove_ros_args(ros_arguments)[1:]
    return parser.parse_args(application_arguments), ros_arguments


def _validate_runtime_map(semantic_map, occupancy):
    issues = validate_semantic_map(semantic_map, occupancy)
    if issues:
        details = '; '.join(f'{issue.region_id or "map"}: {issue.code}: {issue.message}'
                            for issue in issues)
        raise ValueError(f'Invalid region configuration: {details}')


def main(argv=None):
    """Initialize ROS and speech only for the console runtime."""
    arguments, ros_arguments = _parse_runtime_arguments(argv)
    delivery_config = load_delivery_config(getattr(
        arguments, 'delivery_config', _default_config_path('delivery.yaml')))
    semantic_map = load_regions(arguments.regions)
    occupancy = load_occupancy_map(semantic_map.map_yaml)
    _validate_runtime_map(semantic_map, occupancy)
    with arguments.voice_config.open(encoding='utf-8') as stream:
        config = yaml.safe_load(stream) or {}
    if config.get('provider') != 'gemini':
        raise ValueError('Speech provider must be exactly gemini')

    import rclpy
    from tb4_voice_control.nav2_backend import BasicNavigatorBackend

    rclpy.init(args=ros_arguments)
    backend = BasicNavigatorBackend(frame_id=semantic_map.frame_id)
    controller = RuntimeController(
        semantic_map, occupancy, backend, delivery_config=delivery_config)
    intent_planner = GeminiIntentPlanner(
        model=str(config.get('intent_model', 'gemini-flash-lite-latest')),
        timeout=float(config.get('intent_timeout_seconds', 15)))
    gesture_node = (
        rclpy.create_node('tb4_voice_control_gesture_bridge')
        if rclpy.ok() else None)
    recorder = AudioRecorder(
        sample_rate=int(config.get('sample_rate', 16000)),
        max_record_seconds=float(config.get('max_record_seconds', 15)),
    )
    transcriber = GeminiTranscriber(
        model=str(config.get('model', 'gemini-3.5-transcribe')),
        language=str(config.get('language', 'vi')),
        request_timeout_seconds=float(config.get('request_timeout_seconds', 120.0)),
    )
    app = QApplication.instance() or QApplication([sys.argv[0]])
    closed = False

    def shutdown_ros():
        nonlocal closed
        if closed:
            return
        closed = True
        if gesture_node is not None:
            gesture_node.destroy_node()
        backend.navigator.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

    window_kwargs = {
        'sample_rate': recorder.sample_rate,
        'connection_status': 'Nav2: chờ localization / action server',
        'speech_status': f'Gemini API — {transcriber.model}',
        'shutdown_ros': shutdown_ros,
        'intent_planner': intent_planner,
    }
    if gesture_node is not None:
        window_kwargs['gesture_node'] = gesture_node
    window = VoiceControlWindow(
        controller, recorder, transcriber, **window_kwargs)
    window.show()
    result = app.exec_()
    window.shutdown()
    return result


if __name__ == '__main__':
    raise SystemExit(main())

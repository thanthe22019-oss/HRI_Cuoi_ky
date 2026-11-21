"""A deterministic, ROS-free reducer for one delivery task."""

from dataclasses import dataclass
from enum import Enum
import math


class DeliveryState(Enum):
    """The lifecycle of the single delivery task owned by a machine."""

    IDLE = 'idle'
    NAV_TO_PICKUP = 'nav_to_pickup'
    WAIT_PICKUP_CONFIRM = 'wait_pickup_confirm'
    NAV_TO_DROPOFF = 'nav_to_dropoff'
    PAUSED = 'paused'
    WAIT_DROPOFF_CONFIRM = 'wait_dropoff_confirm'
    RETURN_HOME = 'return_home'
    CANCELED = 'canceled'
    FAILED = 'failed'


@dataclass(frozen=True)
class DeliveryTask:
    """The already-validated semantic regions for a delivery."""

    pickup_id: str | None
    dropoff_id: str
    home_id: str


class DeliveryEvent:
    """Marker base class for inputs accepted by :class:`DeliveryMachine`."""


class NavSucceeded(DeliveryEvent):
    """The current navigation action reached its goal."""


class NavFailed(DeliveryEvent):
    """The current navigation action failed irrecoverably."""


class NavCanceled(DeliveryEvent):
    """The requested navigation cancellation has completed cleanup."""


class ThumbUp(DeliveryEvent):
    """A valid, fresh confirmation gesture."""


class OpenPalm(DeliveryEvent):
    """A valid pause gesture."""


class ClosedFist(DeliveryEvent):
    """A valid task cancellation gesture."""


class CameraLost(DeliveryEvent):
    """The gesture camera is no longer healthy."""


class ConfirmationTimedOut(DeliveryEvent):
    """The coordinator observed a confirmation deadline expiry."""


class Tick(DeliveryEvent):
    """Ask the reducer to evaluate its recorded confirmation deadline."""


class DeliveryAction:
    """Marker base class for reducer outputs consumed by a coordinator."""


@dataclass(frozen=True)
class Navigate(DeliveryAction):
    """Dispatch a fresh Nav2 goal for ``region_id``."""

    region_id: str


@dataclass(frozen=True)
class ResumeNavigation(DeliveryAction):
    """Dispatch a replacement goal after a controlled pause."""

    region_id: str


@dataclass(frozen=True)
class WaitForGesture(DeliveryAction):
    """Expose the stage that is waiting for a confirmation gesture."""

    stage: str


@dataclass(frozen=True)
class PauseNavigation(DeliveryAction):
    """Request cancellation of the active leg in preparation for a pause."""


@dataclass(frozen=True)
class CancelNavigation(DeliveryAction):
    """Request cancellation and wait for cleanup before returning home."""


class DeliveryMachine:
    """Reduce delivery events without any ROS, clock, or I/O dependency."""

    def __init__(self, confirmation_timeout_seconds: float):
        if (isinstance(confirmation_timeout_seconds, bool)
                or not isinstance(confirmation_timeout_seconds, (int, float))
                or not math.isfinite(confirmation_timeout_seconds)
                or confirmation_timeout_seconds <= 0):
            raise ValueError('confirmation_timeout_seconds must be positive and finite')
        self.confirmation_timeout_seconds = float(confirmation_timeout_seconds)
        self.state = DeliveryState.IDLE
        self.task: DeliveryTask | None = None
        self.confirmation_deadline: float | None = None
        self._paused_state: DeliveryState | None = None
        self._cancellation_requested = False

    def start(self, task: DeliveryTask) -> tuple[DeliveryAction, ...]:
        """Start a task from idle and emit its first navigation goal."""
        if self.state is not DeliveryState.IDLE:
            raise RuntimeError('a delivery task is already active')
        if not isinstance(task, DeliveryTask):
            raise TypeError('task must be a DeliveryTask')
        self.task = task
        self.confirmation_deadline = None
        self._paused_state = None
        self._cancellation_requested = False
        if task.pickup_id is None:
            self.state = DeliveryState.NAV_TO_DROPOFF
            return (Navigate(task.dropoff_id),)
        self.state = DeliveryState.NAV_TO_PICKUP
        return (Navigate(task.pickup_id),)

    def apply(self, event: DeliveryEvent, now: float) -> tuple[DeliveryAction, ...]:
        """Apply one event at ``now`` and return the actions it requests."""
        if not isinstance(event, DeliveryEvent):
            raise TypeError('event must be a DeliveryEvent')
        if not isinstance(now, (int, float)) or isinstance(now, bool) or not math.isfinite(now):
            raise ValueError('now must be finite')
        if self.state in (DeliveryState.IDLE, DeliveryState.FAILED):
            return ()
        if self.state is DeliveryState.CANCELED:
            return self._apply_canceled(event)
        if self.state in (DeliveryState.NAV_TO_PICKUP, DeliveryState.NAV_TO_DROPOFF):
            return self._apply_navigation(event, float(now))
        if self.state is DeliveryState.PAUSED:
            return self._apply_paused(event)
        if self.state in (DeliveryState.WAIT_PICKUP_CONFIRM,
                          DeliveryState.WAIT_DROPOFF_CONFIRM):
            return self._apply_confirmation(event, float(now))
        return self._apply_return_home(event)

    def _apply_navigation(self, event: DeliveryEvent, now: float) -> tuple[DeliveryAction, ...]:
        if isinstance(event, (OpenPalm, CameraLost)):
            self._paused_state = self.state
            self.state = DeliveryState.PAUSED
            return (PauseNavigation(),)
        if isinstance(event, ClosedFist):
            return self._cancel_for_home()
        if isinstance(event, NavFailed):
            self.state = DeliveryState.FAILED
            return ()
        if not isinstance(event, NavSucceeded):
            return ()
        if self.state is DeliveryState.NAV_TO_PICKUP:
            self.state = DeliveryState.WAIT_PICKUP_CONFIRM
            return self._wait('pickup', now)
        self.state = DeliveryState.WAIT_DROPOFF_CONFIRM
        return self._wait('dropoff', now)

    def _apply_confirmation(self, event: DeliveryEvent, now: float) -> tuple[DeliveryAction, ...]:
        if isinstance(event, (ClosedFist, ConfirmationTimedOut)):
            return self._cancel_for_home()
        if (isinstance(event, (Tick, ThumbUp)) and self.confirmation_deadline is not None
                and now >= self.confirmation_deadline):
            return self._cancel_for_home()
        if not isinstance(event, ThumbUp):
            return ()
        assert self.task is not None
        self.confirmation_deadline = None
        if self.state is DeliveryState.WAIT_PICKUP_CONFIRM:
            self.state = DeliveryState.NAV_TO_DROPOFF
            return (Navigate(self.task.dropoff_id),)
        self.state = DeliveryState.RETURN_HOME
        return (Navigate(self.task.home_id),)

    def _apply_paused(self, event: DeliveryEvent) -> tuple[DeliveryAction, ...]:
        if isinstance(event, ClosedFist):
            return self._cancel_for_home()
        if not isinstance(event, ThumbUp) or self._paused_state is None:
            return ()
        assert self.task is not None
        self.state = self._paused_state
        self._paused_state = None
        if self.state is DeliveryState.NAV_TO_PICKUP:
            region_id = self.task.pickup_id
        elif self.state is DeliveryState.RETURN_HOME:
            region_id = self.task.home_id
        else:
            region_id = self.task.dropoff_id
        assert region_id is not None
        return (ResumeNavigation(region_id),)

    def _apply_canceled(self, event: DeliveryEvent) -> tuple[DeliveryAction, ...]:
        if not isinstance(event, NavCanceled) or not self._cancellation_requested:
            return ()
        assert self.task is not None
        self._cancellation_requested = False
        self.state = DeliveryState.RETURN_HOME
        return (Navigate(self.task.home_id),)

    def _apply_return_home(self, event: DeliveryEvent) -> tuple[DeliveryAction, ...]:
        if isinstance(event, CameraLost):
            self._paused_state = DeliveryState.RETURN_HOME
            self.state = DeliveryState.PAUSED
            return (PauseNavigation(),)
        if isinstance(event, NavSucceeded):
            self.state = DeliveryState.IDLE
        elif isinstance(event, NavFailed):
            self.state = DeliveryState.FAILED
        return ()

    def _wait(self, stage: str, now: float) -> tuple[DeliveryAction, ...]:
        self.confirmation_deadline = now + self.confirmation_timeout_seconds
        return (WaitForGesture(stage),)

    def _cancel_for_home(self) -> tuple[DeliveryAction, ...]:
        self.confirmation_deadline = None
        self._paused_state = None
        self._cancellation_requested = True
        self.state = DeliveryState.CANCELED
        return (CancelNavigation(),)

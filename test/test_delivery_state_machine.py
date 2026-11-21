"""Behavioral tests for the ROS-free delivery reducer."""

from tb4_voice_control.delivery import (
    CameraLost,
    CancelNavigation,
    ClosedFist,
    ConfirmationTimedOut,
    DeliveryMachine,
    DeliveryState,
    DeliveryTask,
    NavCanceled,
    NavFailed,
    Navigate,
    NavSucceeded,
    OpenPalm,
    PauseNavigation,
    ResumeNavigation,
    ThumbUp,
    Tick,
    WaitForGesture,
)


def test_pickup_delivery_waits_then_sends_dropoff():
    """A pickup confirmation is required before the dropoff goal."""
    machine = DeliveryMachine(confirmation_timeout_seconds=30)

    assert machine.start(DeliveryTask('a', 'b', 'home')) == (Navigate('a'),)
    assert machine.apply(NavSucceeded(), 1) == (WaitForGesture('pickup'),)
    assert machine.apply(ThumbUp(), 2) == (Navigate('b'),)
    assert machine.state is DeliveryState.NAV_TO_DROPOFF


def test_no_pickup_delivery_starts_at_dropoff():
    """A direct delivery must not invent a pickup leg."""
    machine = DeliveryMachine(30)

    assert machine.start(DeliveryTask(None, 'b', 'home')) == (Navigate('b'),)
    assert machine.state is DeliveryState.NAV_TO_DROPOFF


def test_dropoff_confirmation_returns_home():
    """Confirming the dropoff dispatches exactly the configured home goal."""
    machine = DeliveryMachine(30)
    machine.start(DeliveryTask(None, 'b', 'home'))
    machine.apply(NavSucceeded(), 1)

    assert machine.apply(ThumbUp(), 2) == (Navigate('home'),)
    assert machine.state is DeliveryState.RETURN_HOME


def test_open_palm_pauses_active_navigation_then_thumb_resumes_same_goal():
    """Pause/resume reissues the interrupted leg only after navigation pauses."""
    machine = DeliveryMachine(30)
    machine.start(DeliveryTask(None, 'b', 'home'))

    assert machine.apply(OpenPalm(), 1) == (PauseNavigation(),)
    assert machine.state is DeliveryState.PAUSED
    assert machine.apply(ThumbUp(), 2) == (ResumeNavigation('b'),)
    assert machine.state is DeliveryState.NAV_TO_DROPOFF


def test_fist_cancels_navigation_before_dispatching_home_after_cleanup():
    """Cancellation cannot race a home goal ahead of the active leg cleanup."""
    machine = DeliveryMachine(30)
    machine.start(DeliveryTask(None, 'b', 'home'))

    assert machine.apply(ClosedFist(), 1) == (CancelNavigation(),)
    assert machine.state is DeliveryState.CANCELED
    assert machine.apply(NavCanceled(), 2) == (Navigate('home'),)
    assert machine.state is DeliveryState.RETURN_HOME


def test_confirmation_timeout_cancels_before_dispatching_home_after_cleanup():
    """An expired confirmation cannot skip the cancellation cleanup boundary."""
    machine = DeliveryMachine(confirmation_timeout_seconds=30)
    machine.start(DeliveryTask('a', 'b', 'home'))
    machine.apply(NavSucceeded(), 10)

    assert machine.apply(ConfirmationTimedOut(), 40) == (CancelNavigation(),)
    assert machine.state is DeliveryState.CANCELED
    assert machine.apply(NavCanceled(), 41) == (Navigate('home'),)


def test_tick_uses_the_confirmation_time_recorded_when_waiting_started():
    """The timeout window starts at Nav2 success, not at an arbitrary epoch."""
    machine = DeliveryMachine(confirmation_timeout_seconds=30)
    machine.start(DeliveryTask(None, 'b', 'home'))
    machine.apply(NavSucceeded(), 10)

    assert machine.apply(Tick(), 39) == ()
    assert machine.apply(Tick(), 40) == (CancelNavigation(),)


def test_thumb_up_at_or_after_deadline_cancels_instead_of_advancing():
    """A confirmation at the deadline is already too late to advance."""
    for confirmation_time in (40, 41):
        machine = DeliveryMachine(confirmation_timeout_seconds=30)
        machine.start(DeliveryTask(None, 'b', 'home'))
        machine.apply(NavSucceeded(), 10)

        assert machine.apply(ThumbUp(), confirmation_time) == (CancelNavigation(),)
        assert machine.state is DeliveryState.CANCELED
        assert machine.apply(NavCanceled(), confirmation_time + 1) == (Navigate('home'),)


def test_camera_loss_pauses_home_navigation_and_thumb_resumes_home_goal():
    """The return leg is active navigation and follows camera loss pause intent."""
    machine = DeliveryMachine(30)
    machine.start(DeliveryTask(None, 'b', 'home'))
    machine.apply(NavSucceeded(), 1)
    machine.apply(ThumbUp(), 2)
    assert machine.state is DeliveryState.RETURN_HOME

    assert machine.apply(CameraLost(), 3) == (PauseNavigation(),)
    assert machine.state is DeliveryState.PAUSED
    assert machine.apply(ThumbUp(), 4) == (ResumeNavigation('home'),)
    assert machine.state is DeliveryState.RETURN_HOME


def test_camera_loss_pauses_active_navigation_but_does_not_confirm_wait():
    """Camera loss pauses a leg and is inert while waiting for confirmation."""
    navigating = DeliveryMachine(30)
    navigating.start(DeliveryTask(None, 'b', 'home'))
    assert navigating.apply(CameraLost(), 1) == (PauseNavigation(),)
    assert navigating.state is DeliveryState.PAUSED

    waiting = DeliveryMachine(30)
    waiting.start(DeliveryTask(None, 'b', 'home'))
    waiting.apply(NavSucceeded(), 1)
    assert waiting.apply(CameraLost(), 2) == ()
    assert waiting.state is DeliveryState.WAIT_DROPOFF_CONFIRM


def test_navigation_failure_ends_task_without_more_navigation():
    """A backend failure is terminal and must not issue another goal."""
    machine = DeliveryMachine(30)
    machine.start(DeliveryTask(None, 'b', 'home'))

    assert machine.apply(NavFailed(), 1) == ()
    assert machine.state is DeliveryState.FAILED


def test_terminal_events_are_noops():
    """Terminal states ignore later gestures and backend notifications."""
    machine = DeliveryMachine(30)
    machine.start(DeliveryTask(None, 'b', 'home'))
    machine.apply(NavFailed(), 1)

    assert machine.apply(ThumbUp(), 2) == ()
    assert machine.apply(ClosedFist(), 3) == ()
    assert machine.apply(NavSucceeded(), 4) == ()
    assert machine.state is DeliveryState.FAILED

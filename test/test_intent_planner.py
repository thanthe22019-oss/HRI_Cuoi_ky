"""Tests for validation of untrusted natural-language intent output."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from tb4_voice_control.command_parser import Intent, VoiceCommand
from tb4_voice_control.intent_planner import (
    GeminiIntentPlanner, IntentServiceError, IntentValidationError, validate_intent)
from tb4_voice_control.regions import GoalPose, Region, SemanticMap


@pytest.fixture
def semantic_map():
    """Provide two valid semantic region IDs."""
    regions = tuple(Region(i, i, (i,), (0, 0, 0), ((0, 0), (1, 0), (0, 1)),
                           GoalPose(0, 0, 0)) for i in ('zone_a', 'zone_b'))
    return SemanticMap(1, Path('map.yaml'), 'map', regions)


@pytest.mark.parametrize('payload,expected', [
    ({'intent': 'GO_TO', 'source_id': None, 'destination_id': 'zone_a'},
     VoiceCommand(Intent.GO_TO, None, 'zone_a')),
    ({'intent': 'FROM_TO', 'source_id': 'zone_a', 'destination_id': 'zone_b'},
     VoiceCommand(Intent.FROM_TO, 'zone_a', 'zone_b')),
    ({'intent': 'DELIVER', 'source_id': None, 'destination_id': 'zone_b'},
     VoiceCommand(Intent.DELIVER, None, 'zone_b')),
])
def test_accepts_allowed_intents(semantic_map, payload, expected):
    assert validate_intent(payload, semantic_map) == expected


@pytest.mark.parametrize('payload', [
    None, [], {'intent': 'PICK', 'source_id': None, 'destination_id': 'zone_a'},
    {'intent': 'GO_TO', 'source_id': None, 'destination_id': 'zone_z'},
    {'intent': 'FROM_TO', 'source_id': None, 'destination_id': 'zone_b'},
    {'intent': 'GO_TO', 'source_id': 'zone_a', 'destination_id': 'zone_b'},
    {'intent': 'DELIVER', 'source_id': None, 'destination_id': 'zone_b', 'skill': 'pick'},
    {'intent': 'DELIVER', 'source_id': None, 'destination_id': ['zone_a', 'zone_b']},
])
def test_rejects_untrusted_plans(semantic_map, payload):
    with pytest.raises(IntentValidationError):
        validate_intent(payload, semantic_map)


def test_gemini_plan_validates_response_and_passes_regions(semantic_map):
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(text='{"intent":"DELIVER","source_id":"zone_a",'
                               '"destination_id":"zone_b"}')
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    planner = GeminiIntentPlanner(client=client, model='test-model', timeout=4)
    assert planner.plan('Đem đồ từ A sang B', semantic_map) == VoiceCommand(
        Intent.DELIVER, 'zone_a', 'zone_b')
    assert 'zone_a' in str(calls[0]['contents'])
    assert calls[0]['config']['http_options']['timeout'] == 4000


def test_invalid_model_json_is_not_service_failure(semantic_map):
    client = SimpleNamespace(models=SimpleNamespace(
        generate_content=lambda **kwargs: SimpleNamespace(text='not json')))
    with pytest.raises(IntentValidationError):
        GeminiIntentPlanner(client=client).plan('x', semantic_map)


def test_duplicate_json_fields_are_rejected(semantic_map):
    """A conflicting repeated field is not an unambiguous command."""
    response = '{"intent":"DELIVER","intent":"GO_TO",' \
               '"source_id":null,"destination_id":"zone_b"}'
    client = SimpleNamespace(models=SimpleNamespace(
        generate_content=lambda **kwargs: SimpleNamespace(text=response)))
    with pytest.raises(IntentValidationError):
        GeminiIntentPlanner(client=client).plan('x', semantic_map)


def test_service_exception_is_sanitized(semantic_map):
    def fail(**kwargs):
        raise RuntimeError('secret sentinel')
    client = SimpleNamespace(models=SimpleNamespace(generate_content=fail))
    with pytest.raises(IntentServiceError) as exc:
        GeminiIntentPlanner(client=client).plan('x', semantic_map)
    assert 'secret sentinel' not in str(exc.value)


@pytest.mark.parametrize('status,category', [
    (401, 'authentication'), (403, 'authentication'), (429, 'quota'),
    (404, 'model'), (504, 'timeout'), (500, 'unavailable'),
])
def test_service_errors_have_safe_categories(semantic_map, status, category):
    """Expose a stable category without copying provider messages or keys."""
    class ServiceFailure(Exception):
        pass

    error = ServiceFailure('secret sentinel')
    error.status_code = status

    def fail(**kwargs):
        raise error

    client = SimpleNamespace(models=SimpleNamespace(generate_content=fail))
    with pytest.raises(IntentServiceError) as caught:
        GeminiIntentPlanner(client=client).plan('x', semantic_map)
    assert caught.value.category == category
    assert 'secret sentinel' not in str(caught.value)

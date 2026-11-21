"""Validate delivery-only runtime settings before delivery admission."""

import pytest

from tb4_voice_control.delivery_config import (
    DeliveryConfig, load_delivery_config, validate_delivery_regions)
from tb4_voice_control.regions import GoalPose, Region, SemanticMap
import yaml


@pytest.fixture
def semantic_map(tmp_path):
    """Provide a valid semantic map containing one possible home region."""
    return SemanticMap(
        schema_version=1,
        map_yaml=tmp_path / 'map.yaml',
        frame_id='map',
        regions=(Region('home', 'Home', ('home',), (1, 2, 3),
                        ((0, 0), (1, 0), (0, 1)), GoalPose(0.0, 0.0, 0.0)),),
    )


def write_yaml(tmp_path, values):
    """Write a delivery document and return its path."""
    path = tmp_path / 'delivery.yaml'
    path.write_text(yaml.safe_dump(values), encoding='utf-8')
    return path


def test_unknown_home_is_rejected_before_delivery_admission(tmp_path, semantic_map):
    """A delivery cannot use a home region absent from the semantic map."""
    with pytest.raises(ValueError, match='home_region_id'):
        validate_delivery_regions(
            load_delivery_config(write_yaml(tmp_path, {'home_region_id': 'missing'})),
            semantic_map)


def test_non_positive_confirmation_timeout_is_rejected(tmp_path):
    """A zero timeout would make confirmation admission impossible."""
    with pytest.raises(ValueError, match='confirmation_timeout_seconds'):
        load_delivery_config(write_yaml(
            tmp_path, {'home_region_id': 'home', 'confirmation_timeout_seconds': 0}))


def test_defaults_produce_delivery_configuration(tmp_path):
    """Omitted optional settings retain the documented delivery defaults."""
    config = load_delivery_config(
        write_yaml(tmp_path, {'home_region_id': 'home'}))
    assert config == DeliveryConfig(
        home_region_id='home', confirmation_timeout_seconds=30.0,
        navigation_timeout_seconds=180.0, camera_index=0,
        gesture_timeout_seconds=0.75)


@pytest.mark.parametrize('field, value', [
    ('confirmation_timeout_seconds', float('inf')),
    ('navigation_timeout_seconds', 0),
    ('gesture_timeout_seconds', float('nan')),
    ('camera_index', -1),
])
def test_invalid_numeric_setting_is_rejected(tmp_path, field, value):
    """Non-finite, non-positive, and negative settings cannot reach hardware."""
    with pytest.raises(ValueError, match=field):
        load_delivery_config(write_yaml(tmp_path, {'home_region_id': 'home', field: value}))

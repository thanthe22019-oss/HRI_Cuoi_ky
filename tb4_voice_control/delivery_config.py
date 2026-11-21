"""Load delivery-only configuration and validate its semantic home reference."""

from dataclasses import dataclass
import math
from pathlib import Path

from tb4_voice_control.regions import SemanticMap
import yaml


@dataclass(frozen=True)
class DeliveryConfig:
    """Settings required by delivery admission and its hardware workflow."""

    home_region_id: str
    confirmation_timeout_seconds: float = 30.0
    navigation_timeout_seconds: float = 180.0
    camera_index: int = 0
    gesture_timeout_seconds: float = 0.75


def _positive_finite(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{field} must be a finite positive number')
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f'{field} must be a finite positive number')
    return float(value)


def _camera_index(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('camera_index must be a non-negative integer')
    return value


def load_delivery_config(path: Path) -> DeliveryConfig:
    """Load and syntactically validate delivery settings without map semantics."""
    try:
        with Path(path).open(encoding='utf-8') as stream:
            data = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        raise ValueError(f'invalid delivery YAML: {exc}') from exc
    if not isinstance(data, dict):
        raise ValueError('delivery configuration must be a mapping')
    home_region_id = data.get('home_region_id')
    if not isinstance(home_region_id, str) or not home_region_id.strip():
        raise ValueError('home_region_id must be a nonempty string')
    allowed = {
        'home_region_id', 'confirmation_timeout_seconds',
        'navigation_timeout_seconds', 'camera_index', 'gesture_timeout_seconds',
    }
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f'unknown delivery configuration field: {sorted(unknown)[0]}')
    return DeliveryConfig(
        home_region_id=home_region_id,
        confirmation_timeout_seconds=_positive_finite(
            data.get('confirmation_timeout_seconds', 30.0),
            'confirmation_timeout_seconds'),
        navigation_timeout_seconds=_positive_finite(
            data.get('navigation_timeout_seconds', 180.0),
            'navigation_timeout_seconds'),
        camera_index=_camera_index(data.get('camera_index', 0)),
        gesture_timeout_seconds=_positive_finite(
            data.get('gesture_timeout_seconds', 0.75), 'gesture_timeout_seconds'),
    )


def validate_delivery_regions(config: DeliveryConfig, semantic_map: SemanticMap) -> None:
    """Reject delivery admission when its configured home is absent from the map."""
    if config.home_region_id not in {region.id for region in semantic_map.regions}:
        raise ValueError(
            f'home_region_id {config.home_region_id!r} is not a semantic region')

"""Constants for the Nilan CTS 700 integration."""

import logging
from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "nilan_cts700"
PLATFORMS: Final = [
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.FAN,
    Platform.SENSOR,
    Platform.WATER_HEATER,
]

CONF_SCHEDULE: Final = "schedule"
DEFAULT_SCHEDULE: Final = True

UPDATE_INTERVAL: Final = timedelta(seconds=10)  # Acc:90-92
REFRESH_COOLDOWN: Final = 2.0  # seconds, debounced refresh after writes
CHECKPOINT_INTERVAL: Final = 300.0  # seconds, Acc:16

STORAGE_VERSION: Final = 1
STORAGE_KEY: Final = "nilan_cts700.{entry_id}"

MANUFACTURER: Final = "Nilan"
MODEL: Final = "Compact P"  # Acc:67-68
MODEL_ID: Final = "CTS 700"
DEFAULT_TITLE: Final = "Nilan Compact P"

ROOM_TEMPERATURE_STEP: Final = 0.5  # Acc:165
DHW_TEMPERATURE_STEP: Final = 1.0  # Acc:234

LOGGER = logging.getLogger(__package__)

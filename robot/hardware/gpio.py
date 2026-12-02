"""Shared lgpio handle for the sensor and servo (the motors use gpiozero)."""

import logging

from robot import config

log = logging.getLogger(__name__)

_handle = None
lgpio = None


def chip():
    """Return an open lgpio chip handle, or None in mock mode."""
    global _handle, lgpio
    if config.MOCK:
        return None
    if _handle is None:
        try:
            import lgpio as _lgpio
            lgpio = _lgpio
            _handle = lgpio.gpiochip_open(config.GPIO_CHIP)
        except Exception as exc:
            log.warning("lgpio unavailable (%s); sensor and servo are simulated", exc)
            return None
    return _handle


def close():
    global _handle
    if _handle is not None:
        lgpio.gpiochip_close(_handle)
        _handle = None

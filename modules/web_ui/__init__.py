"""Web UI dashboard module for PLsm parking system."""

from modules.web_ui.server import create_web_app, add_recent_plate, get_recent_plates

__all__ = ["create_web_app", "add_recent_plate", "get_recent_plates"]

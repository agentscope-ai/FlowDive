"""Foreground conversation, desktop commands and turn control."""

from .base import BaseForeground
from .commands import parse_command
from .desktop import Desktop, DesktopSettings

__all__ = ["BaseForeground", "Desktop", "DesktopSettings", "parse_command"]

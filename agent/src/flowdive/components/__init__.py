"""Interfaces for replaceable FlowDive components."""

from .background import BaseBackground
from .foreground import BaseForeground
from .inference import BaseInference
from .session import BaseSession
from .speech import BaseSpeech

__all__ = ["BaseBackground", "BaseForeground", "BaseInference", "BaseSession", "BaseSpeech"]

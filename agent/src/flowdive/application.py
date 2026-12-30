"""Composition root for the Mac child process."""

from importlib.resources import files

from reme_app import Application

from . import routes
from .components.background import codex
from .components.foreground import desktop
from .components.inference import bailian
from .components.session import local
from .components.speech import local as speech
from .steps import manage, read_material, session


class FlowDive(Application):
    app_name = "flowdive"
    defaults = "flowdive:builtin/config/default.yaml"
    backends = (desktop, bailian, local, speech, codex, session, manage, read_material)

    @classmethod
    def configure(cls, merged, assembly):
        components = merged["components"]
        prompts = files("flowdive") / "builtin" / "prompts" / merged["language"]
        for role in ("delegate", "compact"):
            settings = components["agent_wrapper"][role]["settings"]
            settings["base_system_prompt"] = (prompts / f"{role}.md").read_text(encoding="utf-8")

    @classmethod
    def register_routes(cls, routes):
        routes.websocket("/api/session", cls.session)

    async def session(self, socket):
        await routes.serve(self, socket)

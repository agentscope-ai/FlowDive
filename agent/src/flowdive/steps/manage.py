"""Expose task management only through the delegate wrapper's private job."""

from reme_app import BaseStep, JobContext, Ref, register

from ..components.background import BaseBackground
from ..diagnostics import log
from ..schema import Manage


@register("manage_step")
class ManageStep(BaseStep):
    input_model = Manage
    background = Ref(BaseBackground)

    async def execute(self, ctx: JobContext[Manage]) -> dict:
        with log.span("tool.manage", verb=ctx.request.action):
            return self.background.manage(ctx.request)

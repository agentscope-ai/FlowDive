import asyncio

from reme_app import BaseStep, Ref, register

from ..components.session import BaseSession


@register("history_step")
class History(BaseStep):
    session = Ref(BaseSession)

    async def execute(self, ctx):
        return await asyncio.to_thread(self.session.history)

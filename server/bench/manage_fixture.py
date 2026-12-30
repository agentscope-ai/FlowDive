"""One synthetic request per stdio connection. No production tasks or processes."""

import json
from pathlib import Path
import sys
from typing import Literal

from bench.delegate_targets import CALLER, View, fixture


class Controller:
    def __init__(self, withdrawn):
        self.slots, self.grants, self.cards = fixture("details")
        self.view = View(self.slots, CALLER, self.grants)
        self.listed = False
        self.used = False
        self.withdrawn = withdrawn

    def manage(self, action, task_id=None, revision=None):
        if self.withdrawn.exists():
            self.view.withdraw()
            return {"status": "withdrawn"}
        if self.used:
            return {"status": "reject"}
        if action == "list" and task_id is None and revision is None:
            self.listed = True
            return {
                "tasks": [
                    dict(
                        task_id=r.task,
                        revision=r.revision,
                        state=self.slots.active[r].state,
                        title=self.cards[r].title,
                        detail=self.cards[r].detail,
                    )
                    for r in self.cards
                    if r in self.view.snapshot & self.view.current()
                ]
            }
        if action != "cancel" or not self.listed:
            return {"status": "reject"}
        status = self.view.replay([action, task_id, revision])
        if status != "cancelling":
            return {"status": "reject"}
        self.used = True
        return {"status": status, "task_id": task_id, "revision": revision}


def main():
    from mcp.server.mcpserver import MCPServer
    from pydantic import StrictInt, StrictStr

    controller = Controller(Path(sys.argv[1]))
    server = MCPServer("flowdive-synthetic")

    @server.tool(structured_output=False)
    def manage(
        action: Literal["list", "cancel"],
        task_id: StrictStr | None = None,
        revision: StrictInt | None = None,
    ) -> str:
        """list 返回其他可管理任务。cancel 需要所见的 task_id 和 revision。
        cancelling 表示取消中，withdrawn 表示用户已撤回请求，reject 表示未执行。
        """
        return json.dumps(
            controller.manage(action, task_id, revision), ensure_ascii=False
        )

    server.run(transport="stdio")


if __name__ == "__main__":
    main()

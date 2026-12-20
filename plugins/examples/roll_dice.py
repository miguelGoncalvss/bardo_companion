"""Example Bardo plugin: roll dice ("rola 2d6", "joga uma moeda").

How plugins work
----------------
Put a ``.py`` file in Bardo's plugins folder (Ferramentas → Plugins → Abrir pasta), then
switch it on there. The file must define ``bardo_tools()`` returning tool instances. A tool
is a subclass of ``tools.registry.BaseTool`` with:

* ``name`` (unique, snake_case) and ``description`` (tells the model when to use it);
* ``args_schema``: a pydantic model — arguments are validated before ``execute`` runs;
* ``permission_level``: SAFE_READ, FS_READ, SENSITIVE_ACTION (asks the user first) or NETWORK;
* ``execute(args, permissions) -> ToolResult``.

Plugins run as normal Python code on your computer: only enable plugins you trust.
"""

from __future__ import annotations

import random

from pydantic import BaseModel, Field

from core.permissions import PermissionLevel, PermissionManager
from tools.registry import BaseTool, ToolResult


class RollDiceArgs(BaseModel):
    count: int = Field(default=1, ge=1, le=20, description="How many dice.")
    sides: int = Field(default=6, ge=2, le=1000, description="Sides per die (2 = coin flip).")


class RollDiceTool(BaseTool):
    name = "roll_dice"
    description = "Rolls dice or flips a coin (sides=2) and returns each result and the total."
    args_schema = RollDiceArgs
    permission_level = PermissionLevel.SAFE_READ

    def execute(self, args: BaseModel, permissions: PermissionManager) -> ToolResult:
        assert isinstance(args, RollDiceArgs)
        rolls = [random.randint(1, args.sides) for _ in range(args.count)]
        return ToolResult(
            tool_name=self.name,
            success=True,
            summary=f"Rolled {args.count}d{args.sides}: {rolls} (total {sum(rolls)}).",
            data={"rolls": rolls, "total": sum(rolls), "sides": args.sides},
        )


def bardo_tools() -> list[BaseTool]:
    return [RollDiceTool()]

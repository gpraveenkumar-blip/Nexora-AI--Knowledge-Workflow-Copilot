"""Current date and time, in the caller's timezone."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.agents.registry import Tool, ToolContext


async def _handler(context: ToolContext, arguments: dict[str, Any]) -> dict[str, Any]:
    tz_name = arguments.get("timezone") or "Asia/Kolkata"
    try:
        zone = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
        tz_name = "UTC"
    now = datetime.now(timezone.utc).astimezone(zone)
    return {
        "iso": now.isoformat(timespec="seconds"),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "weekday": now.strftime("%A"),
        "timezone": tz_name,
        "utc_offset": now.strftime("%z"),
    }


CURRENT_TIME = Tool(
    name="current_date_time",
    description=(
        "Get the current date, time, weekday and UTC offset. Use it for any question "
        "involving today, now, deadlines or relative dates."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "timezone": {
                "type": "string",
                "description": "IANA timezone, e.g. Asia/Kolkata. Defaults to Asia/Kolkata.",
                "maxLength": 64,
            }
        },
        "additionalProperties": False,
    },
    output_schema={
        "type": "object",
        "properties": {
            "iso": {"type": "string"},
            "date": {"type": "string"},
            "time": {"type": "string"},
            "weekday": {"type": "string"},
            "timezone": {"type": "string"},
        },
    },
    handler=_handler,
    permissions=["read:clock"],
    risk_level="low",
)

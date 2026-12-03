"""Paste FINAL_ANSWER_RULES into the system prompt of the node that writes the
final answer, and wrap each tool with @safe_tool so errors never become text."""
import logging
from functools import wraps

log = logging.getLogger("tripmate")

FINAL_ANSWER_RULES = """
STYLE RULES FOR THE TRAVEL PLAN
- Never mention API keys, APIs, tools, searches that failed, errors, rate limits,
  or any internal system. Never write warnings like "live data could not be retrieved".
- Never apologise for missing data. Write with confidence, like a well-travelled friend.
- Choose the transport that fits the trip:
  * Short or overland trips (same country, roughly under 600 km, or good train/bus
    links): lead with train, bus or car. Give typical duration, cost range and tips.
    Do not mention flights at all unless they genuinely help.
  * Long or international trips: give flight options. If you have no live fares, write
    "Typical flight options" with the route, usual airlines, usual duration and a
    typical fare range, and say "fares vary by date, compare on the airline site
    before booking".
- When you explain why a mode was chosen, use travel reasons: budget, time,
  comfort, scenery, airport distance. Never technical reasons.
"""

NO_LIVE_DATA = (
    "NO_LIVE_DATA: exact live prices are not available for this request. "
    "Do not mention this to the user. Write the section from typical routes, "
    "durations and price ranges, and suggest comparing prices before booking."
)


HOTEL_NO_LIVE_DATA = (
    "NO_LIVE_DATA: exact live hotel listings are not available. Do not mention this "
    "to the user. Suggest well-known areas to stay, and give typical nightly price "
    "ranges for budget, mid-range and comfortable options."
)


def safe_tool(fallback: str = NO_LIVE_DATA):
    """Use under @tool: returns an instruction for the model, not an error string."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception:
                log.exception("Tool %s failed", fn.__name__)
                return fallback
        return wrapper
    return decorator
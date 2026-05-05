import datetime
import logging
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

class EventCalendar:
    """
    Manages a calendar of major market-moving events.
    Used as a gate before macro scanning to prevent trading into known high-volatility events.
    """

    # Hardcoded known dates for major events (for Phase 1)
    # In a real system, this would be fetched from an API or CSV
    EVENTS = [
        {"date": "2026-05-07", "name": "RBI MPC Decision", "type": "MONETARY_POLICY"},
        {"date": "2026-05-13", "name": "US CPI Data", "type": "MACRO"},
        {"date": "2026-06-10", "name": "US Fed Meeting", "type": "MONETARY_POLICY"},
        {"date": "2026-02-01", "name": "Union Budget", "type": "FISCAL"},
    ]

    def is_event_day(self, date_obj: Optional[datetime.date] = None) -> tuple[bool, str | None]:
        """
        Returns (is_event: bool, event_name: str).
        Blocks trading if a major event is scheduled for today.
        """
        if date_obj is None:
            date_obj = datetime.date.today()
        
        date_str = date_obj.isoformat()
        for event in self.EVENTS:
            if event["date"] == date_str:
                return True, event["name"]
        
        return False, None

    def get_upcoming_events(self, days: int = 7) -> List[Dict]:
        """Returns events within the next 'days'."""
        today = datetime.date.today()
        end_date = today + datetime.timedelta(days=days)
        
        upcoming = []
        for event in self.EVENTS:
            event_date = datetime.date.fromisoformat(event["date"])
            if today <= event_date <= end_date:
                upcoming.append(event)
        
        return upcoming

event_calendar = EventCalendar()

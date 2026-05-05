import logging
from abc import ABC, abstractmethod
from typing import List, Dict
from datetime import datetime

logger = logging.getLogger(__name__)

class BaseHarvester(ABC):
    """
    Abstract base class for all data harvesters.
    """
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def harvest(self) -> List[Dict]:
        """
        Polls the source and returns a list of raw signals.
        Each signal should ideally contain:
        - symbol: str (or None if macro)
        - title: str
        - details: str
        - source: str
        - timestamp: datetime
        - confidence: float (0.0 to 1.0)
        - signal_type: str (e.g., 'CORP_ACTION', 'BULK_DEAL', 'NEWS')
        """
        pass

    def _create_signal(self, symbol: str, title: str, details: str, signal_type: str, confidence: float = 0.5) -> Dict:
        return {
            "symbol": symbol.upper() if symbol else None,
            "title": title,
            "details": details,
            "source": self.name,
            "timestamp": datetime.now(),
            "confidence": confidence,
            "signal_type": signal_type
        }

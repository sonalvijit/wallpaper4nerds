from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable

class DownloaderEngine(ABC):
    """Every downloader engine implements this contract."""

    name = "base"

    @abstractmethod
    def download(self, url: str, destination: Path, progress: Callable[[str], None]) -> dict:
        """
        Download permitted media into destination.
        Return {"files": ["relative/file/name", ...]}.
        """
        raise NotImplementedError

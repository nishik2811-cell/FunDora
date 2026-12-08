from dataclasses import dataclass
import os
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./data/screenings.db"
    storage_dir: Path = Path("data/images")
    origin: str = "http://localhost:8000"
    frontend_dir: Path | None = None
    secure_cookies: bool = False
    max_image_bytes: int = 10 * 1024 * 1024
    max_image_pixels: int = 20_000_000
    session_hours: int = 8

    def __post_init__(self):
        parsed = urlsplit(self.origin)
        if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
            raise ValueError("DR_ORIGIN must be an HTTP(S) origin without a path")
        if not self.secure_cookies and parsed.hostname not in ("localhost", "127.0.0.1", "::1", "testserver"):
            raise ValueError("Non-local deployments require secure cookies")
        if self.secure_cookies and parsed.scheme != "https":
            raise ValueError("Secure cookies require an HTTPS origin")

    @classmethod
    def from_env(cls):
        return cls(
            database_url=os.getenv("DR_DATABASE_URL", cls.database_url),
            storage_dir=Path(os.getenv("DR_STORAGE_DIR", "data/images")),
            origin=os.getenv("DR_ORIGIN", cls.origin),
            frontend_dir=Path(os.environ["DR_FRONTEND_DIR"]) if os.getenv("DR_FRONTEND_DIR") else None,
            secure_cookies=os.getenv("DR_SECURE_COOKIES", "false").lower() == "true",
        )

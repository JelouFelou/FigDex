from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FIGDEX_", extra="ignore")

    data_dir: Path = Path("../data")
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "[::1]"]
    allowed_origins: list[str] = [
        "http://localhost:8080",
        "http://127.0.0.1:8080",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    rebrickable_api_key: SecretStr = SecretStr("")
    catalog_auto_sync: bool = True

    @property
    def database_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'collection.sqlite').resolve().as_posix()}"

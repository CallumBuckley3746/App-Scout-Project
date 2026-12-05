from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(repr=False)
    admin_email: str
    admin_password: str = Field(repr=False)
    cookie_secure: bool = False
    session_ttl_seconds: int = 28800
    deployment_mode: Literal["local", "public"] = "public"
    demo_simulation_enabled: bool = False

    @property
    def simulation_allowed(self) -> bool:
        return self.deployment_mode == "local" and self.demo_simulation_enabled

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")
    database_url: str = "sqlite:///./ecommerce.db"
    mongo_db_name: str = "polyglot_ecommerce"
    mongo_uri: str = "mongodb://localhost:27017"
    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = Field(gt=0, default=300)
    max_requests: int = Field(gt=0, default=5)
    window_seconds: int = Field(gt=0, default=60)

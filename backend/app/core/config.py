"""Configuracion de la aplicacion via variables de entorno."""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "MakeUrImages"
    APP_ENV: str = "development"
    DEBUG: bool = False
    REGION: str = "sa-east-1"

    DATABASE_URL: str  # Requerido. Sin valor por defecto para evitar credenciales en codigo.

    # Pool de conexiones (valores por defecto seguros para Supabase y BD local).
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_POOL_RECYCLE: int = 1800
    DATABASE_POOL_PRE_PING: bool = True
    DATABASE_ECHO: bool = False
    # Caches de prepared statements: 0 para compatibilidad con poolers transaccionales (Supavisor/PgBouncer).
    DATABASE_PREPARED_STATEMENT_CACHE_SIZE: int = 0
    DATABASE_STATEMENT_CACHE_SIZE: int = 0
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    # Secreto JWT del proyecto Supabase (HS256) para validar tokens de Supabase Auth.
    # Opcional: si esta vacio, solo se validan tokens propios.
    SUPABASE_JWT_SECRET: str = ""

    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = ""
    R2_ENDPOINT_URL: str = ""
    R2_PUBLIC_BASE_URL: str = ""
    JWT_SECRET: str  # Requerido. Sin valor por defecto para evitar secreto debil en codigo.
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60

    AI_PROVIDER: str = "mock"
    AI_API_KEY: str = ""

    # Vida maxima de una sesion de creacion (hipotesis del plan: 7 dias para temporales).
    CREATION_SESSION_TTL_HOURS: int = 168
    # Limites de archivos temporales (hipotesis del plan, pregunta abierta #4 de la spec).
    TEMP_FILE_MAX_BYTES: int = 20 * 1024 * 1024
    TEMP_FILES_MAX_PER_SESSION: int = 20

    REDIS_URL: str = "redis://localhost:6379/0"

    @field_validator("DATABASE_URL")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("DATABASE_URL is required and cannot be empty.")
        return value.strip()

    @field_validator("JWT_SECRET")
    @classmethod
    def _validate_jwt_secret(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("JWT_SECRET is required and cannot be empty.")
        if len(value.strip()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters long.")
        return value.strip()


settings = Settings()
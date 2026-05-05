import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # Zerodha API
    KITE_API_KEY: str = os.getenv("KITE_API_KEY", "")
    KITE_API_SECRET: str = os.getenv("KITE_API_SECRET", "")
    KITE_ACCESS_TOKEN: str = os.getenv("KITE_ACCESS_TOKEN", "")

    # Database
    DB_HOST: str = os.getenv("DB_HOST", "localhost")
    DB_PORT: str = os.getenv("DB_PORT", "5432")
    DB_USER: str = os.getenv("DB_USER", "trading_user")
    DB_PASSWORD: str = os.getenv("DB_PASSWORD", "trading_password")
    DB_NAME: str = os.getenv("DB_NAME", "zerodha_db")
    
    # Redis
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    # Angel One SmartAPI
    ANGEL_API_KEY: str = os.getenv("ANGEL_API_KEY", "")
    ANGEL_CLIENT_ID: str = os.getenv("ANGEL_CLIENT_ID", "")
    ANGEL_PIN: str = os.getenv("ANGEL_PIN", "")
    ANGEL_TOTP_SECRET: str = os.getenv("ANGEL_TOTP_SECRET", "")

    # External APIs
    FRED_API_KEY: str = os.getenv("FRED_API_KEY", "")
    NEWS_API_KEY: str = os.getenv("NEWS_API_KEY", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

    # Environment
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    TRADING_CAPITAL: float = float(os.getenv("TRADING_CAPITAL", "200000.0"))
    
    # 60-Day Paper Learning Mode Architecture
    PAPER_LEARNING_MODE: bool = os.getenv("PAPER_LEARNING_MODE", "True").lower() == "true"
    FLAT_ENTRY_THRESHOLD: float = float(os.getenv("FLAT_ENTRY_THRESHOLD", "5.0"))
    SHADOW_MODE: bool = os.getenv("SHADOW_MODE", "True").lower() == "true"

    # Learning Risk Controls
    MAX_LOSS_PER_TRADE: float = float(os.getenv("MAX_LOSS_PER_TRADE", "500.0"))
    MAX_LOSS_PERCENT_NOTIONAL: float = float(os.getenv("MAX_LOSS_PERCENT_NOTIONAL", "0.01"))

    # Exploration Settings (Disable gates during learning)
    ENABLE_MARKET_GATES: bool = os.getenv("ENABLE_MARKET_GATES", "False").lower() == "true"
    ENABLE_FAILURE_PENALTIES: bool = os.getenv("ENABLE_FAILURE_PENALTIES", "False").lower() == "true"
    ENABLE_DYNAMIC_THRESHOLD_EXECUTION: bool = os.getenv("ENABLE_DYNAMIC_THRESHOLD_EXECUTION", "False").lower() == "true"
    DYNAMIC_THRESHOLD: bool = os.getenv("DYNAMIC_THRESHOLD", "False").lower() == "true"

    class Config:
        env_file = ".env"

settings = Settings()

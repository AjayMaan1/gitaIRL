from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from .config import settings

# Construct database URL
import os
if os.getenv("USE_SQLITE", "true").lower() == "true":
    SQLALCHEMY_DATABASE_URL = "sqlite:///./trading.db"
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
else:
    SQLALCHEMY_DATABASE_URL = f"postgresql://{settings.DB_USER}:{settings.DB_PASSWORD}@{settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}"
    engine = create_engine(SQLALCHEMY_DATABASE_URL)

try:
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base = declarative_base()
except Exception as e:
    import logging
    logger = logging.getLogger(__name__)
    logger.error(f"Failed to connect to database: {e}")
    # We allow the app to start without DB for paper trading without historical data if needed,
    # but in production, this should halt the app.

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DATABASE_URL = os.getenv(
    "DATABASE_URL", 
    "sqlite:///./tenderwatch.db"
)

# For SQLite, set check_same_thread=False
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def init_db():
    Base.metadata.create_all(bind=engine)
    # Automatic SQLite schema sync for new columns
    if DATABASE_URL.startswith("sqlite"):
        try:
            with engine.connect() as conn:
                res = conn.exec_driver_sql("PRAGMA table_info(tenders)").fetchall()
                col_names = [r[1] for r in res]
                if col_names and "region" not in col_names:
                    conn.exec_driver_sql("ALTER TABLE tenders ADD COLUMN region VARCHAR(50) DEFAULT 'IN'")
                if col_names and "original_completion_date" not in col_names:
                    conn.exec_driver_sql("ALTER TABLE tenders ADD COLUMN original_completion_date DATE")
                if col_names and "revised_completion_date" not in col_names:
                    conn.exec_driver_sql("ALTER TABLE tenders ADD COLUMN revised_completion_date DATE")
                if col_names and "eot_count" not in col_names:
                    conn.exec_driver_sql("ALTER TABLE tenders ADD COLUMN eot_count INTEGER DEFAULT 0")
                if col_names and "corrigendum_history" not in col_names:
                    conn.exec_driver_sql("ALTER TABLE tenders ADD COLUMN corrigendum_history JSON DEFAULT '[]'")
                if col_names and "cancellation_status" not in col_names:
                    conn.exec_driver_sql("ALTER TABLE tenders ADD COLUMN cancellation_status VARCHAR(50) DEFAULT 'active'")
                conn.commit()
        except Exception as e:
            pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

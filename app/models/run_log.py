"""Collector stage run log.

``id`` is kept because multiple runs of the same stage have no natural
unique key (and the id is part of the per-stage log file name). The error
details live in the kept log file, so no ``error_message`` column.
"""

from sqlalchemy import Column, DateTime, Integer, String, Text, func

from app.db import Base


class RunLog(Base):
    """
    One row per collector stage run.

    On failure the per-stage log file is kept and its path stored in
    ``log_file_path``; on success the file is deleted and ``status`` is
    ``SUCCESSFUL``.
    """

    __tablename__ = "run_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    #: Stage name (e.g. "collect_marketdb_stage_1").
    stage = Column(String(50), nullable=False)
    #: Game the stage ran for (see ``app.enums.Game``), e.g. "Rust".
    game = Column(String(50), nullable=False, server_default="")
    status = Column(String(20), nullable=False)  # StageStatus
    started_at = Column(DateTime, nullable=False, default=func.now())
    finished_at = Column(DateTime)
    log_file_path = Column(Text)

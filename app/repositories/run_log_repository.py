"""Repository for run_logs."""

from datetime import datetime

from sqlalchemy import select, update

from app.enums import StageStatus
from app.models import RunLog


class RunLogRepository:
    def __init__(self, session):
        self._session = session

    async def start(self, stage: str, game: str) -> int:
        """Insert a new stage run row (status RUNNING) and return its id."""
        row = RunLog(stage=stage, game=game, status=StageStatus.RUNNING.value)
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def finish(
        self,
        run_id: int,
        status: StageStatus,
        finished_at: datetime,
        log_file_path: str | None = None,
    ) -> None:
        """Mark a stage run as finished."""
        stmt = (
            update(RunLog)
            .where(RunLog.id == run_id)
            .values(
                status=status.value,
                finished_at=finished_at,
                log_file_path=log_file_path,
            )
        )
        await self._session.execute(stmt)

    async def get(self, run_id: int) -> RunLog | None:
        result = await self._session.execute(select(RunLog).where(RunLog.id == run_id))
        return result.scalar_one_or_none()

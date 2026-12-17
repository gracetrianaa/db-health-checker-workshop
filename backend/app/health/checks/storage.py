from __future__ import annotations

from app.health.checks.base import BaseHealthCheck, CheckContext
from app.health.models import CheckEvaluation
from app.health.utils import as_int, format_bytes

_SIZE_SQL = """
SELECT current_database() AS database_name,
       pg_database_size(current_database())::bigint AS size_bytes
"""


class DatabaseSizeCheck(BaseHealthCheck):
    key = "database_size"
    name = "Database size"
    category = "Capacity"
    order = 30
    description = (
        "Reports the logical size of the connected database using pg_database_size(). This is database "
        "storage usage, not host filesystem capacity."
    )
    recommendation = (
        "Track size growth over time for capacity planning. Database size is logical usage; compare it "
        "with storage capacity separately and archive or partition old data when growth is unexpected."
    )
    expected_threshold = "Informational \u2014 no size threshold is configured for this check"

    async def evaluate(self, ctx: CheckContext) -> CheckEvaluation:
        row = await ctx.session.fetch_one(_SIZE_SQL)
        if row is None:
            return self.query_failed_evaluation("The database size query returned no rows.")

        size_bytes = as_int(row.get("size_bytes"))
        if size_bytes is None or size_bytes < 0:
            return self.query_failed_evaluation("pg_database_size() did not return a valid size.")

        database_name = str(row.get("database_name") or ctx.profile.database_name)
        size_human = format_bytes(size_bytes)

        return CheckEvaluation(
            status="HEALTHY",
            actual_value=f"{database_name} \u00b7 {size_human} ({size_bytes} bytes)",
            value_numeric=float(size_bytes),
            unit="bytes",
            details={
                "databaseName": database_name,
                "sizeBytes": size_bytes,
                "sizeHuman": size_human,
                "measurement": "logical database size from pg_database_size(current_database())",
                "note": "Logical database size is not host filesystem capacity or free disk space.",
            },
        )

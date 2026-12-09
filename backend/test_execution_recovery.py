import unittest
from datetime import datetime, timedelta, timezone

from test_execution_engine import ExecutionEngineTests
from app.services import execution_engine as engine


class ExecutionRecoveryTests(ExecutionEngineTests):

    def test_stale_execution_becomes_uncertain(self):
        self.create_instruction()

        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        instruction_id = claim["instruction"]["instruction_id"]

        with engine.get_connection() as connection:
            stale_time = (
                datetime.now(timezone.utc) - timedelta(minutes=10)
            ).isoformat()

            connection.execute(
                """
                UPDATE trade_instructions
                SET claimed_at = ?
                WHERE instruction_id = ?
                """,
                (stale_time, instruction_id),
            )

        engine.mark_stale_executions_uncertain(timeout_seconds=60)

        history = engine.get_execution_history()

        self.assertEqual(history["count"], 1)
        self.assertEqual(history["history"][0]["status"], "UNCERTAIN")

    def test_fresh_execution_remains_executing(self):
        self.create_instruction()

        engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        engine.mark_stale_executions_uncertain(timeout_seconds=60)

        with engine.get_connection() as connection:
            row = connection.execute(
                """
                SELECT status FROM trade_instructions
                WHERE symbol = ?
                """,
                ("TEST_SYMBOL",),
            ).fetchone()

        self.assertEqual(row["status"], "EXECUTING")

    def test_stale_execution_cannot_be_claimed_again(self):
        self.create_instruction()

        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        instruction_id = claim["instruction"]["instruction_id"]

        with engine.get_connection() as connection:
            stale_time = (
                datetime.now(timezone.utc) - timedelta(minutes=10)
            ).isoformat()

            connection.execute(
                """
                UPDATE trade_instructions
                SET claimed_at = ?
                WHERE instruction_id = ?
                """,
                (stale_time, instruction_id),
            )

        engine.mark_stale_executions_uncertain(timeout_seconds=60)

        second_claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_B"
        )

        self.assertFalse(second_claim["claimed"])


if __name__ == "__main__":
    unittest.main()
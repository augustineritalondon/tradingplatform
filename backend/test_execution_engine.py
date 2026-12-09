import tempfile
import unittest
from pathlib import Path

from app.services import execution_engine as engine


class ExecutionEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        engine.DB_PATH = Path(self.temp_dir.name) / "test_execution.db"
        engine.initialize_database()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_instruction(self, symbol="TEST_SYMBOL"):
        return engine.create_trade_instruction(
            symbol=symbol,
            direction="BUY",
            volume=0.1,
            entry_price=100,
            stop_loss=95,
            take_profit=110,
            risk_amount=1,
        )

    def test_valid_instruction_starts_as_pending(self):
        result = self.create_instruction()

        self.assertTrue(result["success"])
        self.assertEqual(result["instruction"]["status"], "PENDING")

        pending = engine.get_pending_instructions("TEST_SYMBOL")
        self.assertEqual(pending["count"], 1)

    def test_invalid_trade_instructions_are_rejected(self):
        invalid_cases = [
            {"direction": "HOLD"},
            {"direction": "BUY", "stop_loss": 105, "take_profit": 110},
            {"direction": "SELL", "stop_loss": 95, "take_profit": 105},
            {"volume": 0},
            {"risk_amount": -1},
            {"entry_price": float("nan")},
        ]

        for overrides in invalid_cases:
            values = {
                "symbol": "INVALID_TEST",
                "direction": "BUY",
                "volume": 0.1,
                "entry_price": 100,
                "stop_loss": 95,
                "take_profit": 110,
                "risk_amount": 1,
            }
            values.update(overrides)

            with self.subTest(overrides=overrides):
                result = engine.create_trade_instruction(**values)
                self.assertFalse(result["success"])

    def test_duplicate_active_instruction_is_rejected(self):
        first = self.create_instruction()
        second = self.create_instruction()

        self.assertTrue(first["success"])
        self.assertFalse(second["success"])

        other_symbol = self.create_instruction("OTHER_SYMBOL")
        self.assertTrue(other_symbol["success"])

    def test_instruction_can_only_be_claimed_once(self):
        self.create_instruction()

        first_claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )
        second_claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_B"
        )

        self.assertTrue(first_claim["success"])
        self.assertTrue(first_claim["claimed"])
        self.assertFalse(second_claim["claimed"])

        instruction = first_claim["instruction"]
        self.assertEqual(instruction["claimed_by"], "BRIDGE_A")
        self.assertTrue(instruction.get("claim_token"))

    def test_claim_token_is_hidden_from_pending_and_history(self):
        self.create_instruction()

        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )
        token = claim["instruction"]["claim_token"]

        # A claimed instruction is no longer in the pending list.
        pending = engine.get_pending_instructions()
        self.assertEqual(pending["count"], 0)

        result = engine.update_execution_status(
            claim["instruction"]["instruction_id"],
            "DRY_RUN",
            {"mode": "DRY_RUN", "order_placed": False},
            bridge_id="BRIDGE_A",
            claim_token=token,
        )
        self.assertTrue(result["success"])

        history = engine.get_execution_history()
        self.assertEqual(history["count"], 1)
        self.assertNotIn("claim_token", history["history"][0])

    def test_wrong_bridge_or_token_cannot_complete_instruction(self):
        self.create_instruction()
        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        instruction_id = claim["instruction"]["instruction_id"]
        token = claim["instruction"]["claim_token"]

        wrong_bridge = engine.update_execution_status(
            instruction_id,
            "DRY_RUN",
            bridge_id="BRIDGE_B",
            claim_token=token,
        )
        wrong_token = engine.update_execution_status(
            instruction_id,
            "DRY_RUN",
            bridge_id="BRIDGE_A",
            claim_token="incorrect-token",
        )

        self.assertFalse(wrong_bridge["success"])
        self.assertFalse(wrong_token["success"])

    def test_invalid_execution_status_is_rejected(self):
        self.create_instruction()
        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        result = engine.update_execution_status(
            claim["instruction"]["instruction_id"],
            "PENDING",
            bridge_id="BRIDGE_A",
            claim_token=claim["instruction"]["claim_token"],
        )

        self.assertFalse(result["success"])

    def test_dry_run_is_saved_in_execution_history(self):
        self.create_instruction()
        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        result = engine.update_execution_status(
            claim["instruction"]["instruction_id"],
            "DRY_RUN",
            {
                "mode": "DRY_RUN",
                "order_placed": False,
                "message": "No order was sent.",
            },
            bridge_id="BRIDGE_A",
            claim_token=claim["instruction"]["claim_token"],
        )

        self.assertTrue(result["success"])

        history = engine.get_execution_history()
        self.assertEqual(history["count"], 1)

        record = history["history"][0]
        self.assertEqual(record["status"], "DRY_RUN")
        self.assertFalse(record["execution_result"]["order_placed"])

    def test_execution_history_survives_database_reinitialization(self):
        self.create_instruction()
        claim = engine.claim_pending_instruction(
            "TEST_SYMBOL", "BRIDGE_A"
        )

        engine.update_execution_status(
            claim["instruction"]["instruction_id"],
            "DRY_RUN",
            {"order_placed": False},
            bridge_id="BRIDGE_A",
            claim_token=claim["instruction"]["claim_token"],
        )

        engine.initialize_database()
        history = engine.get_execution_history()

        self.assertEqual(history["count"], 1)
        self.assertEqual(history["history"][0]["status"], "DRY_RUN")

    def test_unapproved_trade_cannot_create_instruction(self):
        result = engine.create_instruction_from_approved_trade({
            "success": True,
            "status": "REJECTED",
            "symbol": "TEST_SYMBOL",
        })

        self.assertFalse(result["success"])
        self.assertEqual(
            engine.get_pending_instructions()["count"], 0
        )

    def test_approved_trade_can_create_instruction(self):
        result = engine.create_instruction_from_approved_trade({
            "success": True,
            "status": "APPROVED",
            "symbol": "APPROVED_SYMBOL",
            "risk_assessment": {
                "approved": True,
                "direction": "BUY",
                "entry_price": 100,
                "stop_loss": 95,
                "take_profit": 110,
                "volume": 0.1,
                "risk_amount": 1,
            },
        })

        self.assertTrue(result["success"])
        self.assertEqual(
            result["instruction"]["symbol"], "APPROVED_SYMBOL"
        )


if __name__ == "__main__":
    unittest.main()

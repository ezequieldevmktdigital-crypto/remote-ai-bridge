import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from mcp.server.mcpserver.exceptions import ToolError

from server import mcp_server
from server.approval import (
    APPROVED,
    DENIED,
    ERROR,
    TIMEOUT,
    ApprovalConfigError,
    ApprovalDeniedError,
    ApprovalGate,
)
from tools import screen


class FakeApprover:
    """Aprovador falso: devolve a decisão combinada e registra o pedido."""

    def __init__(self, decision):
        self.decision = decision
        self.requests = []

    def request_approval(self, request, timeout_seconds):
        self.requests.append((request, timeout_seconds))
        if isinstance(self.decision, Exception):
            raise self.decision
        return self.decision


class ApprovalGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self.tmp.name) / "approval_actions.log"
        screen.stop_session()

    def tearDown(self):
        mcp_server.set_approval_gate(None)
        screen.stop_session()
        self.tmp.cleanup()

    def gate(self, decision, enabled=True, timeout_seconds=60):
        approver = FakeApprover(decision)
        gate = ApprovalGate(
            enabled=enabled,
            timeout_seconds=timeout_seconds,
            approver=approver,
            log_path=self.log_path,
        )
        mcp_server.set_approval_gate(gate)
        return approver

    def test_approved_bash_executes(self):
        approver = self.gate(APPROVED)
        result = mcp_server.bash_tool("echo aprovado-ok")
        self.assertEqual(result.exit_code, 0)
        self.assertIn("aprovado-ok", result.stdout)
        request, timeout = approver.requests[0]
        self.assertEqual(request.tool, "bash")
        self.assertEqual(request.detail, "echo aprovado-ok")
        self.assertEqual(timeout, 60)

    def test_denied_bash_does_not_execute(self):
        self.gate(DENIED)
        marker = Path(self.tmp.name) / "nao-deveria-existir.txt"
        with self.assertRaises(ToolError) as raised:
            mcp_server.bash_tool(f"echo x > {marker}")
        self.assertIn("negada", str(raised.exception))
        self.assertFalse(marker.exists())

    def test_timeout_denies(self):
        self.gate(TIMEOUT)
        with self.assertRaises(ToolError) as raised:
            mcp_server.bash_tool("echo nao-roda")
        self.assertIn("expirou", str(raised.exception))

    def test_gui_error_denies_fail_closed(self):
        self.gate(RuntimeError("sem display"))
        with self.assertRaises(ToolError) as raised:
            mcp_server.bash_tool("echo nao-roda")
        self.assertIn("negada", str(raised.exception))

    def test_error_decision_denies(self):
        gate = ApprovalGate(
            enabled=True,
            approver=FakeApprover(ERROR),
            log_path=self.log_path,
        )
        with self.assertRaises(ApprovalDeniedError) as raised:
            gate.require("bash", "Executar?", "echo x")
        self.assertEqual(raised.exception.decision, ERROR)

    def test_disabled_passes_straight_through(self):
        approver = self.gate(DENIED, enabled=False)
        result = mcp_server.bash_tool("echo sem-popup")
        self.assertEqual(result.exit_code, 0)
        self.assertIn("sem-popup", result.stdout)
        self.assertEqual(approver.requests, [])
        self.assertFalse(self.log_path.exists())

    def test_screen_start_denied_does_not_start(self):
        approver = self.gate(DENIED)
        with self.assertRaises(ToolError):
            mcp_server.screen_session_tool("start", minutes=5)
        self.assertFalse(screen.session_status()["active"])
        request, _ = approver.requests[0]
        self.assertEqual(request.tool, "screen_session")
        self.assertIn("5 minutos", request.detail)

    def test_screen_start_approved_starts(self):
        self.gate(APPROVED)
        result = mcp_server.screen_session_tool("start", minutes=5)
        self.assertTrue(result.active)

    def test_screen_stop_and_status_need_no_approval(self):
        approver = self.gate(DENIED)
        self.assertFalse(mcp_server.screen_session_tool("status").active)
        self.assertFalse(mcp_server.screen_session_tool("stop").active)
        self.assertEqual(approver.requests, [])

    def test_log_has_hash_not_command(self):
        self.gate(APPROVED)
        command = "echo segredo-que-nao-vai-pro-log"
        mcp_server.bash_tool(command)
        lines = self.log_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        self.assertEqual(entry["tool"], "bash")
        self.assertEqual(entry["decision"], APPROVED)
        self.assertEqual(
            entry["detail_sha256"],
            hashlib.sha256(command.encode("utf-8")).hexdigest(),
        )
        self.assertNotIn("segredo-que-nao-vai-pro-log", lines[0])
        self.assertIn("at", entry)

    def test_env_config(self):
        self.assertFalse(ApprovalGate.from_env({}).enabled)
        self.assertTrue(
            ApprovalGate.from_env(
                {"REMOTE_AI_BRIDGE_LOCAL_APPROVAL": "1"}
            ).enabled
        )
        self.assertTrue(
            ApprovalGate.from_env(
                {"REMOTE_AI_BRIDGE_LOCAL_APPROVAL": "true"}
            ).enabled
        )
        gate = ApprovalGate.from_env(
            {"REMOTE_AI_BRIDGE_APPROVAL_TIMEOUT_SECONDS": "30"}
        )
        self.assertEqual(gate.timeout_seconds, 30)
        with self.assertRaises(ApprovalConfigError):
            ApprovalGate.from_env(
                {"REMOTE_AI_BRIDGE_LOCAL_APPROVAL": "talvez"}
            )
        with self.assertRaises(ApprovalConfigError):
            ApprovalGate.from_env(
                {"REMOTE_AI_BRIDGE_APPROVAL_TIMEOUT_SECONDS": "abc"}
            )
        with self.assertRaises(ApprovalConfigError):
            ApprovalGate.from_env(
                {"REMOTE_AI_BRIDGE_APPROVAL_TIMEOUT_SECONDS": "0"}
            )


if __name__ == "__main__":
    unittest.main()

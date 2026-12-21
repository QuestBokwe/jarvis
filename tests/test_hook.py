"""Decision-table tests for .claude/hooks/block_unsafe.py.
Run: python -m pytest -q   (no extra installs needed)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "block_unsafe.py"
PW = "mcp__playwright__"
SNAP = '''- generic [ref=e1]:
  - button "Submit Application" [ref=e9] [cursor=pointer]
  - button "Next" [ref=e10] [cursor=pointer]
  - button [ref=e27] [cursor=pointer]:
    - paragraph [ref=e28]: Search
  - button [ref=e30] [cursor=pointer]:
    - generic [ref=e31]: Finish and send
  - checkbox "I agree to the terms" [ref=e40]
  - link "Apply" [ref=e58] [cursor=pointer]:
    - /url: https://example.com/redirect
  - button "Create Account" [ref=e60]
'''


class HookCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self.tmp.name) / "logs"
        self.snaps = Path(self.tmp.name) / "snaps"
        self.snaps.mkdir()
        (self.snaps / "page-2026-01-01T00-00-00-000Z.yml").write_text(SNAP, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, tool, inp=None, optin=False, raw=None):
        env = {**os.environ, "JARVIS_HOOK_DIR": str(self.logs), "JARVIS_SNAPSHOT_DIR": str(self.snaps)}
        env["JARVIS_ALLOW_SUBMIT"] = "1" if optin else ""
        data = raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": inp or {}})
        return subprocess.run([sys.executable, str(HOOK)], input=data, env=env,
                              capture_output=True, text=True).returncode

    def click(self, element, ref="zz", **kw):
        return self.call(PW + "browser_click", {"element": element, "ref": ref}, **kw)

    def fill(self):
        return self.call(PW + "browser_fill_form", {"fields": [{"name": "First name", "type": "textbox", "ref": "zz", "value": "x"}]})

    def nav(self, url="https://jobs.example.com/apply"):
        return self.call(PW + "browser_navigate", {"url": url})

    # ---- money, orders, credentials (online stores, payments, ads) ----
    def call_at(self, tool, level="3", optin=True):
        env = {**os.environ, "JARVIS_HOOK_DIR": str(self.logs), "JARVIS_SNAPSHOT_DIR": str(self.snaps),
               "JARVIS_ALLOW_SUBMIT": "1" if optin else "", "JARVIS_MAX_LEVEL": level}
        data = json.dumps({"tool_name": tool, "tool_input": {}})
        return subprocess.run([sys.executable, str(HOOK)], input=data, env=env, capture_output=True, text=True).returncode

    def test_money_and_order_tools_blocked_even_at_level_3_with_optin(self):
        for t in ("create_order", "add_to_cart", "merge_orders", "create_dispute", "cancel_dispute",
                  "verify_credentials", "create_service_order", "resubmit_service_order", "cancel_service_order",
                  "cancel_subscription", "place_order", "confirm_order", "create_invoice",
                  "checkout_cart", "pay_order", "purchase_label", "issue_refund", "create_campaign",
                  "update_budget", "set_bid", "transfer_funds"):
            self.assertEqual(self.call_at("mcp__store__" + t), 2, t)

    def test_payment_buttons_blocked_even_with_optin(self):
        for label in ("Place order", "Buy now", "Pay now", "Checkout", "Complete purchase", "Pay $24.99"):
            self.assertEqual(self.click(label, optin=True), 2, label)

    def test_store_reads_allowed(self):
        for t in ("search_products", "query_sku_details", "get_order_list", "get_pay_order_list",
                  "calculate_freight", "check_order_status", "check_login_status", "list_billing_history"):
            self.assertEqual(self.call_at("mcp__store__" + t, level="2", optin=False), 0, t)

    # ---- email and JS ----
    def test_email_send_family_blocked(self):
        for t in ("send_message", "reply", "forward", "trash_thread", "delete_draft", "share_file"):
            self.assertEqual(self.call("mcp__claude_ai_Gmail__" + t), 2, t)

    def test_drafts_and_reads_allowed(self):
        for t in ("create_draft", "update_draft", "search_threads", "get_thread"):
            self.assertEqual(self.call("mcp__claude_ai_Gmail__" + t), 0, t)
        self.assertEqual(self.call("mcp__claude_ai_Indeed__search_jobs"), 0)

    def test_page_js_blocked_even_with_optin(self):
        for t in ("browser_evaluate", "browser_run_code_unsafe"):
            self.assertEqual(self.call(PW + t), 2)
            self.assertEqual(self.call(PW + t, optin=True), 2)

    def test_fails_closed_on_garbage(self):
        self.assertEqual(self.call("", raw="not json"), 2)

    def test_job_agents_cannot_run_the_cli(self):
        env = {**os.environ, "JARVIS_HOOK_DIR": str(self.logs), "JARVIS_CHILD": "1"}
        for agent, want in (("job-reader", 2), ("onboard-researcher", 2), ("", 0)):
            data = json.dumps({"tool_name": "Bash", "agent_type": agent, "tool_input": {"command": "python jarvis_cli.py today"}})
            r = subprocess.run([sys.executable, str(HOOK)], input=data, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, want, agent)

    def test_non_mcp_tools_ignored(self):
        self.assertEqual(self.call("Bash", {"command": "ls"}), 0)

    # ---- navigation ----
    def test_only_http_pages(self):
        self.assertEqual(self.nav(), 0)
        for u in ("file:///C:/Users/me/.env", "javascript:document.forms[0].submit()", "data:text/html,x"):
            self.assertEqual(self.nav(u), 2, u)

    # ---- uploads (2026-12-14) ----
    def test_only_packet_files_can_be_uploaded(self):
        up = PW + "browser_file_upload"
        ok = ["data/applications/internships/Acme/resume.pdf", "data/resumes/base.docx",
              str(ROOT / "data" / "applications" / "x" / "cover_letter.txt")]
        for p in ok:
            self.assertEqual(self.call(up, {"paths": [p]}), 0, p)
        self.assertEqual(self.call(up, {"paths": []}), 0)  # cancels the file chooser
        for p in (".env", "data/profile.json", "data/applications/../../.env", "data/applications/../profile.json",
                  "data/applications/x/job.md", "data/applications/x/.env", "resume.pdf", "C:/Windows/win.ini",
                  "data/applications-evil/resume.pdf", "data/applications/x/a.env:resume.pdf"):
            for opt in (False, True):
                self.assertEqual(self.call(up, {"paths": [p]}, optin=opt), 2, p)
            self.assertEqual(self.call(up, {"paths": [ok[0], p]}), 2, p)  # one bad file blocks them all
            self.assertEqual(self.call(PW + "browser_drop", {"paths": [p]}), 2, p)

    def test_decision_log_rotates(self):
        self.logs.mkdir(exist_ok=True)
        log = self.logs / "hook_decisions.jsonl"
        log.write_text("x" * 2_100_000)
        self.nav()
        self.assertLess(log.stat().st_size, 5000)
        self.assertTrue((self.logs / "hook_decisions.jsonl.1").exists())

    # ---- the page-1 fix ----
    def test_apply_opens_form_when_page_is_clean(self):
        self.nav()
        self.assertEqual(self.click("Apply button"), 0)
        self.assertEqual(self.click("Apply Now"), 0)

    def test_apply_blocked_after_data_entered_then_reset_by_navigation(self):
        self.nav()
        self.fill()
        self.assertEqual(self.click("Apply button"), 2)
        self.nav()
        self.assertEqual(self.click("Apply button"), 0)

    def test_each_input_tool_marks_page_dirty(self):
        for tool, inp in (("browser_type", {"element": "Email", "ref": "zz", "text": "a"}),
                          ("browser_select_option", {"element": "State", "ref": "zz", "values": ["OH"]}),
                          ("browser_file_upload", {"paths": [str(ROOT / "data" / "applications" / "x" / "resume.pdf")]})):
            self.nav()
            self.assertEqual(self.call(PW + tool, inp), 0, tool)
            self.assertEqual(self.click("Apply"), 2, tool)

    def test_multi_page_controls_allowed_when_dirty(self):
        self.nav()
        self.fill()
        for label in ("Next", "Continue", "Save and continue", "Update", "Add another", "Add Education",
                      "Back", "Save job for later", "Application questions tab", "Upload resume", "Edit"):
            self.assertEqual(self.click(label), 0, label)

    def test_final_submit_always_blocked(self):
        for label in ("Submit", "Submit application", "Review and submit", "Finish", "Easy Apply",
                      "Quick Apply", "1-Click Apply", "Apply with LinkedIn", "Send application",
                      "Complete application", "Place order", "Pay now"):
            self.nav()
            self.assertEqual(self.click(label), 2, label)

    def test_account_and_consent_blocked_even_with_optin(self):
        for label in ("Create Account", "Create an account", "Sign up", "Register", "I agree", "Accept terms"):
            self.assertEqual(self.click(label), 2, label)
            self.assertEqual(self.click(label, optin=True), 2, label + " optin")

    def test_consent_checkbox_in_fill_form_blocked(self):
        r = self.call(PW + "browser_fill_form", {"fields": [{"name": "I agree to the terms", "type": "checkbox", "ref": "zz", "value": "true"}]})
        self.assertEqual(r, 2)
        r = self.call(PW + "browser_fill_form", {"fields": [{"name": "Box", "type": "checkbox", "ref": "e40", "value": "true"}]})
        self.assertEqual(r, 2, "resolved by ref")

    # ---- keys ----
    def test_enter_blocked_tab_allowed(self):
        for k in ("Enter", "Return", "NumpadEnter", "Control+Enter"):
            self.assertEqual(self.call(PW + "browser_press_key", {"key": k}), 2, k)
        for k in ("Tab", "ArrowDown", "Escape", "a"):
            self.assertEqual(self.call(PW + "browser_press_key", {"key": k}), 0, k)

    def test_type_with_submit_flag_blocked(self):
        self.assertEqual(self.call(PW + "browser_type", {"element": "Search", "ref": "zz", "text": "x", "submit": True}), 2)

    # ---- misleading descriptions ----
    def test_ref_lookup_beats_misleading_description(self):
        self.assertEqual(self.click("Next step button", ref="e9"), 2)
        self.assertEqual(self.click("Continue", ref="e30"), 2, "nested label")
        self.assertEqual(self.click("Proceed", ref="e60"), 2, "account")
        self.assertEqual(self.click("Next", ref="e10"), 0)
        self.assertEqual(self.click("Search", ref="e27"), 0)

    def test_newest_snapshot_is_used(self):
        newer = self.snaps / "page-2026-01-02T00-00-00-000Z.yml"
        newer.write_text('- button "Next" [ref=e9]\n', encoding="utf-8")
        os.utime(newer, (2_000_000_000, 2_000_000_000))
        self.assertEqual(self.click("Next", ref="e9"), 0)

    # ---- opt-in ----
    def test_optin_lifts_only_submit_class(self):
        self.nav()
        self.fill()
        self.assertEqual(self.click("Submit application", optin=True), 0)
        self.assertEqual(self.click("Apply", optin=True), 0)
        self.assertEqual(self.call(PW + "browser_press_key", {"key": "Enter"}, optin=True), 0)
        self.assertEqual(self.call("mcp__claude_ai_Gmail__send_message", optin=True), 2)

    # ---- state and log ----
    def test_corrupt_state_fails_safe(self):
        self.logs.mkdir(parents=True, exist_ok=True)
        (self.logs / "browser_state.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(self.click("Apply"), 2)

    def test_decisions_logged_without_typed_text(self):
        self.nav()
        self.call(PW + "browser_type", {"element": "Phone", "ref": "zz", "text": "SECRET-555-0100"})
        self.click("Submit")
        lines = [json.loads(x) for x in (self.logs / "hook_decisions.jsonl").read_text().splitlines()]
        self.assertEqual([x["decision"] for x in lines], ["allow", "allow", "block"])
        self.assertIn("reason", lines[-1])
        self.assertNotIn("SECRET", (self.logs / "hook_decisions.jsonl").read_text())


if __name__ == "__main__":
    unittest.main()

"""Synthetic HP scans. Browser routes never leave the fixture."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from core.engine import WarrantyEngine
from core.models import SourceConfidence, VendorType
from core.vendors.hp import HPVendorPlugin
from core.vendors.hp_form import PortalFailure, submit_form
from core.vendors.hp_worker import HPBrowserWorker
from interfaces.cli import run_cli_mode
from interfaces.web import WebInterfaceHandler


class ScanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.worker = HPBrowserWorker()
        self.dell = MagicMock()
        self.engine = WarrantyEngine(
            cache_path=str(Path(temp.name) / "cache.db"),
            vendors={
                VendorType.HP: HPVendorPlugin(worker=self.worker),
                VendorType.DELL: self.dell,
                VendorType.GENERIC: MagicMock(),
            },
        )
        self.engine.connectors["file"] = MagicMock()

    def test_detection_and_override(self):
        with patch.object(self.worker, "fetch_warranty") as fetch:
            self.engine.lookup_asset("MXLTEST001")
            fetch.assert_called_once_with("MXLTEST001")
            self.engine.lookup_asset("TEST123")
            self.dell.fetch_warranty.assert_called_once_with("TEST123", None)
            self.engine.lookup_asset("hp:test123")
            fetch.assert_called_with("TEST123")
            self.engine.lookup_asset("HP:TEST123:TEST#ABC")
            fetch.assert_called_with("TEST123:TEST#ABC")
            bad = self.engine.lookup_asset("HP::TEST")
            self.assertIs(self.engine.scan_history[0], bad)
            self.assertEqual(bad.serial_number, "")
            self.assertFalse(self.engine.print_asset_label(bad).success)
            self.assertEqual(fetch.call_count, 3)

    def test_next_request_recovers_after_failed_restart(self):
        worker = self.worker
        context = MagicMock()
        def initialize():
            worker._context = context

        with (
            patch.object(worker, "_init_browser", side_effect=RuntimeError("offline")) as init,
            patch.object(worker, "_scrape", side_effect=RuntimeError("browser closed")),
            patch.object(worker, "_is_crash", return_value=True),
        ):
            worker._process("TEST123")
            init.assert_called_once()
        with (
            patch.object(worker, "_init_browser", side_effect=initialize),
            patch.object(worker, "_scrape_page", return_value=None) as scrape,
        ):
            worker._process("TEST456")
            scrape.assert_called_once_with("TEST456", context.new_page.return_value)

    def test_web_scan_product_prompt_blocks_output(self):
        handler: Any = object.__new__(WebInterfaceHandler)
        handler.engine = self.engine
        handler.path = "/api/scan?serial=HP%3ATEST123&print=true"
        handler.send_json = MagicMock()
        with (
            patch.object(self.worker, "_init_browser"),
            patch.object(self.worker, "_scrape", side_effect=PortalFailure("Product required")),
        ):
            self.worker.start()
            try:
                handler.do_GET()
            finally:
                self.worker.stop()
        response = handler.send_json.call_args.args[0]
        self.assertEqual(response["serial"], "TEST123")
        self.assertEqual(response["lookup_error"], "Product required")
        self.assertFalse(response["print_result"]["success"])

    def test_cli_failure_blocks_output_and_redacts_errors(self):
        output = io.StringIO()
        with (
            patch.object(self.worker, "_init_browser"),
            patch.object(self.worker, "_scrape", side_effect=[
                TimeoutError("private trace"), RuntimeError("private trace"),
                PortalFailure("HP needs a product number."),
            ]),
            patch("interfaces.cli.WarrantyEngine", return_value=self.engine),
            patch("interfaces.cli.play_scan_beep"),
            patch("interfaces.cli.read_barcode_auto_submit",
                  side_effect=["HP:TEST123", "MXLTEST001", "MXLTEST002", "q"]),
            redirect_stdout(output),
        ):
            run_cli_mode("file")
        self.assertEqual(output.getvalue().count("[LABEL BLOCKED]"), 3)
        self.assertIn("timed out", output.getvalue())
        self.assertIn("portal unavailable", output.getvalue())
        self.assertIn("product number", output.getvalue())
        self.assertNotIn("private trace", output.getvalue())


class FormTests(unittest.TestCase):
    def test_prompt_requires_exact_product_and_serial(self):
        page = MagicMock()
        field, submit, sku, alert = (MagicMock() for _ in range(4))
        page.get_by_role.side_effect = lambda role, **kw: (
            submit if role == "button" else alert if role == "alert"
            else field if kw["name"].pattern.startswith("Serial") else sku
        )
        alert.filter.return_value.filter.return_value.first.is_visible.return_value = False
        snapshot = alert.filter.return_value.filter.return_value.evaluate_all
        snapshot.return_value = (
            "Coverage details\nHP TEST\nSerial: TEST123\nProduct: DEMO\n"
            "Coverage type\nTest\nService type\nSupport\nStatus\nActive\n"
            "Start date\nJanuary 1, 2099\nEnd date\nJanuary 1, 2100"
        )
        with self.assertRaisesRegex(PortalFailure, "product number"):
            submit_form(page, "TEST123")
        with self.assertRaisesRegex(PortalFailure, "product"):
            submit_form(page, "TEST123:OTHER")
        record = submit_form(page, "TEST123:DEMO")
        assert record is not None
        self.assertEqual(record.serial_number, "TEST123")
        sku.fill.assert_called_with("DEMO")
        field.fill.assert_called_with("TEST123")
        visible = alert.filter.return_value.filter.return_value.first.is_visible
        visible.side_effect = [True, True]
        with self.assertRaisesRegex(PortalFailure, "could not verify"):
            submit_form(page, "TEST123:DEMO")
        visible.side_effect = None
        sku.is_visible.return_value = False
        self.assertIsNotNone(submit_form(page, "TEST123"))
        # An alert can arrive after the early check during navigation.
        snapshot.side_effect = [None]
        with self.assertRaisesRegex(PortalFailure, "could not verify"):
            submit_form(page, "TEST123:DEMO")
        snapshot.side_effect = None
        snapshot.return_value += "\nSerial: OTHER"
        self.assertIsNone(submit_form(page, "TEST123"))

    def test_product_challenge(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            executable = pw.chromium.executable_path
            if not Path(executable).exists():
                self.skipTest("Chromium unavailable")
            browser = pw.chromium.launch(executable_path=executable)
            page = browser.new_page()
            html = """
            <input aria-label="Serial number" id="sn">
            <input aria-label="Product number" id="sku" hidden>
            <div role="alert" id="challenge" hidden>Unable to identify product</div>
            <button onclick="if(sku.hidden){sku.hidden=false;challenge.hidden=false}
            else {setTimeout(() => {history.pushState({}, '', '/warrantyresult/test');
            document.body.innerHTML = '<div>Coverage details</div><pre>\\nHP TEST\\nSerial: ' +
            sn.value + '\\nProduct: TEST#ABC\\nCoverage type\\nTest\\nService type\\nSupport\\nStatus\\nActive\\nStart date\\nJanuary 1, 2099\\nEnd date\\nJanuary 1, 2100</pre>'}, 350)}">Submit</button>
            """
            page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html"))
            for product in ("", ":OTHER", ":TEST#ABC"):
                page.goto("https://fixture.invalid/check-warranty")
                if product == ":TEST#ABC":
                    record = submit_form(page, "TEST123" + product)
                    assert record is not None
                    self.assertEqual(record.serial_number, "TEST123")
                    self.assertEqual(record.source_confidence, SourceConfidence.VERIFIED_LIVE)
                else:
                    with self.assertRaisesRegex(PortalFailure, "product"):
                        submit_form(page, "TEST123" + product)
            browser.close()

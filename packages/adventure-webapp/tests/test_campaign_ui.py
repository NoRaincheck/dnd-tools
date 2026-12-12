"""Exercise the campaign form and renderer without a running browser server."""

import shutil
import subprocess
from pathlib import Path

import pytest


def test_campaign_form_submits_both_adventures_and_renders_results():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [node, str(root / "tests/campaign_ui_smoke.cjs"), str(root / "src/adventure_webapp/static/app.js")],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "Both campaign form submissions" in result.stdout

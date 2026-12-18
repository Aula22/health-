"""The chart's axis arithmetic, run in Node with the real frontend/js/chart.js (no browser, no DOM)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

CHART = Path(__file__).resolve().parents[2] / "frontend" / "js" / "chart.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = r"""
const fs = require('fs'), vm = require('vm');
const sandbox = { window: {}, document: {} };
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), sandbox);
const c = sandbox.window.GAChart;
const input = JSON.parse(process.argv[2]);
console.log(JSON.stringify(input.map(([fn, arg]) => c[fn](arg))));
"""


def run(calls):
    out = subprocess.run(["node", "-e", SCRIPT, str(CHART), json.dumps(calls)],
                         capture_output=True, text=True, check=True, timeout=30)
    return json.loads(out.stdout)


@pytest.mark.parametrize("raw, expected", [
    (1, 1), (1.1, 2), (2, 2), (2.3, 2.5), (2.6, 5), (5, 5), (5.1, 10), (23, 25), (27.8, 50), (0.07, 0.1),
    (0.3, 0.5), (1234567, 2000000), (250000002, 500000000), (0, 1), (-3, 1),
])
def test_nice_step_picks_a_round_step_at_or_above_the_raw_step(raw, expected):
    assert run([["niceStep", raw]]) == [expected]
    if raw > 0:
        assert expected >= raw


@pytest.mark.parametrize("raw", [0.013, 0.7, 3, 7.7, 41, 99, 1500, 3.3e7, 8.9e11])
def test_nice_step_is_never_below_the_raw_step_and_at_most_double(raw):
    (step,) = run([["niceStep", raw]])
    assert raw <= step <= raw * 2.5 + 1e-12  # the steps 1, 2, 2.5, 5, 10 never jump by more than 2.5x


@pytest.mark.parametrize("step, expected", [(1, 0), (50, 0), (0.5, 1), (2.5, 1), (0.25, 2), (0.1, 1), (0.02, 2), (1e6, 0)])
def test_decimals_follow_the_step_so_labels_are_neither_rounded_wrongly_nor_padded(step, expected):
    assert run([["decimalsOf", step]]) == [expected]


@pytest.mark.parametrize("span, expected", [(1, 1), (5, 1), (6, 1), (7, 2), (22, 5), (60, 10), (200, 50), (500, 100)])
def test_year_labels_are_spaced_so_that_at_most_about_six_fit(span, expected):
    assert run([["niceYearStep", span]]) == [expected]

import json
from importlib import import_module
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = json.loads(
    (ROOT.parent / "data/exports/lab-verification-results.json").read_text(
        encoding="utf-8"
    )
)
MODULES = [
    "spv_cashflow",
    "residual_bands",
    "utilization_tco",
    "stay_recovery",
    "schedule_carry",
    "vendor_vs_rvi",
    "bom_oem",
    "index_governance",
]


@pytest.mark.parametrize(
    "module,expected",
    list(zip(MODULES, REFERENCE["labs"][: len(MODULES)], strict=True)),
)
def test_exact_golden(module, expected):
    assert import_module(f"packages.quant_kernel.{module}").simulate() == expected

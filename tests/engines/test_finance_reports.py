"""Pruebas del Motor 3 — reportes PDF Ejecutivo / Detallado / Comparativo."""

from datetime import date
from pathlib import Path

import pytest
from pypdf import PdfReader

from jomai.core.models import DailyContext, RateSource, ReportRequest, ReportType
from jomai.engines.finance import generate_report
from tests.mocks import factories as f


@pytest.fixture
def ctx(user):
    return DailyContext(user=user, today=date(2026, 12, 1), now=f.local(2026, 12, 1, 8))


def _generate(ctx, user, out: Path, report_type: ReportType, period="2026-11", **kw):
    request = ReportRequest(user_id=user.id, report_type=report_type, period=period, **kw)
    result = generate_report(ctx, request, f.make_finance_history(user), f.make_budgets(user),
                             f.make_exchange_rates(), out)
    pdf = PdfReader(result.data.file_path)
    text = "\n".join(page.extract_text() for page in pdf.pages)
    return result, pdf, text


def test_executive(ctx, user, tmp_path):
    result, pdf, text = _generate(ctx, user, tmp_path, ReportType.EXECUTIVE)
    report = result.data
    assert Path(report.file_path) == tmp_path / "jomai_executive_2026-11_bcv.pdf"
    assert report.page_count == len(pdf.pages) == 1
    for expected in ("Reporte Ejecutivo", "Noviembre 2026", "Tasa: BCV", "917,29", "1.500,00",
                     "Mercado", "Presupuestos excedidos"):
        assert expected in text, expected
    assert report.generated_at == ctx.now


def test_detailed(ctx, user, tmp_path):
    result, pdf, text = _generate(ctx, user, tmp_path, ReportType.DETAILED_BY_CATEGORY)
    for expected in ("Reporte Detallado", "Supermercado Gama", "Compra Central Madeirense",
                     "12.600,00 VES", "60,00", "Por comercio", "Extraordinario"):
        assert expected in text, expected
    assert result.data.page_count == len(pdf.pages)


def test_comparative(ctx, user, tmp_path):
    _, _, text = _generate(ctx, user, tmp_path, ReportType.MONTHLY_COMPARISON,
                           compare_with_months=2)
    for expected in ("Reporte Comparativo", "Septiembre 2026", "Octubre 2026", "Noviembre 2026",
                     "613,69", "917,29", "Var."):
        assert expected in text, expected


def test_request_rate_source_overrides_preference(ctx, user, tmp_path):
    result, _, text = _generate(ctx, user, tmp_path, ReportType.EXECUTIVE,
                                rate_source=RateSource.PARALLEL)
    assert result.data.file_path.endswith("jomai_executive_2026-11_parallel.pdf")
    assert "Tasa: Paralelo" in text and "886,13" in text


def test_empty_month_is_valid_pdf(ctx, user, tmp_path):
    for report_type in ReportType:
        _, pdf, text = _generate(ctx, user, tmp_path, report_type, period="2026-08")
        assert len(pdf.pages) >= 1
        assert "Agosto 2026" in text


def test_same_request_same_bytes(ctx, user, tmp_path):
    a, _, _ = _generate(ctx, user, tmp_path / "a", ReportType.DETAILED_BY_CATEGORY)
    b, _, _ = _generate(ctx, user, tmp_path / "b", ReportType.DETAILED_BY_CATEGORY)
    assert Path(a.data.file_path).read_bytes() == Path(b.data.file_path).read_bytes()
    assert a.data.id == b.data.id

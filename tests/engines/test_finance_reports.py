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
    assert Path(report.file_path) == tmp_path / str(user.id) / "jomai_executive_2026-11_bcv_usd.pdf"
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
    assert result.data.file_path.endswith("jomai_executive_2026-11_parallel_usd.pdf")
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


# --- Correcciones de la revisión final ---------------------------------------


def test_untrusted_text_is_escaped(ctx, user, tmp_path):
    from decimal import Decimal

    from jomai.core.models import Money, Transaction

    evil_user = user.model_copy(update={"name": "Ana <b>& Co"})
    c = ctx.model_copy(update={"user": evil_user})
    texts = ["Factura <pendiente", "Pago <Cantv>", "Compra en A&B",
             "<a href='http://evil.example/'>clic</a>", "x <img src='/etc/passwd'/>"]
    txs = [Transaction(user_id=user.id, occurred_at=f.local(2026, 11, 10 + i, 12),
                       description=t, merchant=t, amount=Money(amount=Decimal(5)))
           for i, t in enumerate(texts)]
    request = ReportRequest(user_id=user.id, report_type=ReportType.DETAILED_BY_CATEGORY,
                            period="2026-11")
    result = generate_report(c, request, txs, [], f.make_exchange_rates(), tmp_path)
    text = "\n".join(p.extract_text() for p in PdfReader(result.data.file_path).pages)
    for t in ["Factura <pendiente", "Pago <Cantv>", "Compra en A&B", "Ana <b>& Co"]:
        assert t in text, t
    assert "/etc/passwd" in text  # se muestra como texto, no se intenta abrir


def test_distinct_reports_do_not_share_file(ctx, user, tmp_path):
    usd, _, _ = _generate(ctx, user, tmp_path, ReportType.EXECUTIVE)
    ves, _, _ = _generate(ctx, user, tmp_path, ReportType.EXECUTIVE, currency="VES")
    three, _, _ = _generate(ctx, user, tmp_path, ReportType.MONTHLY_COMPARISON)
    six, _, _ = _generate(ctx, user, tmp_path, ReportType.MONTHLY_COMPARISON,
                          compare_with_months=6)
    paths = {r.data.file_path for r in (usd, ves, three, six)}
    assert len(paths) == 4
    assert all(str(user.id) in p for p in paths)


def test_warnings_are_printed_in_pdf(ctx, user, tmp_path):
    _, _, text = _generate(ctx, user, tmp_path, ReportType.EXECUTIVE, currency="COP")
    assert "Avisos" in text and "sin tasa" in text.lower()


def test_long_comparison_is_split_into_readable_tables(ctx, user):
    from reportlab.platypus import Table

    from jomai.engines.finance.reports import _comparative
    from jomai.engines.finance.summary import summarize_month

    periods = [f"{2025 + (10 + k) // 12}-{(10 + k) % 12 + 1:02d}" for k in range(25)]
    summaries = [summarize_month(ctx, [], [], [], p).data for p in periods]
    tables = [x for x in _comparative(summaries, include_charts=True) if isinstance(x, Table)]
    assert len(tables) >= 4
    assert all(len(t._cellvalues[0]) <= 8 for t in tables)

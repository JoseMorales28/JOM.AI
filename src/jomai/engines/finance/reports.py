"""Generador de reportes PDF: Ejecutivo, Detallado y Comparativo (Motor 3).

Clasifica y resume con la tasa elegida (petición o preferencia del usuario) y escribe el PDF
con reportlab en modo ``invariant`` (mismas entradas ⇒ mismos bytes).
Ver ``docs/superpowers/specs/2026-12-01-motor3-finanzas-design.md`` §5.4.
"""

from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from jomai.core.models import (
    Budget,
    DailyContext,
    EngineName,
    EngineResult,
    ExchangeRate,
    ExpenseCategory,
    ExpenseNature,
    GeneratedReport,
    MonthlySummary,
    RateSource,
    ReportRequest,
    ReportType,
    Transaction,
    TransactionDirection,
)

from .._common import stable_id
from .classifier import classify_transactions
from .rates import RateTable
from .summary import period_of, summarize_month

MONTH_NAMES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
               "Septiembre", "Octubre", "Noviembre", "Diciembre")
REPORT_TITLES = {
    ReportType.EXECUTIVE: "Reporte Ejecutivo",
    ReportType.DETAILED_BY_CATEGORY: "Reporte Detallado",
    ReportType.MONTHLY_COMPARISON: "Reporte Comparativo",
}
RATE_LABELS = {RateSource.BCV: "BCV", RateSource.BINANCE_P2P: "Binance P2P",
               RateSource.PARALLEL: "Paralelo"}
CATEGORY_LABELS = {
    ExpenseCategory.HOUSING: "Vivienda", ExpenseCategory.UTILITIES: "Servicios",
    ExpenseCategory.GROCERIES: "Mercado", ExpenseCategory.DINING: "Restaurantes",
    ExpenseCategory.TRANSPORT: "Transporte", ExpenseCategory.HEALTH: "Salud",
    ExpenseCategory.EDUCATION: "Educación", ExpenseCategory.ENTERTAINMENT: "Entretenimiento",
    ExpenseCategory.SUBSCRIPTIONS: "Suscripciones", ExpenseCategory.SHOPPING: "Compras",
    ExpenseCategory.DEBT: "Deudas", ExpenseCategory.SAVINGS_INVESTMENT: "Ahorro e inversión",
    ExpenseCategory.INCOME: "Ingresos", ExpenseCategory.OTHER: "Otros",
}
NATURE_LABELS = {ExpenseNature.FIXED: "Fijo", ExpenseNature.VARIABLE: "Variable",
                 ExpenseNature.RECURRING: "Recurrente",
                 ExpenseNature.EXTRAORDINARY: "Extraordinario"}
MONTHS_PER_TABLE = 6
"""Columnas de meses por tabla del Comparativo (más se vuelve ilegible en A4)."""
PALETTE = [colors.HexColor(c) for c in ("#2a6f97", "#e07a5f", "#81b29a", "#f2cc8f",
                                        "#3d405b", "#9c89b8", "#c9ada7", "#6d6875")]
HEADER_BG = colors.HexColor("#2a6f97")

STYLES = getSampleStyleSheet()
TITLE = ParagraphStyle("JomTitle", parent=STYLES["Title"], fontSize=18, spaceAfter=4)
SUBTITLE = ParagraphStyle("JomSub", parent=STYLES["Normal"], fontSize=9,
                          textColor=colors.HexColor("#555555"), spaceAfter=10)
H2 = ParagraphStyle("JomH2", parent=STYLES["Heading2"], fontSize=12, spaceBefore=8,
                    spaceAfter=4)
BODY = STYLES["Normal"]
SMALL = ParagraphStyle("JomSmall", parent=BODY, fontSize=8, leading=10)


# ---------------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------------


def fmt(amount: Decimal) -> str:
    """Formato es-VE: 1.500,00."""
    return f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def month_label(period: str) -> str:
    year, month = period.split("-")
    return f"{MONTH_NAMES[int(month) - 1]} {year}"


def short_month_label(period: str) -> str:
    year, month = period.split("-")
    return f"{MONTH_NAMES[int(month) - 1][:3].lower()} {year[2:]}"


def text(value: str, style: ParagraphStyle = SMALL) -> Paragraph:
    """Texto de usuario como párrafo: siempre escapado (nunca se interpreta como markup)."""
    return Paragraph(escape(value), style)


def shift_period(period: str, months: int) -> str:
    year, month = (int(p) for p in period.split("-"))
    index = year * 12 + month - 1 + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _table(rows: list[list], widths: list[float], align_right_from: int = 1) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("ALIGN", (align_right_from, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6f8")]),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def _pie(summary: MonthlySummary) -> Drawing | None:
    rows = [r for r in summary.by_category if r.total.amount > 0]
    if not rows:
        return None
    top, rest = rows[:6], rows[6:]
    data = [float(r.total.amount) for r in top]
    labels = [CATEGORY_LABELS[r.category] for r in top]
    if rest:
        data.append(float(sum(r.total.amount for r in rest)))
        labels.append("Resto")
    total = sum(data)
    drawing = Drawing(17 * cm, 5.2 * cm)
    pie = Pie()
    pie.x, pie.y, pie.width, pie.height = 2 * cm, 0.3 * cm, 4.4 * cm, 4.4 * cm
    pie.data = data
    pie.slices.strokeColor = colors.white
    for i in range(len(data)):
        pie.slices[i].fillColor = PALETTE[i % len(PALETTE)]
    drawing.add(pie)
    legend = Legend()
    legend.x, legend.y = 8.5 * cm, 4.6 * cm
    legend.fontName, legend.fontSize = "Helvetica", 8
    legend.alignment = "right"
    legend.columnMaximum = 8
    legend.colorNamePairs = [
        (PALETTE[i % len(PALETTE)],
         f"{label}: {fmt(Decimal(str(value)))} ({value / total * 100:.0f} %)")
        for i, (label, value) in enumerate(zip(labels, data, strict=True))
    ]
    drawing.add(legend)
    return drawing


def _bars(labels: list[str], values: list[Decimal]) -> Drawing:
    many = len(labels) > MONTHS_PER_TABLE
    drawing = Drawing(17 * cm, 5.5 * cm)
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 1.5 * cm, 0.8 * cm, 14 * cm, 4.2 * cm
    chart.data = [[float(v) for v in values]]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontName = chart.valueAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 6 if many else 7
    chart.valueAxis.labels.fontSize = 7
    if many:
        chart.categoryAxis.labels.angle = 45
        chart.categoryAxis.labels.boxAnchor = "ne"
    chart.valueAxis.valueMin = 0
    chart.bars[0].fillColor = PALETTE[0]
    drawing.add(chart)
    return drawing


# ---------------------------------------------------------------------------
# Secciones
# ---------------------------------------------------------------------------


def _kpis(summary: MonthlySummary) -> Table:
    income, expenses = summary.total_income.amount, summary.total_expenses.amount
    balance = income - expenses
    saving = f"{fmt(balance / income * 100)} %" if income > 0 else "—"
    cur = summary.total_income.currency
    return _table([
        ["Indicador", f"Valor ({cur})"],
        ["Ingresos", fmt(income)],
        ["Gastos", fmt(expenses)],
        ["Balance", fmt(balance)],
        ["Tasa de ahorro", saving],
    ], [8 * cm, 5 * cm])


def _executive(summary: MonthlySummary, include_charts: bool) -> list[Flowable]:
    story: list[Flowable] = [Paragraph("Indicadores del mes", H2), _kpis(summary)]

    story.append(Paragraph("Principales categorías de gasto", H2))
    top = summary.by_category[:3]
    if top:
        story.append(_table(
            [["Categoría", "Total", "Transacciones"]]
            + [[CATEGORY_LABELS[r.category], fmt(r.total.amount), str(r.transaction_count)]
               for r in top],
            [8 * cm, 4 * cm, 3 * cm]))
    else:
        story.append(Paragraph("Sin gastos registrados.", BODY))

    story.append(Paragraph("Presupuestos excedidos", H2))
    exceeded = [r for r in summary.by_category
                if r.budget_limit and r.total.amount > r.budget_limit.amount]
    if exceeded:
        story.append(_table(
            [["Categoría", "Gastado", "Límite", "Exceso"]]
            + [[CATEGORY_LABELS[r.category], fmt(r.total.amount), fmt(r.budget_limit.amount),
                fmt(r.total.amount - r.budget_limit.amount)] for r in exceeded],
            [6 * cm, 3.5 * cm, 3.5 * cm, 3.5 * cm]))
    else:
        story.append(Paragraph("Ningún presupuesto excedido.", BODY))

    story.append(Paragraph("Gasto por naturaleza", H2))
    if summary.by_nature:
        story.append(_table(
            [["Naturaleza", "Total"]]
            + [[label, fmt(summary.by_nature[n].amount)]
               for n, label in NATURE_LABELS.items() if n in summary.by_nature],
            [8 * cm, 5 * cm]))
    else:
        story.append(Paragraph("Sin gastos clasificados.", BODY))

    if include_charts and (chart := _pie(summary)):
        story.append(KeepTogether([Paragraph("Distribución por categoría", H2), chart]))
    return story


def _detailed(
    ctx: DailyContext, summary: MonthlySummary, month_txs: list[Transaction],
    table: RateTable, source: RateSource, include_charts: bool,
) -> list[Flowable]:
    tz = ZoneInfo(ctx.user.regional.timezone)
    cur = summary.total_income.currency
    story: list[Flowable] = [Paragraph("Indicadores del mes", H2), _kpis(summary)]

    story.append(Paragraph("Por categoría", H2))
    rows = [["Categoría", "Total", "N.º", "Presupuesto", "% usado"]]
    for r in summary.by_category:
        limit = r.budget_limit.amount if r.budget_limit else None
        used = f"{fmt(r.total.amount / limit * 100)} %" if limit else "—"
        rows.append([CATEGORY_LABELS[r.category], fmt(r.total.amount), str(r.transaction_count),
                     fmt(limit) if limit is not None else "—", used])
    if len(rows) == 1:
        rows.append(["Sin gastos", "", "", "", ""])
    story.append(_table(rows, [5 * cm, 3 * cm, 1.5 * cm, 3 * cm, 2.5 * cm]))
    if include_charts and (chart := _pie(summary)):
        story.append(chart)

    converted: list[tuple[Transaction, Decimal | None]] = []
    for tx in sorted(month_txs, key=lambda t: (t.occurred_at, t.description)):
        money = table.convert(tx.amount, cur, tx.occurred_at.astimezone(tz).date(), source)
        converted.append((tx, money.amount if money else None))

    story.append(Paragraph("Por comercio o concepto", H2))
    by_merchant: dict[str, list[Decimal]] = {}
    for tx, amount in converted:
        if tx.direction == TransactionDirection.EXPENSE and amount is not None:
            by_merchant.setdefault(tx.merchant or tx.description, []).append(amount)
    merchant_rows = [["Por comercio", "Total", "N.º"]] + [
        [text(name), fmt(sum(v, Decimal(0))), str(len(v))]
        for name, v in sorted(by_merchant.items(), key=lambda kv: (-sum(kv[1]), kv[0]))
    ]
    if len(merchant_rows) == 1:
        merchant_rows.append(["Sin gastos", "", ""])
    story.append(_table(merchant_rows, [9 * cm, 3 * cm, 2 * cm]))

    story.append(Paragraph("Transacciones", H2))
    tx_rows = [["Fecha", "Descripción", "Categoría", "Naturaleza", "Monto original", cur]]
    for tx, amount in converted:
        if tx.direction == TransactionDirection.TRANSFER:
            category = "Transferencia"
        else:
            category = CATEGORY_LABELS[tx.category] if tx.category else "—"
        tx_rows.append([
            tx.occurred_at.astimezone(tz).strftime("%d/%m"),
            text(tx.description),
            category,
            NATURE_LABELS[tx.nature] if tx.nature else "—",
            f"{fmt(tx.amount.amount)} {tx.amount.currency}",
            fmt(amount) if amount is not None else "sin tasa",
        ])
    if len(tx_rows) == 1:
        tx_rows.append(["", "Sin transacciones", "", "", "", ""])
    story.append(_table(tx_rows, [1.3 * cm, 5 * cm, 2.8 * cm, 2.6 * cm, 3 * cm, 2.3 * cm],
                        align_right_from=4))
    return story


def _comparative(summaries: list[MonthlySummary], include_charts: bool) -> list[Flowable]:
    labels = [month_label(s.period) for s in summaries]
    story: list[Flowable] = [Paragraph("Evolución del gasto por categoría", H2)]
    categories = sorted({r.category for s in summaries for r in s.by_category},
                        key=lambda c: CATEGORY_LABELS[c])

    def total(s: MonthlySummary, category: ExpenseCategory) -> Decimal:
        return next((r.total.amount for r in s.by_category if r.category == category),
                    Decimal(0))

    def variation(last: Decimal, previous: Decimal) -> str:
        return f"{fmt((last - previous) / previous * 100)} %" if previous > 0 else "—"

    names = [CATEGORY_LABELS[c] for c in categories] + ["Total gastos", "Ingresos"]
    series = [[total(s, c) for s in summaries] for c in categories]
    expenses = [s.total_expenses.amount for s in summaries]
    series += [expenses, [s.total_income.amount for s in summaries]]

    header = ParagraphStyle("JomHead", parent=SMALL, textColor=colors.white,
                            fontName="Helvetica-Bold", alignment=2)
    indices = list(range(len(summaries)))
    chunks = [indices[i:i + MONTHS_PER_TABLE] for i in range(0, len(indices), MONTHS_PER_TABLE)]
    for n, chunk in enumerate(chunks):
        last = n == len(chunks) - 1
        rows = [["Categoría", *[Paragraph(labels[i], header) for i in chunk],
                 *(["Var. %"] if last else [])]]
        for name, values in zip(names, series, strict=True):
            var = [variation(values[-1], values[-2]) if len(values) > 1 else "—"] if last else []
            rows.append([name, *[fmt(values[i]) for i in chunk], *var])
        width = 13 * cm / (len(rows[0]) - 1)
        table = _table(rows, [4 * cm, *[width] * (len(rows[0]) - 1)])
        table.setStyle(TableStyle([("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold")]))
        story += [table, Spacer(1, 0.3 * cm)]
    if include_charts:
        short = [short_month_label(s.period) for s in summaries]
        bar_labels = short if len(summaries) > MONTHS_PER_TABLE else labels
        story.append(KeepTogether([Paragraph("Gasto total por mes", H2),
                                   _bars(bar_labels, expenses)]))
    return story


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def generate_report(
    ctx: DailyContext,
    request: ReportRequest,
    transactions: list[Transaction],
    budgets: list[Budget],
    rates: list[ExchangeRate],
    output_dir: Path,
) -> EngineResult[GeneratedReport]:
    """Genera el PDF pedido en ``output_dir`` y devuelve su ``GeneratedReport``."""
    source = request.rate_source or ctx.user.regional.preferred_rate_source
    tz = ZoneInfo(ctx.user.regional.timezone)
    classified = classify_transactions(ctx, transactions, rates)
    warnings = list(classified.warnings)

    def summary_for(period: str) -> MonthlySummary:
        result = summarize_month(ctx, classified.data, budgets, rates, period,
                                 request.currency, source)
        warnings.extend(result.warnings)
        return result.data

    title = REPORT_TITLES[request.report_type]
    story: list[Flowable] = [
        Paragraph(f"{title} — {month_label(request.period)}", TITLE),
        text(f"Moneda: {request.currency} · Tasa: {RATE_LABELS[source]} · "
             f"Generado: {ctx.now.astimezone(tz):%d/%m/%Y %H:%M} · {ctx.user.name}", SUBTITLE),
    ]
    if request.report_type == ReportType.EXECUTIVE:
        story += _executive(summary_for(request.period), request.include_charts)
    elif request.report_type == ReportType.DETAILED_BY_CATEGORY:
        month_txs = [t for t in classified.data
                     if period_of(t.occurred_at.astimezone(tz).date()) == request.period]
        story += _detailed(ctx, summary_for(request.period), month_txs, RateTable(rates), source,
                           request.include_charts)
    else:
        periods = [shift_period(request.period, -k)
                   for k in range(request.compare_with_months, -1, -1)]
        story += _comparative([summary_for(p) for p in periods], request.include_charts)
    warnings = list(dict.fromkeys(warnings))
    if warnings:
        story.append(Paragraph("Avisos", H2))
        story += [text(f"• {w}") for w in warnings]
    story += [Spacer(1, 0.4 * cm),
              Paragraph("Montos convertidos con la tasa vigente en la fecha de cada "
                        "transacción. Generado por JOM.AI.", SMALL)]

    # Un subdirectorio por usuario y un nombre que distingue todo lo que cambia el contenido.
    user_dir = output_dir / str(ctx.user.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    months = (f"_{request.compare_with_months}m"
              if request.report_type == ReportType.MONTHLY_COMPARISON else "")
    path = user_dir / (f"jomai_{request.report_type.value}_{request.period}_{source.value}_"
                       f"{request.currency.lower()}{months}.pdf")
    pages: list[int] = []

    def footer(canvas, doc) -> None:
        pages.append(canvas.getPageNumber())
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#888888"))
        canvas.drawRightString(A4[0] - 1.5 * cm, 1 * cm, f"JOM.AI · página {canvas.getPageNumber()}")

    doc = SimpleDocTemplate(
        str(path), pagesize=A4, invariant=1, title=f"{title} {request.period}", author="JOM.AI",
        leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.5 * cm, bottomMargin=1.5 * cm,
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)

    report = GeneratedReport(
        id=stable_id("report", ctx.user.id, request.report_type, request.period, source,
                     request.currency, request.compare_with_months),
        created_at=ctx.now, updated_at=ctx.now, user_id=ctx.user.id, request_id=request.id,
        file_path=str(path), generated_at=ctx.now, page_count=max(pages),
    )
    return EngineResult[GeneratedReport](
        engine=EngineName.FINANCE, user_id=ctx.user.id, data=report,
        warnings=warnings,
    )

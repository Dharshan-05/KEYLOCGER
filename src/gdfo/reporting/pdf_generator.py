"""Consolidated 14-section ReportLab PDF, Markdown, and TXT report generator for GDFO."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.platypus.frames import Frame
from reportlab.platypus.tableofcontents import TableOfContents

from gdfo.analysis.evidence_manager import EvidenceConfidenceManager
from gdfo.analysis.timeline_engine import TimelineReconstructionEngine
from gdfo.core.time_utils import format_utc_to_bundle, now_bundle, parse_iso_utc
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_layout import (
    FN_COMBO_KEYS,
    build_windows_keyboard_layout,
    detect_fn_hardware_capability,
    format_function_layer_display,
    key_group_for_id,
    query_filtered_keyboard_analytics,
)
from gdfo.monitoring.app_access_manager import _is_temp_or_uninstaller
from gdfo.reporting.external_log_reader import ExternalKeyloggerLogSummary, load_external_keylogger_log
from gdfo.reporting.report_model import (
    EvidenceAvailability,
    classify_section_status,
    compute_effective_session_duration,
    validate_reconciliation,
)

CHARCOAL = colors.HexColor("#141619")
CRIMSON = colors.HexColor("#B91C1C")
SLATE = colors.HexColor("#334155")
LIGHT_BG = colors.HexColor("#F8FAFC")
BORDER_GRAY = colors.HexColor("#CBD5E1")


@dataclass(slots=True)
class GeneratedReportResult:
    """Metadata for a generated consolidated forensic report."""

    report_id: str
    scope_id: str
    pdf_path: Path
    markdown_path: Path | None
    txt_path: Path | None
    json_path: Path | None
    pdf_sha256: str
    page_count: int
    section_count: int = 11
    reconciliation_totals: dict[str, int] = field(default_factory=dict)
    last_updated_path: Path | None = None
    report_version: int = 1
    evidence_watermark: str = ""
    overall_health: str = "HEALTHY"
    validation_checks: dict[str, str] = field(default_factory=dict)


def compute_evidence_watermark(db: ForensicsDatabase) -> str:
    """Compute a deterministic hash watermark of current forensic evidence."""
    counts: dict[str, Any] = {}
    for tbl, col in (
        ("sessions", "start_utc"),
        ("events", "utc_timestamp"),
        ("keyboard_stats", "window_end_utc"),
        ("application_usage", "start_utc"),
        ("file_changes", "utc_timestamp"),
        ("document_snapshots", "last_modified_utc"),
        ("document_text_events", "utc_timestamp"),
    ):
        row = db.fetch_one(f"SELECT COUNT(*) AS cnt, MAX({col}) AS latest FROM {tbl}")
        counts[tbl] = {"cnt": int(row["cnt"]) if row else 0, "latest": row["latest"] if row else None}
    kb_sum_row = db.fetch_one("SELECT COALESCE(SUM(total_keys), 0) AS total_keys FROM keyboard_stats")
    counts["keyboard_total_keys"] = int(kb_sum_row["total_keys"]) if kb_sum_row else 0
    raw = json.dumps(counts, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class _ForensicDocTemplate(BaseDocTemplate):
    """Custom ReportLab template with dark cover and numbered forensic headers/footers."""

    def __init__(self, filename: str, scope_name: str, scope_id: str, **kwargs: Any) -> None:
        super().__init__(filename, pagesize=A4, **kwargs)
        self.scope_name = scope_name
        self.scope_id = scope_id
        self.page_count = 0

        cover_frame = Frame(20 * mm, 25 * mm, A4[0] - 40 * mm, A4[1] - 50 * mm, id="cover")
        body_frame = Frame(18 * mm, 20 * mm, A4[0] - 36 * mm, A4[1] - 40 * mm, id="body")
        land_w, land_h = landscape(A4)
        land_frame = Frame(16 * mm, 18 * mm, land_w - 32 * mm, land_h - 36 * mm, id="landscape_body")
        self.addPageTemplates(
            [
                PageTemplate(id="Cover", frames=[cover_frame], onPage=self._draw_cover_bg),
                PageTemplate(id="Body", frames=[body_frame], onPage=self._draw_header_footer),
                PageTemplate(id="LandscapeBody", frames=[land_frame], pagesize=landscape(A4), onPage=self._draw_landscape_header_footer),
            ]
        )

    def _draw_landscape_header_footer(self, canvas: Any, doc: Any) -> None:
        canvas.saveState()
        self.page_count = max(self.page_count, doc.page)
        land_w, land_h = landscape(A4)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(SLATE)
        canvas.drawString(16 * mm, land_h - 12 * mm, f"GDFO — GLOBAL DIGITAL FORENSICS & OBSERVATION  |  {self.scope_name} (FULL KEYBOARD HEATMAP)")
        canvas.setStrokeColor(CRIMSON)
        canvas.setLineWidth(0.7)
        canvas.line(16 * mm, land_h - 14 * mm, land_w - 16 * mm, land_h - 14 * mm)
        canvas.setFont("Helvetica", 8)
        canvas.drawString(16 * mm, 10 * mm, "CONFIDENTIAL FORENSIC REPORT — EVIDENCE-BOUND")
        canvas.drawRightString(land_w - 16 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    def _draw_cover_bg(self, canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(CHARCOAL)
        canvas.rect(0, 0, A4[0], A4[1], stroke=0, fill=1)
        # Left vertical crimson accent bar & top crimson banner
        canvas.setFillColor(CRIMSON)
        canvas.rect(0, 0, 5 * mm, A4[1], stroke=0, fill=1)
        canvas.rect(0, A4[1] - 14 * mm, A4[0], 14 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.drawString(20 * mm, A4[1] - 9 * mm, "GDFO // GLOBAL DIGITAL FORENSICS & OBSERVATION")
        canvas.drawRightString(A4[0] - 20 * mm, A4[1] - 9 * mm, "EVIDENCE-BOUND DOSSIER")

        # Subtle structural frame & bottom footer rule
        canvas.setStrokeColor(colors.HexColor("#2D3340"))
        canvas.setLineWidth(0.8)
        canvas.rect(18 * mm, 24 * mm, A4[0] - 36 * mm, A4[1] - 48 * mm, stroke=1, fill=0)
        canvas.setFillColor(CRIMSON)
        canvas.rect(20 * mm, 28 * mm, A4[0] - 40 * mm, 1.5, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#94A3B8"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(20 * mm, 18 * mm, "CONFIDENTIAL FORENSIC REPORT  •  CONSENT-BASED SYSTEM OBSERVATION")
        canvas.drawRightString(A4[0] - 20 * mm, 18 * mm, "SHA-256 VERIFIED")
        canvas.restoreState()

    def _draw_header_footer(self, canvas: Any, doc: Any) -> None:
        canvas.saveState()
        self.page_count = max(self.page_count, doc.page)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(SLATE)
        canvas.drawString(18 * mm, A4[1] - 14 * mm, f"GDFO — GLOBAL DIGITAL FORENSICS & OBSERVATION  |  {self.scope_name}")
        canvas.setStrokeColor(CRIMSON)
        canvas.setLineWidth(0.7)
        canvas.line(18 * mm, A4[1] - 16 * mm, A4[0] - 18 * mm, A4[1] - 16 * mm)

        canvas.setFont("Helvetica", 8)
        canvas.drawString(18 * mm, 12 * mm, "CONFIDENTIAL FORENSIC REPORT — EVIDENCE-BOUND")
        canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"Page {doc.page}")
        canvas.restoreState()

    def afterFlowable(self, flowable: Any) -> None:
        if isinstance(flowable, Paragraph) and flowable.style.name == "CoverTitle":
            self.notify("TOCEntry", (0, "1. Cover Page", self.page))
            return

        paragraphs: list[Paragraph] = []

        def collect_paragraphs(item: Any) -> None:
            if isinstance(item, Paragraph):
                paragraphs.append(item)
            elif isinstance(item, KeepTogether):
                for child in item._content:
                    collect_paragraphs(child)
            elif isinstance(item, Table):
                for row in item._cellvalues:
                    for cell in row:
                        collect_paragraphs(cell)
            elif isinstance(item, (list, tuple)):
                for child in item:
                    collect_paragraphs(child)

        collect_paragraphs(flowable)
        for paragraph in paragraphs:
            if paragraph.style.name == "ForensicH1":
                self.notify("TOCEntry", (0, paragraph.getPlainText(), self.page))
                break


def _fmt_ts_compact(ts_str: str | None) -> str:
    """Format ISO-8601 UTC timestamp compactly so table cells never wrap mid-microsecond."""
    raw = str(ts_str or "-")
    if len(raw) >= 19 and "T" in raw:
        return f"{raw[:10]} {raw[11:19]} UTC"
    return raw


def _build_activity_chart(counts_by_source: dict[str, int]) -> Drawing:
    """Create a framed ReportLab bar chart summarizing forensic events by source."""
    drawing = Drawing(493, 185)
    drawing.add(Rect(0, 0, 493, 185, fillColor=LIGHT_BG, strokeColor=BORDER_GRAY, strokeWidth=0.6, rx=4, ry=4))
    drawing.add(String(14, 167, "Timeline Events by Source", fontName="Helvetica-Bold", fontSize=9.5, fillColor=CHARCOAL))
    if not counts_by_source:
        drawing.add(String(14, 88, "No recorded events to chart.", fontSize=9.5, fillColor=SLATE))
        return drawing

    labels = list(counts_by_source.keys())[:8]
    values = [counts_by_source[k] for k in labels]
    chart = VerticalBarChart()
    chart.x = 46
    chart.y = 42
    chart.height = 108
    chart.width = 428
    chart.data = [values]
    chart.categoryAxis.categoryNames = [lbl[:18] for lbl in labels]
    chart.categoryAxis.labels.boxAnchor = "ne"
    chart.categoryAxis.labels.angle = 18
    chart.categoryAxis.labels.fontSize = 7.2
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(values) + 2
    chart.valueAxis.labels.fontSize = 7.2
    chart.bars[0].fillColor = CRIMSON
    chart.bars[0].strokeColor = CHARCOAL
    chart.bars[0].strokeWidth = 0.4
    drawing.add(chart)
    return drawing


def _build_per_minute_chart(kb_rows: list[dict[str, Any]]) -> Drawing:
    """Render a framed per-window keys-per-minute (KPM) bar chart in ReportLab."""
    drawing = Drawing(493, 170)
    drawing.add(Rect(0, 0, 493, 170, fillColor=LIGHT_BG, strokeColor=BORDER_GRAY, strokeWidth=0.6, rx=4, ry=4))
    drawing.add(String(14, 152, "Typing Speed Trend (Keys Per Minute by Window)", fontName="Helvetica-Bold", fontSize=9.5, fillColor=CHARCOAL))
    if not kb_rows:
        drawing.add(String(14, 80, "No live keyboard windows recorded (historical keyboard activity: UNKNOWN).", fontSize=9, fillColor=SLATE))
        return drawing

    sample = kb_rows[-10:]
    labels = [str(r.get("window_ist", ""))[11:19] or f"W{i+1}" for i, r in enumerate(sample)]
    values = [float(r.get("keys_per_minute", 0.0)) for r in sample]
    chart = VerticalBarChart()
    chart.x = 46
    chart.y = 32
    chart.height = 104
    chart.width = 428
    chart.data = [values]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontSize = 7.2
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(values + [10.0]) * 1.15
    chart.valueAxis.labels.fontSize = 7.2
    chart.bars[0].fillColor = CRIMSON
    chart.bars[0].strokeColor = CHARCOAL
    chart.bars[0].strokeWidth = 0.4
    drawing.add(chart)
    return drawing


def _build_keyboard_heatmap_drawing(heatmap_totals: dict[str, int]) -> Drawing:
    """Render a complete 104-key full-size Windows keyboard heatmap on a landscape page."""
    layout = build_windows_keyboard_layout(iso_105=False)
    unit = 31.0
    pad_x = 14.0
    pad_y = 28.0
    total_w = 23.0 * unit + pad_x * 2
    total_h = 6.35 * unit + pad_y + 34.0
    drawing = Drawing(total_w, total_h)
    drawing.add(Rect(0, 0, total_w, total_h, fillColor=LIGHT_BG, strokeColor=BORDER_GRAY, strokeWidth=0.7, rx=5, ry=5))
    drawing.add(String(pad_x, total_h - 15.0, "104-Key Physical Keyboard Heatmap (Observed Key Frequency)", fontName="Helvetica-Bold", fontSize=9.5, fillColor=CHARCOAL))
    max_val = max(heatmap_totals.values(), default=0)

    top_y = total_h - 26.0
    for spec in layout:
        kx = pad_x + spec.x * unit
        kw = spec.w * unit - 2.2
        kh = spec.h * unit - 2.2
        ky = top_y - (spec.y * unit) - kh
        cnt = int(heatmap_totals.get(spec.key_id, 0))
        ratio = (cnt / max_val) if max_val > 0 else 0.0
        if cnt <= 0:
            fill = colors.HexColor("#E2E8F0")
            txt_col = CHARCOAL
        elif ratio < 0.25:
            fill = colors.HexColor("#FECACA")
            txt_col = CHARCOAL
        elif ratio < 0.55:
            fill = colors.HexColor("#F87171")
            txt_col = CHARCOAL
        elif ratio < 0.85:
            fill = colors.HexColor("#DC2626")
            txt_col = colors.white
        else:
            fill = CRIMSON
            txt_col = colors.white

        drawing.add(Rect(kx, ky, kw, kh, fillColor=fill, strokeColor=SLATE, strokeWidth=0.5, rx=2.2, ry=2.2))
        drawing.add(String(kx + 2.5, ky + kh - 9.0, spec.label[:6], fontSize=5.8, fillColor=txt_col))
        if cnt > 0:
            drawing.add(String(kx + 2.5, ky + 3.0, str(cnt), fontSize=5.8, fillColor=txt_col))

    # Legend at bottom of drawing
    leg_items = [
        ("Zero (0)", colors.HexColor("#E2E8F0"), CHARCOAL),
        ("Low", colors.HexColor("#FECACA"), CHARCOAL),
        ("Medium", colors.HexColor("#F87171"), CHARCOAL),
        ("High", colors.HexColor("#DC2626"), colors.white),
        ("Highest", CRIMSON, colors.white),
    ]
    lx = pad_x
    for lbl, col, tc in leg_items:
        drawing.add(Rect(lx, 6.0, 58.0, 14.0, fillColor=col, strokeColor=SLATE, strokeWidth=0.4, rx=2, ry=2))
        drawing.add(String(lx + 5.0, 10.0, lbl, fontSize=6.5, fillColor=tc))
        lx += 64.0
    return drawing


def _chunk_text_for_pdf(text: str, max_chars: int = 800) -> list[str]:
    """Split long text into ~max_chars chunks at newline or space boundaries for PDF pagination."""
    if not text:
        return []
    chunks: list[str] = []
    remaining = text
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        split_at = window.rfind("\n")
        if split_at <= 0:
            split_at = window.rfind(" ")
        if split_at <= 0:
            chunks.append(remaining[:max_chars])
            remaining = remaining[max_chars:]
        else:
            chunks.append(remaining[:split_at])
            remaining = remaining[split_at + 1 :]
    if remaining:
        chunks.append(remaining)
    return chunks


class ConsolidatedPDFGenerator:
    """Generates ONE complete consolidated 14-section PDF, Markdown, and TXT forensic report."""

    def __init__(self, db: ForensicsDatabase) -> None:
        self.db = db
        self.timeline_engine = TimelineReconstructionEngine(db)
        self.evidence_manager = EvidenceConfidenceManager(db)

    def generate_report(
        self,
        output_dir: Path | str | None = None,
        scope_name: str = "Global System Observation",
        include_markdown: bool = True,
        include_json: bool = True,
        report_version: int | None = None,
        watched_roots: list[str] | None = None,
        excluded_apps: list[str] | None = None,
        fn_detectable: bool | None = None,
        fn_supported: bool = True,
        external_log_path: Path | str | None = None,
        idle_threshold_seconds: int = 300,
    ) -> GeneratedReportResult:
        """Build the consolidated 14-section PDF/Markdown/TXT/JSON report atomically."""
        ts = now_bundle(include_monotonic=False)
        base_report_dir = Path(output_dir or "data/reports").resolve()
        base_report_dir.mkdir(parents=True, exist_ok=True)
        generated_at = datetime.now()
        run_timestamp = generated_at.strftime("%Y-%m-%d_%H-%M-%S")
        run_suffix = 0
        while True:
            run_name = run_timestamp if run_suffix == 0 else f"{run_timestamp}_{run_suffix}"
            report_dir = base_report_dir / run_name
            try:
                report_dir.mkdir()
                break
            except FileExistsError:
                run_suffix += 1

        history_dir = report_dir / "history"
        history_dir.mkdir(parents=True, exist_ok=True)

        scope_id = "GLOBAL"
        watermark = compute_evidence_watermark(self.db)
        prev_cnt_row = self.db.fetch_one("SELECT COUNT(*) AS cnt FROM reports")
        effective_version = report_version or ((int(prev_cnt_row["cnt"]) if prev_cnt_row else 0) + 1)

        file_tag = f"v{effective_version}_{generated_at.strftime('%Y%m%d_%H%M%S')}"
        if (report_dir / f"Forensic_Report_{file_tag}.pdf").exists():
            file_tag = f"{file_tag}_{uuid.uuid4().hex[:6]}"

        pdf_path = report_dir / f"Forensic_Report_{file_tag}.pdf"
        md_path = (report_dir / f"Forensic_Report_{file_tag}.md") if include_markdown else None
        txt_path = report_dir / f"Forensic_Report_{file_tag}.txt"
        json_path = (report_dir / f"Evidence_Summary_{file_tag}.json") if include_json else None
        last_updated_path = report_dir / "Last_Updated.txt"

        sessions = self.db.fetch_all("SELECT * FROM sessions ORDER BY start_utc ASC")
        timeline = self.timeline_engine.build_timeline(limit=500)
        kb_rows = self.db.fetch_all("SELECT * FROM keyboard_stats ORDER BY window_start_utc ASC")
        kb_events_rows = self.db.fetch_all(
            "SELECT * FROM keyboard_events WHERE event_type = 'KEY_DOWN' AND is_repeat = 0"
        )
        app_rows = self.db.fetch_all("SELECT * FROM application_usage ORDER BY start_utc ASC")
        file_rows = self.db.fetch_all("SELECT * FROM file_changes ORDER BY utc_timestamp ASC")
        doc_snapshots = self.db.fetch_all("SELECT * FROM document_snapshots ORDER BY last_modified_utc ASC")
        doc_text_events = self.db.fetch_all("SELECT * FROM document_text_events ORDER BY sequence_no ASC, utc_timestamp ASC")
        evidence_rows = self.db.fetch_all("SELECT * FROM evidence_sources ORDER BY collected_at_utc ASC")
        conf_summary = self.evidence_manager.get_confidence_summary()
        ext_log = load_external_keylogger_log(external_log_path)

        has_interrupted = any(s["state"] == "INTERRUPTED" for s in sessions)
        effective_sessions: list[dict[str, Any]] = []
        for s in sessions:
            dur_s, dur_lbl = compute_effective_session_duration(s, ts.utc_timestamp)
            s_copy = dict(s)
            s_copy["effective_active_seconds"] = dur_s
            s_copy["duration_label"] = dur_lbl
            effective_sessions.append(s_copy)

        fa_kb = query_filtered_keyboard_analytics(self.db)
        total_keys = fa_kb.total_keys
        total_repeats = fa_kb.repeat_events
        total_dropped = max((int(k.get("dropped_events_estimate") or 0) for k in kb_rows), default=0)
        distinct_vk_count = fa_kb.distinct_keys
        avg_kpm = fa_kb.avg_kpm
        total_active_typing_sec = fa_kb.active_typing_seconds
        total_session_active_sec = round(sum(float(s["effective_active_seconds"]) for s in effective_sessions), 1)
        total_session_idle_sec = round(sum(float(s.get("idle_duration_seconds") or 0.0) for s in sessions), 1)
        active_typing_kpm = (
            total_keys / (total_active_typing_sec / 60.0) if total_active_typing_sec > 0 else 0.0
        )
        session_avg_kpm = (
            total_keys / (total_session_active_sec / 60.0) if total_session_active_sec > 0 else 0.0
        )

        agg_cats: dict[str, int] = {}
        agg_shortcuts: dict[str, int] = dict(fa_kb.shortcut_counts)
        agg_heatmap: dict[str, int] = dict(fa_kb.per_key_counts)
        app_kb_totals: dict[str, int] = dict(fa_kb.app_counts)
        group_totals: dict[str, int] = dict(fa_kb.group_counts)
        for k in kb_rows:
            for ck, cv in json.loads(k["category_counts_json"] or "{}").items():
                agg_cats[ck] = agg_cats.get(ck, 0) + int(cv)

        seen_apps: dict[str, dict[str, Any]] = {}
        for a in app_rows:
            an = str(a["app_name"])
            if an not in seen_apps:
                seen_apps[an] = {"intervals": 0, "duration": 0.0, "start_utc": a["start_utc"], "conf": a["confidence_status"]}
            seen_apps[an]["intervals"] += 1
            seen_apps[an]["duration"] += float(a["duration_seconds"] or 0.0)
        for an, k_cnt in app_kb_totals.items():
            if an not in seen_apps:
                seen_apps[an] = {"intervals": 0, "duration": None, "start_utc": "DATA NOT AVAILABLE", "conf": "CORROBORATED"}

        counts_by_source: dict[str, int] = {}
        for e in timeline:
            counts_by_source[e.event_source] = counts_by_source.get(e.event_source, 0) + 1

        availability = {
            "sessions": classify_section_status(len(sessions), has_interrupted).value,
            "keyboard": classify_section_status(total_keys, has_interrupted).value,
            "applications": classify_section_status(len(app_rows), has_interrupted).value,
            "files": classify_section_status(len(file_rows), has_interrupted).value,
            "document_text": classify_section_status(len(doc_text_events), has_interrupted).value,
            "document_snapshots": classify_section_status(len(doc_snapshots), has_interrupted).value,
        }

        styles = getSampleStyleSheet()
        h1_style = ParagraphStyle("ForensicH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=12.5, textColor=CHARCOAL, spaceBefore=0, spaceAfter=0)
        toc_title_style = ParagraphStyle("TOCTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=15, textColor=CHARCOAL, spaceBefore=4, spaceAfter=8)
        body_style = ParagraphStyle("ForensicBody", parent=styles["Normal"], fontName="Helvetica", fontSize=9, leading=13, textColor=CHARCOAL, spaceAfter=4)
        cell_style = ParagraphStyle("ForensicCell", parent=styles["Normal"], fontName="Helvetica", fontSize=7.2, leading=9.5, textColor=CHARCOAL)
        cell_hdr_style = ParagraphStyle("ForensicCellHdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.4, leading=9.8, textColor=colors.white)
        cover_title = ParagraphStyle("CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=24, leading=29, textColor=colors.white)
        cover_sub = ParagraphStyle("CoverSub", parent=styles["Normal"], fontName="Helvetica", fontSize=10.5, leading=15, textColor=colors.HexColor("#CBD5E1"))
        cover_kv_key = ParagraphStyle("CoverKVKey", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.HexColor("#FCA5A5"))
        cover_kv_val = ParagraphStyle("CoverKVVal", parent=styles["Normal"], fontName="Helvetica", fontSize=9, leading=12, textColor=colors.white)
        kpi_lbl_style = ParagraphStyle("KPILbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=9.5, textColor=colors.HexColor("#CBD5E1"), alignment=1)
        kpi_val_style = ParagraphStyle("KPIVal", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, leading=17, textColor=CHARCOAL, alignment=1)

        story: list[Any] = []
        recorded_sections: list[int] = []

        def _esc(val: Any) -> str:
            return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

        def _sanitize_pdf_text(val: Any) -> str:
            text = str(val).replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
            return re.sub(
                r"[\x00-\x08\x0b\x0c\x0e-\x1f]",
                lambda m: f"[CTRL_0x{ord(m.group(0)):02X}]",
                text,
            )

        def _styled_table(rows: list[list[Any]], col_widths: list[float] | None = None) -> Table:
            wrapped_rows: list[list[Any]] = []
            for r_idx, row in enumerate(rows):
                st = cell_hdr_style if r_idx == 0 else cell_style
                wrapped_rows.append(
                    [c if isinstance(c, Paragraph) else Paragraph(_esc(c), st) for c in row]
                )
            tbl = Table(wrapped_rows, colWidths=col_widths, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), CHARCOAL),
                        ("LINEBELOW", (0, 0), (-1, 0), 1.8, CRIMSON),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                        ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            return tbl

        def _section_banner(num: int | None, title: str, width: float = 493.0) -> Table:
            prefix = f"{num}. " if num is not None else ""
            hdr_tbl = Table([[Paragraph(f"{prefix}{_esc(title)}", h1_style)]], colWidths=[width])
            hdr_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                        ("LINEBEFORE", (0, 0), (0, -1), 3.5, CRIMSON),
                        ("LINEBELOW", (0, 0), (-1, -1), 0.6, BORDER_GRAY),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            return hdr_tbl

        def add_section(num: int, title: str, paragraphs: list[str], table_data: list[list[str]] | None = None, col_widths: list[float] | None = None, banner_width: float = 493.0) -> None:
            recorded_sections.append(num)
            head_block: list[Any] = [_section_banner(num, title, width=banner_width), Spacer(1, 5)]
            for p in paragraphs:
                head_block.append(Paragraph(_esc(p), body_style))
            story.append(KeepTogether(head_block))
            if table_data:
                story.append(_styled_table(table_data, col_widths=col_widths))
                story.append(Spacer(1, 8))

        # 1. Cover Page
        story.append(Spacer(1, 18 * mm))
        story.append(Paragraph("GLOBAL DIGITAL FORENSICS &amp; OBSERVATION", ParagraphStyle("CoverTag", parent=cover_sub, textColor=colors.HexColor("#FCA5A5"), fontName="Helvetica-Bold", fontSize=10)))
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("CONSOLIDATED FORENSIC<br/>ACTIVITY REPORT", cover_title))
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("Evidence-bound system-wide keyboard, application focus, session lifecycle, and integrity audit dossier.", cover_sub))
        story.append(Spacer(1, 10 * mm))

        cover_card_rows = [
            [Paragraph("OBSERVATION SCOPE", cover_kv_key), Paragraph(_esc(f"{scope_name} ({scope_id})"), cover_kv_val)],
            [Paragraph("OPERATING SYSTEM", cover_kv_key), Paragraph(_esc(f"{platform.system()} {platform.release()} ({platform.machine()})"), cover_kv_val)],
            [Paragraph("REPORT VERSION", cover_kv_key), Paragraph(_esc(f"v{effective_version}"), cover_kv_val)],
            [Paragraph("EVIDENCE WATERMARK", cover_kv_key), Paragraph(_esc(watermark), cover_kv_val)],
            [Paragraph("GENERATED (IST)", cover_kv_key), Paragraph(_esc(ts.ist_timestamp), cover_kv_val)],
            [Paragraph("GENERATED (UTC)", cover_kv_key), Paragraph(_esc(ts.utc_timestamp), cover_kv_val)],
            [Paragraph("SESSION / KEY / APP SNAPSHOT", cover_kv_key), Paragraph(_esc(f"{len(sessions)} Sessions  |  {total_keys} Key Presses  |  {distinct_vk_count} Distinct Keys  |  {len(app_rows)} App Intervals"), cover_kv_val)],
        ]
        cover_card = Table(cover_card_rows, colWidths=[150, 325])
        cover_card.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1B1F27")),
                    ("LINEBEFORE", (0, 0), (0, -1), 3.0, CRIMSON),
                    ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#334155")),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#262C38")),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        story.append(cover_card)
        story.append(NextPageTemplate("Body"))
        story.append(PageBreak())

        # Table of Contents (uses TOCTitle so it does not list itself)
        story.append(Paragraph("Table of Contents", toc_title_style))
        toc_header = Table([["SECTION", "PAGE"]], colWidths=[420, 73])
        toc_header.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), CHARCOAL),
                    ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
                    ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                    ("LINEBELOW", (0, 0), (-1, -1), 1.8, CRIMSON),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 7),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story.append(toc_header)
        toc = TableOfContents()
        toc.levelStyles = [ParagraphStyle(fontName="Helvetica", fontSize=9.5, name="TOCHeading0", leftIndent=6, leading=16, spaceAfter=2)]
        story.append(toc)
        story.append(PageBreak())

        # 2. Executive Summary (with 4-card KPI strip)
        kpi_tbl = Table(
            [
                [Paragraph("SESSIONS", kpi_lbl_style), Paragraph("KEY PRESSES", kpi_lbl_style), Paragraph("DISTINCT KEYS", kpi_lbl_style), Paragraph("APP INTERVALS", kpi_lbl_style)],
                [Paragraph(str(len(sessions)), kpi_val_style), Paragraph(str(total_keys), kpi_val_style), Paragraph(str(distinct_vk_count), kpi_val_style), Paragraph(str(len(app_rows)), kpi_val_style)],
            ],
            colWidths=[123.25, 123.25, 123.25, 123.25],
        )
        kpi_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), CHARCOAL),
                    ("LINEBELOW", (0, 0), (-1, 0), 1.8, CRIMSON),
                    ("BACKGROUND", (0, 1), (-1, 1), LIGHT_BG),
                    ("BOX", (0, 0), (-1, -1), 0.6, BORDER_GRAY),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_GRAY),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        add_section(
            2,
            "Executive Summary",
            [
                f"Consolidated forensic observation report generated at {ts.ist_timestamp} ({_fmt_ts_compact(ts.utc_timestamp)}).",
            ],
        )
        story.append(kpi_tbl)
        story.append(Spacer(1, 8))
        story.append(
            _styled_table(
                [
                    ["Category", "Count", "Availability Status"],
                    ["Monitoring Sessions", str(len(sessions)), availability["sessions"]],
                    ["System-Wide Key Presses", str(total_keys), availability["keyboard"]],
                    ["Foreground App Intervals", str(len(app_rows)), availability["applications"]],
                ],
                col_widths=[190, 93, 210],
            )
        )
        story.append(Spacer(1, 8))

        # 3. Monitoring Scope & System Environment (+ Application Discovery & Authorization Summary)
        roots_disp = ", ".join(watched_roots or []) or "None configured"
        try:
            raw_reg_apps = self.db.fetch_all("SELECT * FROM application_registry ORDER BY LOWER(application_name) ASC")
            reg_apps = [
                ra
                for ra in raw_reg_apps
                if not _is_temp_or_uninstaller(
                    str(ra.get("executable_name") or ""),
                    str(ra.get("executable_path") or ""),
                )
            ]
            auth_hist = self.db.fetch_all(
                """
                SELECT e.*, r.executable_name FROM application_monitoring_events e
                JOIN application_registry r ON r.application_id = e.application_id
                ORDER BY e.timestamp DESC LIMIT 30
                """
            )
        except Exception:
            reg_apps = []
            auth_hist = []

        app_reg_tbl = [["Application", "Executable", "Status", "Publisher", "Running"]]
        for ra in reg_apps[:40]:
            app_reg_tbl.append([
                str(ra.get("application_name") or "-"),
                str(ra.get("executable_name") or "-"),
                str(ra.get("status") or "DISCOVERED"),
                str(ra.get("publisher") or "UNKNOWN"),
                "Yes" if ra.get("is_running") else "No",
            ])
        if len(app_reg_tbl) == 1:
            app_reg_tbl.append(["-", "-", "NO APPLICATIONS REGISTERED", "-", "-"])

        add_section(
            3,
            "Monitoring Scope, Application Discovery & Authorization",
            [
                f"Operating System: {platform.system()} {platform.release()} ({platform.machine()})",
                f"Scope Identity: {scope_name} ({scope_id}) | Output Directory: {report_dir}",
                f"Watched Folders: {roots_disp}",
                f"Registered Applications: {len(reg_apps)} | Authorization Audit Events: {len(auth_hist)}",
            ],
            app_reg_tbl,
            [115, 130, 75, 128, 45],
        )

        # 4. Session Start/Stop History (deterministic system-clock-synced IST start/stop)
        sess_rows = [["Session ID", "State", "Start IST", "Stop IST", "Active", "Idle"]]
        for s in effective_sessions[:50]:
            s_start_ist = format_utc_to_bundle(parse_iso_utc(s["start_utc"])).ist_timestamp if s.get("start_utc") else str(s.get("start_ist") or "-")
            if s.get("stop_utc"):
                s_stop_ist = format_utc_to_bundle(parse_iso_utc(s["stop_utc"])).ist_timestamp
            elif s.get("state") == "ACTIVE":
                s_stop_ist = "ACTIVE (ongoing)"
            else:
                s_stop_ist = "UNKNOWN (interrupted)"
            s["synced_start_ist"] = s_start_ist
            s["synced_stop_ist"] = s_stop_ist
            sess_rows.append([
                s["session_id"],
                f"{s['state']} ({s['duration_label']})",
                s_start_ist,
                s_stop_ist,
                f"{s['effective_active_seconds']:.1f}s",
                f"{float(s.get('idle_duration_seconds') or 0.0):.1f}s",
            ])
        if len(sess_rows) == 1:
            sess_rows.append(["NONE", "-", "-", "-", "0.0s", "0.0s"])
        add_section(
            4,
            "Session Start/Stop History",
            [
                f"Availability: {availability['sessions']}",
                f"Idle counts only input gaps longer than the configured idle threshold ({idle_threshold_seconds} seconds). Shorter pauses are not counted as idle.",
            ],
            sess_rows,
            [80, 105, 104, 104, 50, 50],
        )

        # 5. Complete Timestamped Forensic Timeline
        tl_rows = [["UTC", "IST", "Source", "Type", "Confidence", "Summary"]]
        for e in timeline[:80]:
            tl_rows.append([_fmt_ts_compact(e.utc_timestamp), e.ist_timestamp, e.event_source, e.event_type, e.confidence_status, e.summary])
        if len(tl_rows) == 1:
            tl_rows.append(["-", "-", "-", "NO EVENTS DETECTED", "UNKNOWN", "No timeline events recorded."])
        add_section(5, "Complete Timestamped Forensic Timeline", [f"Total Timeline Events: {len(timeline)}"], tl_rows, [82, 82, 74, 88, 52, 115])
        story.append(_build_activity_chart(counts_by_source))
        story.append(Spacer(1, 8))

        # 6. System-Wide Keyboard Analytics
        cat_rows = [["Category", "Count"]] + [[k, str(v)] for k, v in sorted(agg_cats.items(), key=lambda x: x[1], reverse=True)]
        if len(cat_rows) == 1:
            cat_rows.append(["NONE", "0"])
        sc_rows = [["Shortcut", "Count"]] + [[k, str(v)] for k, v in sorted(agg_shortcuts.items(), key=lambda x: x[1], reverse=True)]
        if len(sc_rows) == 1:
            sc_rows.append(["NONE", "0"])
        add_section(
            6,
            "System-Wide Keyboard Analytics",
            [
                f"Availability: {availability['keyboard']} | Total Key Presses: {total_keys} | Distinct Physical Keys: {distinct_vk_count} | Auto-Repeat Ignored: {total_repeats} | Dropped Estimate: {total_dropped}",
                f"Avg Window Speed: {avg_kpm:.2f} keys/min | Active Typing Speed (Weighted): {active_typing_kpm:.2f} keys/min | Session Average Speed: {session_avg_kpm:.2f} keys/min",
                f"Active Typing: {total_active_typing_sec:.1f}s | Session Active: {total_session_active_sec:.1f}s | Idle: {total_session_idle_sec:.1f}s",
            ],
            cat_rows,
            [293, 200],
        )
        story.append(_styled_table(sc_rows, col_widths=[293, 200]))
        story.append(Spacer(1, 8))
        story.append(_build_per_minute_chart(kb_rows))
        story.append(Spacer(1, 8))

        # 7. Full 104-Key Keyboard Heatmap & Section Breakdown (Dedicated Landscape Page)
        story.append(NextPageTemplate("LandscapeBody"))
        story.append(PageBreak())
        grp_rows = [["Keyboard Section", "Total Presses", "% of Total"]]
        for g_name in ("FUNCTION", "MAIN_TYPING", "NAVIGATION", "ARROWS", "NUMPAD", "MODIFIER", "UNKNOWN"):
            g_cnt = group_totals.get(g_name, 0)
            g_pct = f"{(g_cnt / total_keys * 100.0):.1f}%" if total_keys > 0 else "0.0%"
            grp_rows.append([g_name, str(g_cnt), g_pct])
        add_section(
            7,
            "Full 104-Key Keyboard Heatmap & Section Breakdown",
            ["Complete 104-key Windows physical keyboard heatmap (Function row, Main typing, Navigation, Arrows, and Numeric Keypad):"],
            grp_rows,
            [320, 210, 210],
            banner_width=740.0,
        )
        story.append(_build_keyboard_heatmap_drawing(agg_heatmap))
        story.append(NextPageTemplate("Body"))
        story.append(PageBreak())
        key_rows = [["Key Identity", "Section", "Total Presses", "% of Total"]] + [
            [k, key_group_for_id(k), str(v), f"{(v / total_keys * 100.0):.1f}%" if total_keys > 0 else "0.0%"]
            for k, v in sorted(agg_heatmap.items(), key=lambda x: x[1], reverse=True)
        ]
        if len(key_rows) == 1:
            key_rows.append(["NONE", "-", "0", "0.0%"])
        story.append(_styled_table(key_rows, col_widths=[133, 140, 110, 110]))
        story.append(Spacer(1, 8))

        # Function Layer Analytics (Conditional Cases A-D, no 39-row clutter)
        fn_cnt = agg_heatmap.get("FN", 0)
        f1_12_cnt = sum(agg_heatmap.get(f"F{i}", 0) for i in range(1, 13))
        base_fn_det = fn_detectable if fn_detectable is not None else detect_fn_hardware_capability()[0]
        fn_status_lines, fn_active_rows = format_function_layer_display(
            fn_count=fn_cnt,
            f1_12_count=f1_12_cnt,
            fn_combos=fa_kb.fn_combos,
            fn_combo_last_ist=fa_kb.fn_combo_last_ist,
            fn_detectable=base_fn_det,
            fn_supported=fn_supported,
        )
        story.append(Paragraph("<b>Function Layer Analytics</b>", body_style))
        for sl in fn_status_lines:
            story.append(Paragraph(_esc(sl), body_style))
        if fn_active_rows:
            fn_tbl = [["Fn Combination", "Events", "Last Used (IST)"]]
            for combo, c_val, last_ist in fn_active_rows:
                fn_tbl.append([combo, f"{c_val} events", last_ist])
            story.append(_styled_table(fn_tbl, col_widths=[180, 113, 200]))
        story.append(Spacer(1, 8))

        # 8. Foreground Application Activity & Usage Intervals
        app_tbl = [["Application", "Intervals", "First Start UTC", "Duration", "Key Presses", "Confidence"]]
        for an, info in sorted(seen_apps.items(), key=lambda x: app_kb_totals.get(x[0], 0), reverse=True)[:40]:
            dur_str = f"{info['duration']:.1f}s" if info["duration"] is not None else "DATA NOT AVAILABLE"
            app_tbl.append([an, str(info["intervals"]), _fmt_ts_compact(str(info["start_utc"])), dur_str, str(app_kb_totals.get(an, 0)), str(info["conf"])])
        if len(app_tbl) == 1:
            app_tbl.append(["NONE", "0", "-", "0.0s", "0", "UNKNOWN"])
        add_section(8, "Foreground Application Activity & Usage Intervals", [f"Availability: {availability['applications']}"], app_tbl, [115, 48, 105, 75, 65, 85])

        # 9. Application-Wise Keyboard Statistics
        reconstructed_docs: list[tuple[str, str, bool, str]] = []
        app_kb_tbl = [["Application", "Total Keys", "% of Total", "Windows", "Confidence"]]
        for an, cnt in sorted(app_kb_totals.items(), key=lambda x: x[1], reverse=True)[:40]:
            pct = (cnt / total_keys * 100.0) if total_keys > 0 else 0.0
            win_cnt = sum(1 for k in kb_rows if k.get("app_name") == an)
            app_kb_tbl.append([an, str(cnt), f"{pct:.1f}%", str(win_cnt), "VERIFIED"])
        if len(app_kb_tbl) == 1:
            app_kb_tbl.append(["NONE", "0", "0.0%", "0", "UNKNOWN"])
        add_section(
            9,
            "Application-Wise Keyboard Statistics",
            [f"Availability: {availability['keyboard']} | Tracked Applications: {len(app_kb_totals)}"],
            app_kb_tbl,
            [153, 80, 80, 80, 100],
        )

        # 10. Application Focus & Typing Speed Windows
        win_tbl = [["Window IST", "Application", "Keys", "KPM", "Avg Hold (ms)"]]
        for k in kb_rows[:40]:
            win_tbl.append([
                str(k.get("window_ist") or "-"),
                str(k.get("app_name") or "UNKNOWN"),
                str(k.get("total_keys") or 0),
                f"{float(k.get('keys_per_minute') or 0.0):.1f}",
                f"{float(k.get('avg_hold_ms') or 0.0):.1f}",
            ])
        if len(win_tbl) == 1:
            win_tbl.append(["-", "NONE", "0", "0.0", "0.0"])
        add_section(10, "Application Focus & Typing Speed Windows", [f"Availability: {availability['keyboard']} | Total Windows: {len(kb_rows)}"], win_tbl, [128, 135, 65, 75, 90])

        # 11. Privacy Exclusions, Integration Availability & Authorization History
        excl_disp = ", ".join(excluded_apps or ["1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe"])
        auth_hist_tbl = [["Timestamp (UTC)", "Executable", "Event Type", "Metadata"]]
        for ah in auth_hist[:25]:
            auth_hist_tbl.append([
                _fmt_ts_compact(str(ah.get("timestamp") or "-")),
                str(ah.get("executable_name") or "-"),
                str(ah.get("event_type") or "-"),
                str(ah.get("metadata_json") or "{}")[:80],
            ])
        if len(auth_hist_tbl) == 1:
            auth_hist_tbl.append(["-", "-", "NO AUTHORIZATION EVENTS RECORDED", "-"])

        add_section(
            11,
            "Privacy Exclusions, Integration Availability & Authorization History",
            [
                "Global keyboard tracking captures aggregate metadata only (key identity, counts, categories, shortcuts, hold duration). Raw typed text, passwords, clipboard contents, and private messages are NEVER captured globally.",
                f"Excluded Sensitive Applications: {excl_disp}",
            ],
            auth_hist_tbl,
            [115, 105, 128, 145],
        )

        if ext_log is not None:
            if ext_log.exists:
                story.append(KeepTogether([_section_banner(12, "Linked External Keylogger Log"), Spacer(1, 5)]))
                ext_log_label = "File:"
            else:
                ext_log_label = "<b>Linked External Keylogger Log:</b>"
            story.append(
                Paragraph(
                    f"{ext_log_label} {_esc(ext_log.file_path)} | Status: {_esc(ext_log.status)} | "
                    f"Size: {ext_log.file_size_bytes} B | Lines: {ext_log.line_count} | Chars: {ext_log.char_count}",
                    body_style,
                )
            )
            if ext_log.sha256:
                story.append(Paragraph(f"SHA-256: {_esc(ext_log.sha256)} | Modified (UTC): {_esc(ext_log.modified_utc)}", body_style))
            if ext_log.special_key_counts:
                top_tokens = ", ".join(f"{k}={v}" for k, v in ext_log.special_key_counts.items())
                story.append(Paragraph(f"Special Key Tokens: {_esc(top_tokens)}", body_style))
            if ext_log.reconstructed_text:
                story.append(Paragraph("<b>Reconstructed Typed Text (Backspaces Applied):</b>", body_style))
                safe_recon = _sanitize_pdf_text(ext_log.reconstructed_text)
                recon_chunks = _chunk_text_for_pdf(safe_recon, max_chars=800)
                recon_rows: list[list[Any]] = []
                for chunk in recon_chunks:
                    recon_html = (
                        _esc(chunk)
                        .replace("\t", "&#160;&#160;&#160;&#160;")
                        .replace("\n", "<br/>")
                        .replace("    ", "&#160;&#160;&#160;&#160;")
                    )
                    recon_rows.append([Paragraph(recon_html, body_style)])
                recon_tbl = Table(recon_rows, colWidths=[493])
                recon_tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                            ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("LEFTPADDING", (0, 0), (-1, -1), 5),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                        ]
                    )
                )
                story.append(recon_tbl)
                story.append(Spacer(1, 8))
            if ext_log.preview_lines:
                ext_tbl_rows: list[list[Any]] = [["Line #", "External Keylogger Log Content"]]
                for idx, ln in enumerate(ext_log.preview_lines, start=1):
                    safe_ln = _sanitize_pdf_text(ln)
                    chunks = _chunk_text_for_pdf(safe_ln, max_chars=800) or [""]
                    for c_idx, chunk in enumerate(chunks):
                        if c_idx == 0:
                            row_lbl = str(idx)
                        elif c_idx == 1:
                            row_lbl = f"{idx} (cont.)"
                        else:
                            row_lbl = f"{idx} (cont. {c_idx})"
                        chunk_html = _esc(chunk).replace("\t", "&#160;&#160;&#160;&#160;")
                        ext_tbl_rows.append([
                            Paragraph(_esc(row_lbl), cell_style),
                            Paragraph(chunk_html, body_style),
                        ])
                story.append(_styled_table(ext_tbl_rows, [58, 435]))
                story.append(Spacer(1, 8))

        recon_res = validate_reconciliation(
            total_key_presses=total_keys,
            per_key_counts=agg_heatmap,
            app_kb_totals=app_kb_totals,
            kb_rows=kb_rows,
            section_numbers=recorded_sections,
            expected_sections=list(range(2, 12)),
        )

        tmp_pdf = report_dir / f".tmp_{uuid.uuid4().hex[:8]}.pdf"
        tmp_md = (report_dir / f".tmp_{uuid.uuid4().hex[:8]}.md") if md_path else None
        tmp_txt = report_dir / f".tmp_{uuid.uuid4().hex[:8]}.txt"
        tmp_json = (report_dir / f".tmp_{uuid.uuid4().hex[:8]}.json") if json_path else None
        tmp_lu = report_dir / f".tmp_{uuid.uuid4().hex[:8]}.txt"

        try:
            doc = _ForensicDocTemplate(str(tmp_pdf), scope_name=scope_name, scope_id=scope_id)
            doc.multiBuild(story)
            pdf_bytes = tmp_pdf.read_bytes()
            pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

            if tmp_md is not None:
                md_content = self._render_markdown(
                    scope_name=scope_name,
                    scope_id=scope_id,
                    ts=ts,
                    effective_version=effective_version,
                    watermark=watermark,
                    availability=availability,
                    effective_sessions=effective_sessions,
                    total_keys=total_keys,
                    distinct_vk_count=distinct_vk_count,
                    total_repeats=total_repeats,
                    avg_kpm=avg_kpm,
                    active_typing_kpm=active_typing_kpm,
                    session_avg_kpm=session_avg_kpm,
                    agg_heatmap=agg_heatmap,
                    agg_shortcuts=agg_shortcuts,
                    group_totals=group_totals,
                    fn_combos=fa_kb.fn_combos,
                    fn_combo_last_ist=fa_kb.fn_combo_last_ist,
                    fn_detectable=base_fn_det,
                    fn_supported=fn_supported,
                    seen_apps=seen_apps,
                    app_kb_totals=app_kb_totals,
                    file_rows=file_rows,
                    doc_text_events=doc_text_events,
                    reconstructed_docs=reconstructed_docs,
                    doc_snapshots=doc_snapshots,
                    timeline=timeline,
                    recon_res=recon_res,
                    reg_apps=reg_apps,
                    auth_hist=auth_hist,
                    ext_log=ext_log,
                )
                tmp_md.write_text(md_content, encoding="utf-8")

            txt_content = self._render_txt(
                scope_name=scope_name,
                scope_id=scope_id,
                ts=ts,
                effective_version=effective_version,
                watermark=watermark,
                effective_sessions=effective_sessions,
                total_keys=total_keys,
                group_totals=group_totals,
                agg_heatmap=agg_heatmap,
                fn_combos=fa_kb.fn_combos,
                fn_combo_last_ist=fa_kb.fn_combo_last_ist,
                fn_detectable=base_fn_det,
                fn_supported=fn_supported,
                seen_apps=seen_apps,
                app_kb_totals=app_kb_totals,
                doc_text_events=doc_text_events,
                reconstructed_docs=reconstructed_docs,
                timeline=timeline,
                recon_res=recon_res,
                avg_kpm=avg_kpm,
                active_typing_kpm=active_typing_kpm,
                session_avg_kpm=session_avg_kpm,
                reg_apps=reg_apps,
                auth_hist=auth_hist,
                ext_log=ext_log,
            )
            tmp_txt.write_text(txt_content, encoding="utf-8")

            reconciliation = {
                "total_key_presses": total_keys,
                "distinct_keys": distinct_vk_count,
                "heatmap_sum": sum(agg_heatmap.values()),
                "app_keyboard_sum": sum(app_kb_totals.values()),
                "sessions": len(sessions),
                "app_intervals": len(app_rows),
                "file_events": len(file_rows),
                "document_text_events": len(doc_text_events),
                "timeline_events": len(timeline),
                "reconciliation_passed": recon_res.passed,
                "reconciliation_errors": recon_res.errors,
            }
            if tmp_json is not None:
                tmp_json.write_text(
                    json.dumps(
                        {
                            "scope_id": scope_id,
                            "scope_name": scope_name,
                            "generated_utc": ts.utc_timestamp,
                            "generated_ist": ts.ist_timestamp,
                            "report_version": effective_version,
                            "evidence_watermark": watermark,
                            "availability": availability,
                            "confidence_summary": conf_summary,
                            "reconciliation": reconciliation,
                            "external_keylogger_log": ext_log.to_dict() if ext_log is not None else None,
                        },
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

            md_sha = hashlib.sha256(tmp_md.read_bytes()).hexdigest() if tmp_md and tmp_md.exists() else ""
            txt_sha = hashlib.sha256(tmp_txt.read_bytes()).hexdigest() if tmp_txt.exists() else ""
            validation_checks = {
                "FILE_GENERATION": "PASS" if tmp_pdf.exists() and (tmp_md is None or tmp_md.exists()) and tmp_txt.exists() else "FAIL",
                "PDF_INTEGRITY": "PASS" if pdf_bytes.startswith(b"%PDF-") and len(pdf_bytes) >= 100 else "FAIL",
                "MARKDOWN_INTEGRITY": "PASS" if (tmp_md is None or len(tmp_md.read_text(encoding="utf-8")) > 50) else "FAIL",
                "TXT_INTEGRITY": "PASS" if len(tmp_txt.read_text(encoding="utf-8")) > 50 else "FAIL",
                "DATABASE_RECONCILIATION": "PASS" if recon_res.passed else "FAIL",
                "SECTION_COMPLETENESS": "PASS" if sorted(recorded_sections) == list(range(2, 12)) else "FAIL",
                "EVIDENCE_CONSISTENCY": "PASS" if not has_interrupted else "WARN",
            }
            if any(v == "FAIL" for k, v in validation_checks.items() if k in ("FILE_GENERATION", "PDF_INTEGRITY", "MARKDOWN_INTEGRITY", "TXT_INTEGRITY")):
                overall_health = "FAILED"
            elif any(v in ("FAIL", "WARN") for v in validation_checks.values()):
                overall_health = "DEGRADED"
            else:
                overall_health = "HEALTHY"

            tmp_lu.write_text(
                "\n".join(
                    [
                        f"scope_id={scope_id}",
                        f"scope_name={scope_name}",
                        f"report_version={effective_version}",
                        f"evidence_watermark={watermark}",
                        f"generated_utc={ts.utc_timestamp}",
                        f"generated_ist={ts.ist_timestamp}",
                        f"pdf_sha256={pdf_sha}",
                        f"markdown_sha256={md_sha}",
                        f"txt_sha256={txt_sha}",
                        f"reconciliation_passed={recon_res.passed}",
                        *[f"{k}={v}" for k, v in validation_checks.items()],
                        f"warnings={'; '.join(recon_res.errors) or 'None'}",
                        f"status={overall_health}",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            os.replace(tmp_pdf, pdf_path)
            if tmp_md is not None and md_path is not None:
                os.replace(tmp_md, md_path)
            os.replace(tmp_txt, txt_path)
            if tmp_json is not None and json_path is not None:
                os.replace(tmp_json, json_path)
            os.replace(tmp_lu, last_updated_path)
        finally:
            for t in (tmp_pdf, tmp_md, tmp_txt, tmp_json, tmp_lu):
                if t is not None and t.exists():
                    try:
                        t.unlink()
                    except OSError:
                        pass

        report_id = f"RPT-{uuid.uuid4().hex[:12].upper()}"
        self.db.execute(
            """
            INSERT INTO reports (
                report_id, project_id, generated_at_utc, generated_at_ist,
                pdf_path, markdown_path, json_path, pdf_sha256,
                page_count, section_count, is_demo, report_version, evidence_watermark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                report_id,
                scope_id,
                ts.utc_timestamp,
                ts.ist_timestamp,
                str(pdf_path),
                str(md_path) if md_path else None,
                str(json_path) if json_path else None,
                pdf_sha,
                max(1, doc.page_count),
                14,
                effective_version,
                watermark,
            ),
        )

        return GeneratedReportResult(
            report_id=report_id,
            scope_id=scope_id,
            pdf_path=pdf_path,
            markdown_path=md_path,
            txt_path=txt_path,
            json_path=json_path,
            pdf_sha256=pdf_sha,
            page_count=max(1, doc.page_count),
            section_count=11,
            reconciliation_totals=reconciliation,
            last_updated_path=last_updated_path,
            report_version=effective_version,
            evidence_watermark=watermark,
            overall_health=overall_health,
            validation_checks=validation_checks,
        )

    @staticmethod
    def _render_markdown(
        *,
        scope_name: str,
        scope_id: str,
        ts: Any,
        effective_version: int,
        watermark: str,
        availability: dict[str, str],
        effective_sessions: list[dict[str, Any]],
        total_keys: int,
        distinct_vk_count: int,
        total_repeats: int,
        avg_kpm: float,
        active_typing_kpm: float = 0.0,
        session_avg_kpm: float = 0.0,
        agg_heatmap: dict[str, int],
        agg_shortcuts: dict[str, int],
        group_totals: dict[str, int],
        fn_combos: dict[str, int],
        fn_combo_last_ist: dict[str, str],
        fn_detectable: bool,
        fn_supported: bool,
        seen_apps: dict[str, dict[str, Any]],
        app_kb_totals: dict[str, int],
        file_rows: list[dict[str, Any]],
        doc_text_events: list[dict[str, Any]],
        reconstructed_docs: list[tuple[str, str, bool, str]],
        doc_snapshots: list[dict[str, Any]],
        timeline: list[Any],
        recon_res: Any,
        reg_apps: list[dict[str, Any]] | None = None,
        auth_hist: list[dict[str, Any]] | None = None,
        ext_log: ExternalKeyloggerLogSummary | None = None,
    ) -> str:
        sess_lines = "\n".join(
            f"| {s['session_id']} | {s['state']} ({s['duration_label']}) | {s.get('synced_start_ist') or s['start_ist']} | {s.get('synced_stop_ist') or s.get('stop_ist') or '-'} | {s['effective_active_seconds']:.1f}s |"
            for s in effective_sessions[:50]
        ) or "| (none) | - | - | - | 0.0s |"
        key_lines = "\n".join(f"| {k} | {v} |" for k, v in sorted(agg_heatmap.items(), key=lambda x: x[1], reverse=True)) or "| (none) | 0 |"
        sc_lines = "\n".join(f"| {k} | {v} |" for k, v in sorted(agg_shortcuts.items(), key=lambda x: x[1], reverse=True)) or "| (none) | 0 |"

        def _fmt_app(an: str, info: dict[str, Any]) -> str:
            dur = f"{info['duration']:.1f}s" if info["duration"] is not None else "DATA NOT AVAILABLE"
            return f"| {an} | {info['intervals']} | {info['start_utc']} | {dur} | {app_kb_totals.get(an, 0)} | {info['conf']} |"

        app_lines = "\n".join(_fmt_app(an, info) for an, info in sorted(seen_apps.items(), key=lambda x: app_kb_totals.get(x[0], 0), reverse=True)) or "| (none) | 0 | - | 0.0s | 0 | - |"
        file_lines = "\n".join(f"| {f['ist_timestamp']} | {f['change_type']} | {f['file_category']} | {f['file_path']} |" for f in file_rows[:50]) or "| (none) | - | - | No file changes recorded. |"
        doc_txt_lines = "\n".join(
            f"| {te.get('sequence_no') or 0} | {te['ist_timestamp']} | {Path(te['file_path']).name} | {te['editor_name']} | {te['action']} | {'UNSAVED' if te['is_unsaved'] else 'SAVED'} | {(te['inserted_text'] or te['deleted_text'] or '(saved)').replace(chr(10), ' ')} |"
            for te in doc_text_events
        ) or "| - | (none) | - | - | - | - | No authorized document text events recorded. |"
        reconstructed_md_block = "\n".join(
            f"- **{fp}** ({note}):\n```text\n{r_text}\n```"
            for fp, r_text, _complete, note in reconstructed_docs
        ) or "- No authorized document text events recorded."
        tl_lines = "\n".join(
            f"| {e.utc_timestamp} | {e.ist_timestamp} | {e.event_source} | {e.event_type} | {e.confidence_status} | {e.summary} |"
            for e in timeline[:80]
        ) or "| (none) | - | - | - | - | No timeline events recorded. |"

        fn_cnt = agg_heatmap.get("FN", 0)
        f1_12_cnt = sum(agg_heatmap.get(f"F{i}", 0) for i in range(1, 13))
        fn_status_lines, fn_active_rows = format_function_layer_display(
            fn_count=fn_cnt,
            f1_12_count=f1_12_cnt,
            fn_combos=fn_combos,
            fn_combo_last_ist=fn_combo_last_ist,
            fn_detectable=fn_detectable,
            fn_supported=fn_supported,
        )
        fn_md_block = ["### Function Layer Analytics", *[f"- {sl}" for sl in fn_status_lines]]
        if fn_active_rows:
            fn_md_block.extend([
                "| Fn Combination | Events | Last Used (IST) |",
                "| :--- | :--- | :--- |",
                *[f"| {combo} | {c_val} events | {last_ist} |" for combo, c_val, last_ist in fn_active_rows],
            ])
        return "\n".join(
            [
                f"# GDFO — Global Digital Forensics & Observation ({scope_name})",
                "",
                "## 1. Executive Summary & Metadata",
                f"- **Scope:** {scope_name} (`{scope_id}`)",
                f"- **Report Version:** v{effective_version} | **Evidence Watermark:** `{watermark}`",
                f"- **Generated (UTC):** {ts.utc_timestamp}",
                f"- **Generated (IST):** {ts.ist_timestamp}",
                "",
                "## 2. Monitoring Sessions",
                f"- **Availability:** {availability['sessions']}",
                "| Session ID | State | Start IST | Stop IST | Active Duration |",
                "| :--- | :--- | :--- | :--- | :--- |",
                sess_lines,
                "",
                "## 3. System-Wide Keyboard Analytics",
                f"- **Availability:** {availability['keyboard']} | **Total Key Presses:** {total_keys} | **Distinct Keys:** {distinct_vk_count} | **Auto-Repeat Ignored:** {total_repeats}",
                f"- **Avg Window Speed:** {avg_kpm:.2f} keys/min | **Active Typing Speed (Weighted):** {active_typing_kpm:.2f} keys/min | **Session Average Speed:** {session_avg_kpm:.2f} keys/min",
                "### Keyboard Section Breakdown",
                "| Section | Count |",
                "| :--- | :--- |",
                "\n".join(f"| {g} | {group_totals.get(g, 0)} |" for g in ("FUNCTION", "MAIN_TYPING", "NAVIGATION", "ARROWS", "NUMPAD", "MODIFIER", "UNKNOWN")),
                "",
                "### Individual Key Statistics",
                "| Key | Count |",
                "| :--- | :--- |",
                key_lines,
                "",
                "\n".join(fn_md_block),
                "",
                "## 4. Shortcut Statistics",
                "| Shortcut | Count |",
                "| :--- | :--- |",
                sc_lines,
                "",
                "## 5. Foreground Application Activity",
                f"- **Availability:** {availability['applications']}",
                "| Application | Intervals | First Start UTC | Duration | Key Presses | Confidence |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |",
                app_lines,
                "",
                "## 6. Application-Wise Keyboard Summary",
                f"- **Tracked Applications:** {len(app_kb_totals)}",
                "| Application | Key Presses |",
                "| :--- | :--- |",
                "\n".join(f"| {an} | {cnt} |" for an, cnt in sorted(app_kb_totals.items(), key=lambda x: x[1], reverse=True)) or "| (none) | 0 |",
                "",
                "## 7. Forensic Timeline",
                "| UTC | IST | Source | Type | Confidence | Summary |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |",
                tl_lines,
                "",
                "### Application Discovery & Authorization History",
                f"- **Registered Applications:** {len(reg_apps or [])}",
                f"- **Authorization Audit Events:** {len(auth_hist or [])}",
                "",
                *(
                    [
                        "## 8. External Keylogger Log Source",
                        f"- **Path:** `{ext_log.file_path}`",
                        f"- **Status:** {ext_log.status} | **Size:** {ext_log.file_size_bytes} B | **Lines:** {ext_log.line_count} | **Chars:** {ext_log.char_count}",
                        f"- **SHA-256:** `{ext_log.sha256 or '-'}` | **Modified (UTC):** {ext_log.modified_utc or '-'}",
                        "### Special Key Tokens",
                        "| Token | Count |",
                        "| :--- | :--- |",
                        *(
                            [f"| {k} | {v} |" for k, v in ext_log.special_key_counts.items()]
                            or ["| (none) | 0 |"]
                        ),
                        "",
                        "### Reconstructed Typed Text (Backspaces Applied)",
                        "```text",
                        ext_log.reconstructed_text or "(empty or unavailable)",
                        "```",
                        "",
                        "### Log Preview",
                        "```text",
                        *(ext_log.preview_lines or ["(empty or unavailable)"]),
                        "```",
                        "",
                    ]
                    if ext_log is not None
                    else []
                ),
            ]
        )

    @staticmethod
    def _render_txt(
        *,
        scope_name: str,
        scope_id: str,
        ts: Any,
        effective_version: int,
        watermark: str,
        effective_sessions: list[dict[str, Any]],
        total_keys: int,
        group_totals: dict[str, int],
        agg_heatmap: dict[str, int],
        fn_combos: dict[str, int],
        fn_combo_last_ist: dict[str, str],
        fn_detectable: bool,
        fn_supported: bool,
        seen_apps: dict[str, dict[str, Any]],
        app_kb_totals: dict[str, int],
        doc_text_events: list[dict[str, Any]],
        reconstructed_docs: list[tuple[str, str, bool, str]],
        timeline: list[Any],
        recon_res: Any,
        avg_kpm: float = 0.0,
        active_typing_kpm: float = 0.0,
        session_avg_kpm: float = 0.0,
        reg_apps: list[dict[str, Any]] | None = None,
        auth_hist: list[dict[str, Any]] | None = None,
        ext_log: ExternalKeyloggerLogSummary | None = None,
    ) -> str:
        app_txt_lines = "\n".join(
            f"- {an}: intervals={info['intervals']}, duration="
            + (f"{info['duration']:.1f}s" if info["duration"] is not None else "DATA NOT AVAILABLE")
            + f", keys={app_kb_totals.get(an, 0)}"
            for an, info in sorted(seen_apps.items())
        ) or "- (none)"
        fn_cnt = agg_heatmap.get("FN", 0)
        f1_12_cnt = sum(agg_heatmap.get(f"F{i}", 0) for i in range(1, 13))
        fn_status_lines, fn_active_rows = format_function_layer_display(
            fn_count=fn_cnt,
            f1_12_count=f1_12_cnt,
            fn_combos=fn_combos,
            fn_combo_last_ist=fn_combo_last_ist,
            fn_detectable=fn_detectable,
            fn_supported=fn_supported,
        )
        fn_txt_section = ["FUNCTION LAYER ANALYTICS", *fn_status_lines]
        if fn_active_rows:
            fn_txt_section.extend(
                f"{combo:<14} {c_val} events (Last: {last_ist})"
                for combo, c_val, last_ist in fn_active_rows
            )
        return "\n".join(
            [
                f"GDFO — GLOBAL DIGITAL FORENSICS & OBSERVATION ({scope_name})",
                "=" * 72,
                f"Report Version: v{effective_version} | Watermark: {watermark}",
                f"Generated UTC: {ts.utc_timestamp} | IST: {ts.ist_timestamp}",
                f"Sessions: {len(effective_sessions)} | Keyboard Presses: {total_keys} | Apps: {len(seen_apps)} | Doc Text Events: {len(doc_text_events)}",
                "KEYBOARD SECTION BREAKDOWN: " + ", ".join(f"{g}={group_totals.get(g, 0)}" for g in ("FUNCTION", "MAIN_TYPING", "NAVIGATION", "ARROWS", "NUMPAD", "MODIFIER", "UNKNOWN")),
                f"TYPING SPEEDS: Avg Window Speed={avg_kpm:.2f} keys/min | Active Typing Speed (Weighted)={active_typing_kpm:.2f} keys/min | Session Average Speed={session_avg_kpm:.2f} keys/min",
                "",
                "\n".join(fn_txt_section),
                "",
                "SESSIONS",
                "\n".join(
                    f"- {s['session_id']} | {s['state']} ({s['duration_label']}) | Start: {s.get('synced_start_ist') or s['start_ist']} | Stop: {s.get('synced_stop_ist') or s.get('stop_ist') or '-'} | Active: {s['effective_active_seconds']:.1f}s"
                    for s in effective_sessions[:50]
                ) or "- (none)",
                "",
                "APPLICATION ACTIVITY",
                app_txt_lines,
                "",
                "APPLICATION DISCOVERY & AUTHORIZATION",
                "\n".join(
                    f"- {ra.get('executable_name')} | status={ra.get('status')} | publisher={ra.get('publisher', 'UNKNOWN')}"
                    for ra in (reg_apps or [])[:40]
                ) or "- (none registered)",
                f"Authorization Audit Events: {len(auth_hist or [])}",
                "",
                "APPLICATION-WISE KEYBOARD TOTALS",
                "\n".join(
                    f"- {an}: {cnt} keys"
                    for an, cnt in sorted(app_kb_totals.items(), key=lambda x: x[1], reverse=True)
                ) or "- (none)",
                "",
                "FORENSIC TIMELINE",
                "\n".join(
                    f"- {e.utc_timestamp} | {e.ist_timestamp} | {e.event_source} | {e.event_type} | {e.confidence_status} | {e.summary}"
                    for e in timeline[:80]
                ) or "- (none)",
                "",
                f"RECONCILIATION_PASSED={recon_res.passed}",
                f"ERRORS={'; '.join(recon_res.errors) or 'None'}",
                *(
                    [
                        "",
                        "EXTERNAL KEYLOGGER LOG",
                        f"Path: {ext_log.file_path}",
                        f"Status: {ext_log.status} | Size: {ext_log.file_size_bytes} B | Lines: {ext_log.line_count} | Chars: {ext_log.char_count}",
                        f"SHA-256: {ext_log.sha256 or '-'} | Modified (UTC): {ext_log.modified_utc or '-'}",
                        "Special Key Tokens: "
                        + (", ".join(f"{k}={v}" for k, v in ext_log.special_key_counts.items()) or "(none)"),
                        "Reconstructed Typed Text (Backspaces Applied):",
                        ext_log.reconstructed_text or "(empty or unavailable)",
                        "",
                        *(ext_log.preview_lines or ["(empty or unavailable)"]),
                    ]
                    if ext_log is not None
                    else []
                ),
                "",
            ]
        )

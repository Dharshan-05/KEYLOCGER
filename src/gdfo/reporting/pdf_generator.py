"""Consolidated 14-section ReportLab PDF, Markdown, and TXT report generator for GDFO."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import uuid
from dataclasses import dataclass, field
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
from gdfo.core.time_utils import now_bundle
from gdfo.db.database import ForensicsDatabase
from gdfo.monitoring.keyboard_layout import (
    FN_COMBO_KEYS,
    build_windows_keyboard_layout,
    detect_fn_hardware_capability,
    format_function_layer_display,
    key_group_for_id,
    query_filtered_keyboard_analytics,
)
from gdfo.monitoring.text_recorder import AuthorizedTextRecorder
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
    section_count: int = 14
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
        canvas.setFillColor(CRIMSON)
        canvas.rect(0, A4[1] - 18 * mm, A4[0], 6 * mm, stroke=0, fill=1)
        canvas.rect(20 * mm, 28 * mm, A4[0] - 40 * mm, 1.5, stroke=0, fill=1)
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
        if isinstance(flowable, Paragraph) and flowable.style.name == "ForensicH1":
            self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))


def _build_activity_chart(counts_by_source: dict[str, int]) -> Drawing:
    """Create a ReportLab bar chart summarizing forensic events by source."""
    drawing = Drawing(450, 160)
    if not counts_by_source:
        drawing.add(String(10, 80, "No recorded events to chart.", fontSize=10, fillColor=SLATE))
        return drawing

    labels = list(counts_by_source.keys())[:8]
    values = [counts_by_source[k] for k in labels]
    chart = VerticalBarChart()
    chart.x = 40
    chart.y = 35
    chart.height = 105
    chart.width = 390
    chart.data = [values]
    chart.categoryAxis.categoryNames = [lbl[:16] for lbl in labels]
    chart.categoryAxis.labels.boxAnchor = "ne"
    chart.categoryAxis.labels.angle = 20
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(values) + 2
    chart.bars[0].fillColor = CRIMSON
    drawing.add(chart)
    return drawing


def _build_per_minute_chart(kb_rows: list[dict[str, Any]]) -> Drawing:
    """Render a per-window keys-per-minute (KPM) bar chart in ReportLab."""
    drawing = Drawing(450, 145)
    if not kb_rows:
        drawing.add(String(10, 70, "No live keyboard windows recorded (historical keyboard activity: UNKNOWN).", fontSize=9, fillColor=SLATE))
        return drawing

    sample = kb_rows[-10:]
    labels = [str(r.get("window_ist", ""))[11:19] or f"W{i+1}" for i, r in enumerate(sample)]
    values = [float(r.get("keys_per_minute", 0.0)) for r in sample]
    chart = VerticalBarChart()
    chart.x = 40
    chart.y = 30
    chart.height = 95
    chart.width = 390
    chart.data = [values]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontSize = 7
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(values + [10.0]) * 1.15
    chart.bars[0].fillColor = CRIMSON
    drawing.add(chart)
    return drawing


def _build_keyboard_heatmap_drawing(heatmap_totals: dict[str, int]) -> Drawing:
    """Render a complete 104-key full-size Windows keyboard heatmap on a landscape page."""
    layout = build_windows_keyboard_layout(iso_105=False)
    unit = 31.0
    pad_x = 12.0
    pad_y = 26.0
    total_w = 23.0 * unit + pad_x * 2
    total_h = 6.35 * unit + pad_y + 20.0
    drawing = Drawing(total_w, total_h)
    max_val = max(heatmap_totals.values(), default=0)

    top_y = total_h - 14.0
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

        drawing.add(Rect(kx, ky, kw, kh, fillColor=fill, strokeColor=SLATE, strokeWidth=0.5))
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
        drawing.add(Rect(lx, 4.0, 56.0, 13.0, fillColor=col, strokeColor=SLATE, strokeWidth=0.4))
        drawing.add(String(lx + 4.0, 7.5, lbl, fontSize=6.5, fillColor=tc))
        lx += 62.0
    return drawing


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
    ) -> GeneratedReportResult:
        """Build the consolidated 14-section PDF/Markdown/TXT/JSON report atomically."""
        ts = now_bundle(include_monotonic=False)
        report_dir = Path(output_dir or "data/reports").resolve()
        report_dir.mkdir(parents=True, exist_ok=True)
        history_dir = report_dir / "history"
        history_dir.mkdir(parents=True, exist_ok=True)

        scope_id = "GLOBAL"
        pdf_path = report_dir / "Forensic_Report.pdf"
        md_path = (report_dir / "Forensic_Report.md") if include_markdown else None
        txt_path = report_dir / "Forensic_Report.txt"
        json_path = (report_dir / "Evidence_Summary.json") if include_json else None
        last_updated_path = report_dir / "Last_Updated.txt"

        watermark = compute_evidence_watermark(self.db)
        prev_cnt_row = self.db.fetch_one("SELECT COUNT(*) AS cnt FROM reports")
        effective_version = report_version or ((int(prev_cnt_row["cnt"]) if prev_cnt_row else 0) + 1)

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
        h1_style = ParagraphStyle("ForensicH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, textColor=CHARCOAL, spaceBefore=10, spaceAfter=6)
        body_style = ParagraphStyle("ForensicBody", parent=styles["Normal"], fontName="Helvetica", fontSize=9, leading=12, textColor=CHARCOAL, spaceAfter=5)
        cell_style = ParagraphStyle("ForensicCell", parent=styles["Normal"], fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=CHARCOAL)
        cell_hdr_style = ParagraphStyle("ForensicCellHdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=9.5, textColor=colors.white)
        cover_title = ParagraphStyle("CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=colors.white)
        cover_sub = ParagraphStyle("CoverSub", parent=styles["Normal"], fontName="Helvetica", fontSize=11, leading=16, textColor=colors.HexColor("#CBD5E1"))

        story: list[Any] = []
        recorded_sections: list[int] = []

        def add_section(num: int, title: str, paragraphs: list[str], table_data: list[list[str]] | None = None, col_widths: list[float] | None = None) -> None:
            recorded_sections.append(num)
            story.append(Paragraph(f"{num}. {title}", h1_style))
            for p in paragraphs:
                story.append(Paragraph(p.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), body_style))
            if table_data:
                wrapped_rows: list[list[Any]] = []
                for r_idx, row in enumerate(table_data):
                    st = cell_hdr_style if r_idx == 0 else cell_style
                    wrapped_rows.append([Paragraph(str(c).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), st) for c in row])
                tbl = Table(wrapped_rows, colWidths=col_widths, repeatRows=1)
                tbl.setStyle(
                    TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), CHARCOAL),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                            ("GRID", (0, 0), (-1, -1), 0.4, BORDER_GRAY),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                            ("LEFTPADDING", (0, 0), (-1, -1), 4),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                        ]
                    )
                )
                story.append(tbl)
                story.append(Spacer(1, 6))

        # 1. Cover Page
        story.append(Spacer(1, 30 * mm))
        story.append(Paragraph("GDFO // GLOBAL DIGITAL FORENSICS &amp; OBSERVATION", ParagraphStyle("CoverTag", parent=cover_sub, textColor=CRIMSON, fontName="Helvetica-Bold")))
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("CONSOLIDATED FORENSIC ACTIVITY REPORT", cover_title))
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(f"Scope: {scope_name} ({scope_id})", cover_sub))
        story.append(Paragraph(f"Report Version: v{effective_version} | Evidence Watermark: {watermark}", cover_sub))
        story.append(Paragraph(f"Generated (UTC): {ts.utc_timestamp}", cover_sub))
        story.append(Paragraph(f"Generated (IST): {ts.ist_timestamp}", cover_sub))
        story.append(NextPageTemplate("Body"))
        story.append(PageBreak())

        # Table of Contents
        story.append(Paragraph("Table of Contents", h1_style))
        toc = TableOfContents()
        toc.levelStyles = [ParagraphStyle(fontName="Helvetica", fontSize=9, name="TOCHeading0", leftIndent=6, leading=12)]
        story.append(toc)
        story.append(PageBreak())

        # 2. Executive Summary
        add_section(
            2,
            "Executive Summary",
            [
                f"Consolidated forensic observation report generated at {ts.ist_timestamp} ({ts.utc_timestamp}).",
                f"Sessions: {len(sessions)} | Timeline Events: {len(timeline)} | Keyboard Presses: {total_keys} | Distinct Keys: {distinct_vk_count} | App Intervals: {len(app_rows)} | File Events: {len(file_rows)} | Document Text Events: {len(doc_text_events)}.",
            ],
            table_data=[
                ["Category", "Count", "Availability Status"],
                ["Monitoring Sessions", str(len(sessions)), availability["sessions"]],
                ["System-Wide Key Presses", str(total_keys), availability["keyboard"]],
                ["Foreground App Intervals", str(len(app_rows)), availability["applications"]],
                ["File Activity Events", str(len(file_rows)), availability["files"]],
                ["Authorized Document Text Events", str(len(doc_text_events)), availability["document_text"]],
                ["Document Version Snapshots", str(len(doc_snapshots)), availability["document_snapshots"]],
            ],
            col_widths=[180, 90, 200],
        )

        # 3. Monitoring Scope & System Environment (+ Application Discovery & Authorization Summary)
        roots_disp = ", ".join(watched_roots or []) or "None configured"
        try:
            reg_apps = self.db.fetch_all("SELECT * FROM application_registry ORDER BY LOWER(application_name) ASC")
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
            [110, 100, 80, 120, 60],
        )

        # 4. Session Start/Stop History
        sess_rows = [["Session ID", "State", "Start UTC", "Start IST", "Active Duration", "Idle Duration"]]
        for s in effective_sessions[:50]:
            sess_rows.append([
                s["session_id"],
                f"{s['state']} ({s['duration_label']})",
                s["start_utc"],
                s["start_ist"],
                f"{s['effective_active_seconds']:.1f}s",
                f"{float(s.get('idle_duration_seconds') or 0.0):.1f}s",
            ])
        if len(sess_rows) == 1:
            sess_rows.append(["NONE", "-", "-", "-", "0.0s", "0.0s"])
        add_section(4, "Session Start/Stop History", [f"Availability: {availability['sessions']}"], sess_rows, [80, 95, 95, 90, 55, 55])

        # 5. Complete Timestamped Forensic Timeline
        tl_rows = [["UTC", "IST", "Source", "Type", "Confidence", "Summary"]]
        for e in timeline[:80]:
            tl_rows.append([e.utc_timestamp, e.ist_timestamp, e.event_source, e.event_type, e.confidence_status, e.summary])
        if len(tl_rows) == 1:
            tl_rows.append(["-", "-", "-", "NO EVENTS DETECTED", "UNKNOWN", "No timeline events recorded."])
        add_section(5, "Complete Timestamped Forensic Timeline", [f"Total Timeline Events: {len(timeline)}"], tl_rows, [85, 85, 65, 65, 55, 115])
        story.append(_build_activity_chart(counts_by_source))
        story.append(Spacer(1, 6))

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
                f"Average Speed: {avg_kpm:.2f} keys/min | Active Typing: {total_active_typing_sec:.1f}s | Session Active: {total_session_active_sec:.1f}s | Idle: {total_session_idle_sec:.1f}s",
            ],
            cat_rows,
            [260, 210],
        )
        story.append(Table([[Paragraph(c, cell_hdr_style if r == 0 else cell_style) for c in row] for r, row in enumerate(sc_rows)], colWidths=[260, 210]))
        story.append(Spacer(1, 6))
        story.append(_build_per_minute_chart(kb_rows))
        story.append(Spacer(1, 6))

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
            [240, 140, 140],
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
        story.append(Table([[Paragraph(c, cell_hdr_style if r == 0 else cell_style) for c in row] for r, row in enumerate(key_rows)], colWidths=[130, 130, 105, 105], repeatRows=1))
        story.append(Spacer(1, 6))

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
            story.append(Paragraph(sl, body_style))
        if fn_active_rows:
            fn_tbl = [["Fn Combination", "Events", "Last Used (IST)"]]
            for combo, c_val, last_ist in fn_active_rows:
                fn_tbl.append([combo, f"{c_val} events", last_ist])
            story.append(Table([[Paragraph(c, cell_hdr_style if r == 0 else cell_style) for c in row] for r, row in enumerate(fn_tbl)], colWidths=[170, 110, 190], repeatRows=1))
        story.append(Spacer(1, 6))

        # 8. Foreground Application Activity & Usage Intervals
        app_tbl = [["Application", "Intervals", "First Start UTC", "Duration", "Key Presses", "Confidence"]]
        for an, info in sorted(seen_apps.items(), key=lambda x: app_kb_totals.get(x[0], 0), reverse=True)[:40]:
            dur_str = f"{info['duration']:.1f}s" if info["duration"] is not None else "DATA NOT AVAILABLE"
            app_tbl.append([an, str(info["intervals"]), str(info["start_utc"]), dur_str, str(app_kb_totals.get(an, 0)), str(info["conf"])])
        if len(app_tbl) == 1:
            app_tbl.append(["NONE", "0", "-", "0.0s", "0", "UNKNOWN"])
        add_section(8, "Foreground Application Activity & Usage Intervals", [f"Availability: {availability['applications']}"], app_tbl, [105, 45, 95, 75, 65, 85])

        # 9. File Activity Monitoring History
        file_tbl = [["IST Timestamp", "Change Type", "Category", "File Path", "SHA-256"]]
        for f in file_rows[:50]:
            file_tbl.append([f["ist_timestamp"], f["change_type"], f["file_category"], f["file_path"], (f.get("sha256") or "-")[:16]])
        if len(file_tbl) == 1:
            file_tbl.append(["-", "NONE", "-", "No file changes recorded.", "-"])
        add_section(9, "File Activity Monitoring History", [f"Availability: {availability['files']} | Total File Events: {len(file_rows)}"], file_tbl, [95, 65, 65, 175, 70])

        # 10. Exact Document Text History & Reconstruction
        txt_rec = AuthorizedTextRecorder(self.db)
        reconstructed_docs: list[tuple[str, str, bool, str]] = []
        for fp in txt_rec.list_recorded_documents():
            r_text, r_complete, r_note = txt_rec.reconstruct_document_state(fp)
            reconstructed_docs.append((fp, r_text, r_complete, r_note))

        doc_txt_tbl = [["Seq", "IST Timestamp", "File", "Editor", "Action", "State", "Inserted / Deleted"]]
        for te in doc_text_events:
            content_disp = te["inserted_text"] if te["inserted_text"] else (f"[DEL] {te['deleted_text']}" if te["deleted_text"] else "(saved)")
            doc_txt_tbl.append([str(te.get("sequence_no") or 0), te["ist_timestamp"], Path(te["file_path"]).name, te["editor_name"], te["action"], "UNSAVED" if te["is_unsaved"] else "SAVED", content_disp])
        if len(doc_txt_tbl) == 1:
            doc_txt_tbl.append(["-", "-", "-", "-", "-", "-", "No authorized document text events recorded."])
        sec10_paras = [
            f"Availability: {availability['document_text']} | Total Text Events: {len(doc_text_events)}",
            "No authorized document text events recorded." if not doc_text_events else "Authorized GDFO editor & document text events recorded with secret redaction.",
        ]
        for fp, r_text, r_complete, r_note in reconstructed_docs:
            sec10_paras.append(f"Document: {fp} | {r_note}")
            if not r_complete:
                sec10_paras.append("Limitation: Incomplete edit history; partial reconstruction shown.")
            sec10_paras.append(f"Reconstructed Text: {r_text}")
        add_section(
            10,
            "Exact Document Text History",
            sec10_paras,
            doc_txt_tbl,
            [28, 82, 65, 60, 65, 45, 125],
        )

        # 11. Document Version Snapshots & Activity Notes
        snap_tbl = [["IST Timestamp", "File Path", "Type", "Version", "SHA-256"]]
        for ds in doc_snapshots[:40]:
            snap_tbl.append([ds["ist_timestamp"], ds["file_path"], ds["change_type"], f"v{ds['version']}", ds["sha256"][:16]])
        if len(snap_tbl) == 1:
            snap_tbl.append(["-", "No document snapshots recorded.", "-", "-", "-"])
        add_section(11, "Document Version Snapshots & Activity Notes", [f"Availability: {availability['document_snapshots']}"], snap_tbl, [95, 195, 60, 45, 75])

        # 12. Privacy Exclusions, Integration Availability & Security Safeguards
        excl_disp = ", ".join(excluded_apps or ["1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe"])
        auth_hist_tbl = [["Timestamp (UTC)", "Executable", "Event Type", "Metadata"]]
        for ah in auth_hist[:25]:
            auth_hist_tbl.append([
                str(ah.get("timestamp") or "-"),
                str(ah.get("executable_name") or "-"),
                str(ah.get("event_type") or "-"),
                str(ah.get("metadata_json") or "{}")[:80],
            ])
        if len(auth_hist_tbl) == 1:
            auth_hist_tbl.append(["-", "-", "NO AUTHORIZATION EVENTS RECORDED", "-"])

        add_section(
            12,
            "Privacy Exclusions, Integration Availability & Authorization History",
            [
                "Global keyboard tracking captures aggregate metadata only (key identity, counts, categories, shortcuts, hold duration). Raw typed text, passwords, clipboard contents, and private messages are NEVER captured globally.",
                f"Excluded Sensitive Applications: {excl_disp}",
                "Document text recording is strictly limited to explicitly authorized documents/workspaces and supported editor integrations. Unsupported apps display 'Exact Text Recording: Integration unavailable.'",
            ],
            auth_hist_tbl,
            [125, 95, 110, 140],
        )

        # 13. Evidence References & Confidence Assessment
        ev_tbl = [["Evidence ID", "Source Type", "Reference", "Confidence", "Collected UTC"]]
        for ev in evidence_rows[:40]:
            ev_tbl.append([ev["evidence_id"], ev["source_type"], ev["source_path_or_ref"], ev["confidence_status"], ev["collected_at_utc"]])
        if len(ev_tbl) == 1:
            ev_tbl.append(["-", "-", "No external evidence source rows registered.", "-", "-"])
        add_section(
            13,
            "Evidence References & Confidence Assessment",
            [f"Confidence Breakdown: {json.dumps(conf_summary)}"],
            ev_tbl,
            [85, 80, 145, 70, 90],
        )

        # 14. Reconciliation, Limitations & Final Conclusion
        recon_res = validate_reconciliation(
            total_key_presses=total_keys,
            per_key_counts=agg_heatmap,
            app_kb_totals=app_kb_totals,
            kb_rows=kb_rows,
            section_numbers=recorded_sections + [14],
            expected_sections=list(range(2, 15)),
        )
        add_section(
            14,
            "Reconciliation, Limitations & Final Conclusion",
            [
                f"Reconciliation Passed: {recon_res.passed} | Errors: {'; '.join(recon_res.errors) or 'None'}",
                "Historical intervals or global raw text that were never observed under active consent are NOT fabricated and are reported as UNKNOWN or DATA NOT AVAILABLE.",
            ],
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
                reg_apps=reg_apps,
                auth_hist=auth_hist,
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
                "SECTION_COMPLETENESS": "PASS" if sorted(recorded_sections) == list(range(2, 15)) else "FAIL",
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
            section_count=14,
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
    ) -> str:
        sess_lines = "\n".join(
            f"| {s['session_id']} | {s['state']} ({s['duration_label']}) | {s['start_utc']} | {s['start_ist']} | {s['effective_active_seconds']:.1f}s |"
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
                "| Session ID | State | Start UTC | Start IST | Active Duration |",
                "| :--- | :--- | :--- | :--- | :--- |",
                sess_lines,
                "",
                "## 3. System-Wide Keyboard Analytics",
                f"- **Availability:** {availability['keyboard']} | **Total Key Presses:** {total_keys} | **Distinct Keys:** {distinct_vk_count} | **Auto-Repeat Ignored:** {total_repeats} | **Average KPM:** {avg_kpm:.2f}",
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
                "## 6. File Activity Monitoring",
                f"- **Availability:** {availability['files']}",
                "| IST | Type | Category | Path |",
                "| :--- | :--- | :--- | :--- |",
                file_lines,
                "",
                "## 7. Exact Document Text History",
                f"- **Availability:** {availability['document_text']}",
                "### Reconstructed Document Content",
                reconstructed_md_block,
                "",
                "### Recorded Editing Events",
                "| Seq | IST | File | Editor | Action | State | Content / Deleted |",
                "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                doc_txt_lines,
                "",
                "## 8. Forensic Timeline",
                "| UTC | IST | Source | Type | Confidence | Summary |",
                "| :--- | :--- | :--- | :--- | :--- | :--- |",
                tl_lines,
                "",
                "## 9. Reconciliation & Integrity",
                f"- **Reconciliation Passed:** {recon_res.passed}",
                f"- **Errors:** {'; '.join(recon_res.errors) or 'None'}",
                "",
                "### Application Discovery & Authorization History",
                f"- **Registered Applications:** {len(reg_apps or [])}",
                f"- **Authorization Audit Events:** {len(auth_hist or [])}",
                "",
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
        reg_apps: list[dict[str, Any]] | None = None,
        auth_hist: list[dict[str, Any]] | None = None,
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
                "",
                "\n".join(fn_txt_section),
                "",
                "SESSIONS",
                "\n".join(
                    f"- {s['session_id']} | {s['state']} ({s['duration_label']}) | Start: {s['start_ist']} | Active: {s['effective_active_seconds']:.1f}s"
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
                "EXACT DOCUMENT TEXT HISTORY",
                "\n".join(
                    f"- #{te.get('sequence_no') or 0} | {te['ist_timestamp']} | {Path(te['file_path']).name} | {te['action']} | {te['inserted_text'] or te['deleted_text'] or '(saved)'}"
                    for te in doc_text_events
                ) or "No authorized document text events recorded.",
                "",
                "RECONSTRUCTED DOCUMENT CONTENT",
                "\n".join(
                    f"Document: {fp} ({note})\n{r_text}"
                    for fp, r_text, _complete, note in reconstructed_docs
                ) or "No authorized document text events recorded.",
                "",
                "FORENSIC TIMELINE",
                "\n".join(
                    f"- {e.utc_timestamp} | {e.ist_timestamp} | {e.event_source} | {e.event_type} | {e.confidence_status} | {e.summary}"
                    for e in timeline[:80]
                ) or "- (none)",
                "",
                f"RECONCILIATION_PASSED={recon_res.passed}",
                f"ERRORS={'; '.join(recon_res.errors) or 'None'}",
                "",
            ]
        )

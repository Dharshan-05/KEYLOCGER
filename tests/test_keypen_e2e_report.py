"""End-to-end tests for keypen logging, VK/Ctrl handling, reconstruction, and PDF/MD/TXT/JSON reports."""

from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtPdf import QPdfDocument
from pynput.keyboard import Key, KeyCode

import gdfo.keypen as keypen_mod
from gdfo.db.database import ForensicsDatabase
from gdfo.reporting.external_log_reader import (
    _reconstruct_typed_text,
    load_external_keylogger_log,
)
from gdfo.reporting.pdf_generator import ConsolidatedPDFGenerator, _chunk_text_for_pdf


class _FakeListener:
    """In-memory replacement for pynput.keyboard.Listener."""

    def __init__(self, on_press=None, on_release=None):
        self.on_press = on_press
        self.on_release = on_release
        self.running = False
        self.stopped = False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False
        self.stopped = True

    def join(self):
        return None


def _make_fake_listener_factory(created: list[_FakeListener]):
    def _factory(on_press=None, on_release=None):
        inst = _FakeListener(on_press=on_press, on_release=on_release)
        created.append(inst)
        return inst

    return _factory


def _extract_pdf_pages(pdf_path: Path) -> list[str]:
    doc = QPdfDocument()
    status = doc.load(str(pdf_path))
    assert status == QPdfDocument.Error.None_, f"Failed to load PDF {pdf_path}: {status}"
    pages = [doc.getAllText(i).text() for i in range(doc.pageCount())]
    doc.close()
    return pages


def _press_seq(listener: _FakeListener, events: list, clock: list[float], step: float = 0.05) -> None:
    """Replay ('press'|'release', key) tuples advancing a fake monotonic clock."""
    for kind, key in events:
        clock[0] += step
        if kind == "press":
            listener.on_press(key)
        elif kind == "release":
            listener.on_release(key)
        else:
            raise ValueError(f"Unknown event kind: {kind}")


def test_keypen_simulated_session_and_edge_cases(tmp_path, monkeypatch):
    created: list[_FakeListener] = []
    clock = [100.0]
    monkeypatch.setattr(keypen_mod, "Listener", _make_fake_listener_factory(created))
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: (False, False))

    def _run_case(name: str, events: list, step: float = 0.05) -> tuple[str, str]:
        log_path = tmp_path / f"{name}.txt"
        listener = keypen_mod.start_keypen_listener(log_path)
        _press_seq(listener, events, clock, step=step)
        listener.stop()
        raw = log_path.read_text(encoding="utf-8")
        return raw, _reconstruct_typed_text(raw)

    # 1. Typos + Backspace: h i space s a [2x Backspace] d a -> "hi da"
    raw, recon = _run_case(
        "typos",
        [
            ("press", KeyCode.from_char("h")),
            ("press", KeyCode.from_char("i")),
            ("press", Key.space),
            ("press", KeyCode.from_char("s")),
            ("press", KeyCode.from_char("a")),
            ("press", Key.backspace),
            ("press", Key.backspace),
            ("press", KeyCode.from_char("d")),
            ("press", KeyCode.from_char("a")),
        ],
    )
    assert recon == "hi da", f"raw={raw!r}"

    # 2. Backspace after space deletes the space: a b c space [Backspace] d -> "abcd"
    raw, recon = _run_case(
        "bs_after_space",
        [
            ("press", KeyCode.from_char("a")),
            ("press", KeyCode.from_char("b")),
            ("press", KeyCode.from_char("c")),
            ("press", Key.space),
            ("press", Key.backspace),
            ("press", KeyCode.from_char("d")),
        ],
    )
    assert recon == "abcd", f"raw={raw!r}"

    # 3. Backspace does not delete newline
    raw, recon = _run_case(
        "bs_newline",
        [
            *[("press", KeyCode.from_char(ch)) for ch in "line1"],
            ("press", Key.enter),
            ("press", Key.backspace),
            *[("press", KeyCode.from_char(ch)) for ch in "line2"],
        ],
    )
    assert recon == "line1\nline2", f"raw={raw!r}"

    # 4. Tab expands to 4 spaces
    raw, recon = _run_case(
        "tab",
        [
            ("press", KeyCode.from_char("a")),
            ("press", Key.tab),
            ("press", KeyCode.from_char("b")),
        ],
    )
    assert recon == "a    b", f"raw={raw!r}"

    # 5. Numpad digits via KeyCode(vk=96..105, char=None) and operators 106..111
    numpad_digits = [105, 102, 104, 104, 100, 102, 101]
    raw, recon = _run_case(
        "numpad",
        [
            *[("press", KeyCode(vk=vk, char=None)) for vk in numpad_digits],
            ("press", Key.space),
            ("press", KeyCode(vk=105, char=None)),
            ("press", KeyCode(vk=100, char=None)),
            *[("press", KeyCode(vk=vk, char=None)) for vk in range(106, 112)],
            ("press", "<105>"),
        ],
    )
    assert "<105>" not in raw
    assert "<102>" not in raw
    assert raw == "9688465 94*+,-./9"
    assert recon == "9688465 94*+,-./9"

    # 6. Legacy <96>..<111> tokens in raw log reconstruct cleanly while preview stays raw
    legacy_log = tmp_path / "legacy_vk.txt"
    legacy_raw = "".join(f"<{vk}>" for vk in [105, 102, 104, 104, 100, 102, 101]) + " <105><100><106><107><108><109><110><111>"
    legacy_log.write_text(legacy_raw, encoding="utf-8")
    legacy_summary = load_external_keylogger_log(legacy_log)
    assert legacy_summary is not None
    assert legacy_summary.preview_lines[0] == legacy_raw
    assert legacy_summary.reconstructed_text == "9688465 94*+,-./"

    # 7. Function keys F1..F12
    fn_events = [("press", getattr(Key, f"f{i}")) for i in range(1, 13)]
    raw, recon = _run_case("fn_keys", fn_events)
    for i in range(1, 13):
        assert f"[fn+F{i}]" in raw
        assert f"[fn+F{i}]" in recon

    # 8. Windows Ctrl+C/V/X combos (with duplicate ctrl press events)
    raw, recon = _run_case(
        "ctrl_combos",
        [
            ("press", Key.ctrl_l),
            ("press", Key.ctrl_l),
            ("press", KeyCode.from_char("\x03")),
            ("release", Key.ctrl_l),
            ("press", Key.ctrl_r),
            ("press", KeyCode.from_char("\x16")),
            ("release", Key.ctrl_r),
            ("press", Key.ctrl_l),
            ("press", KeyCode.from_char("\x18")),
            ("release", Key.ctrl_l),
        ],
    )
    assert "[cntrl+C]" in raw and "[cntrl+V]" in raw and "[cntrl+X]" in raw
    assert recon == "[cntrl+C][cntrl+V][cntrl+X]"

    # 9. Stale Ctrl recovery: Ctrl_L pressed with NO release, then 'a' and 'b' MUST be logged
    raw, recon = _run_case(
        "stale_ctrl",
        [
            ("press", Key.ctrl_l),
            ("press", Key.ctrl_l),
            ("press", KeyCode.from_char("a")),
            ("press", KeyCode.from_char("b")),
        ],
    )
    assert raw == "ab"
    assert recon == "ab"

    # 10. Single in-process listener guard
    same_path = tmp_path / "singleton.txt"
    l1 = keypen_mod.start_keypen_listener(same_path)
    l2 = keypen_mod.start_keypen_listener(same_path)
    assert l1 is l2
    other_path = tmp_path / "singleton2.txt"
    l3 = keypen_mod.start_keypen_listener(other_path)
    assert l3 is not l1
    assert l1.stopped is True
    assert l3.running is True
    l3.stop()


def test_printable_repeat_guard_only_blocks_rapid_duplicates(tmp_path, monkeypatch):
    created: list[_FakeListener] = []
    clock = [1.0]
    monkeypatch.setattr(keypen_mod, "Listener", _make_fake_listener_factory(created))
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: (False, False))

    log_path = tmp_path / "repeat.txt"
    listener = keypen_mod.start_keypen_listener(log_path)

    # Identical printable char within 25ms is ignored
    clock[0] = 1.000
    listener.on_press(KeyCode.from_char("a"))
    clock[0] = 1.010
    listener.on_press(KeyCode.from_char("a"))
    # After 25ms it is logged
    clock[0] = 1.030
    listener.on_press(KeyCode.from_char("a"))

    # Rapid Backspace repeats (1ms apart) are ALL logged
    for offset in (0.001, 0.002, 0.003):
        clock[0] = 1.030 + offset
        listener.on_press(Key.backspace)

    # Printable after Backspace within 25ms is NOT dropped
    clock[0] = 1.040
    listener.on_press(KeyCode.from_char("z"))
    clock[0] = 1.041
    listener.on_press(Key.backspace)
    clock[0] = 1.042
    listener.on_press(KeyCode.from_char("z"))

    listener.stop()
    raw = log_path.read_text(encoding="utf-8")
    assert raw.count("[BACKSPACE]") == 4
    assert raw.startswith("aa [BACKSPACE] ")
    assert raw.endswith("z [BACKSPACE] z")


def test_e2e_keypen_to_pdf_md_txt_json_and_toc(tmp_path, monkeypatch):
    created: list[_FakeListener] = []
    clock = [500.0]
    monkeypatch.setattr(keypen_mod, "Listener", _make_fake_listener_factory(created))
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: (False, False))

    log_file = tmp_path / "log.txt"
    listener = keypen_mod.start_keypen_listener(log_file)

    events: list = []
    # Header line with typo fix, Tab, numpad, Ctrl+C, Fn+F1
    events += [("press", KeyCode.from_char(ch)) for ch in "START_E2E "]
    events += [("press", KeyCode.from_char("x")), ("press", Key.backspace)]
    events += [("press", KeyCode.from_char(ch)) for ch in "OK"]
    events += [("press", Key.tab)]
    events += [("press", KeyCode(vk=vk, char=None)) for vk in [105, 102, 104, 104, 100, 102, 101]]
    events += [("press", Key.space), ("press", KeyCode(vk=105, char=None)), ("press", KeyCode(vk=100, char=None))]
    events += [("press", Key.ctrl_l), ("press", KeyCode.from_char("\x03")), ("release", Key.ctrl_l)]
    events += [("press", Key.f1), ("press", Key.enter)]

    # 20 distinct lines (exceeds old 15-line cap) and a long line > 1000 chars (exceeds old 160-char cap)
    long_body = ("segment_" + "abcdefghij" * 2) * 40  # 1120 chars
    for ch in long_body:
        events.append(("press", KeyCode.from_char(ch)))
    events.append(("press", Key.enter))
    for i in range(1, 20):
        for ch in f"LineItem_{i:02d}_Value":
            events.append(("press", KeyCode.from_char(ch)))
        events.append(("press", Key.enter))

    # Stale Ctrl + final tail marker
    events += [("press", Key.ctrl_l)]
    for ch in "FINAL_TAIL_TOKEN_42":
        events.append(("press", KeyCode.from_char(ch)))

    _press_seq(listener, events, clock, step=0.05)
    listener.stop()

    db = ForensicsDatabase(tmp_path / "e2e.db")
    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=log_file,
    )
    db.close()

    assert result.overall_health == "HEALTHY"
    assert result.pdf_path.exists()

    pages = _extract_pdf_pages(result.pdf_path)
    assert len(pages) >= 4
    # Page 2 TOC must list Section 12
    assert "12. Linked External Keylogger Log" in pages[1]

    full_pdf_text = "\n".join(pages)
    compact_pdf = re.sub(r"\s+", "", full_pdf_text)

    assert "Reconstructed Typed Text (Backspaces Applied):" in full_pdf_text
    assert "START_E2E" in full_pdf_text
    assert "9688465 94" in full_pdf_text
    assert "[cntrl+C]" in full_pdf_text
    assert "[fn+F1]" in full_pdf_text
    assert "LineItem_19_Value" in full_pdf_text
    assert "FINAL_TAIL_TOKEN_42" in compact_pdf
    assert "(cont.)" in full_pdf_text

    # Markdown, TXT, and JSON contain full reconstructed text and all preview lines
    md_text = result.markdown_path.read_text(encoding="utf-8")
    txt_text = result.txt_path.read_text(encoding="utf-8")
    json_data = json.loads(result.json_path.read_text(encoding="utf-8"))
    ext_json = json_data["external_keylogger_log"]

    assert ext_json["status"] == "AVAILABLE"
    assert len(ext_json["preview_lines"]) >= 21
    assert long_body in ext_json["reconstructed_text"]
    assert "LineItem_19_Value" in ext_json["reconstructed_text"]
    assert "FINAL_TAIL_TOKEN_42" in ext_json["reconstructed_text"]
    assert long_body in md_text
    assert "FINAL_TAIL_TOKEN_42" in md_text
    assert long_body in txt_text
    assert "FINAL_TAIL_TOKEN_42" in txt_text


def test_stress_15000_chars_no_spaces_paginates_without_clipping(tmp_path):
    head_marker = "HEADMARKER_1122334455_"
    tail_marker = "_TAILMARKER_9876543210_END"
    stress_raw = (
        f"{head_marker}"
        + ("i" * 15000)
        + "1234567890"
        + " [cntrl+C] "
        + " [fn+F12] "
        + tail_marker
    )

    # Verify chunker hard-splits unbroken strings cleanly
    chunks = _chunk_text_for_pdf(stress_raw, max_chars=800)
    assert len(chunks) >= 19
    assert all(len(c) <= 800 for c in chunks)

    log_file = tmp_path / "stress.txt"
    log_file.write_text(stress_raw, encoding="utf-8")

    db = ForensicsDatabase(tmp_path / "stress.db")
    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=log_file,
    )
    db.close()

    assert result.overall_health == "HEALTHY"
    assert result.pdf_path.exists()

    pages = _extract_pdf_pages(result.pdf_path)
    full_pdf_text = "\n".join(pages)
    compact_pdf = re.sub(r"\s+", "", full_pdf_text)

    # Locate Section 12 start and tail pages (exclude Page 2 TOC index 1)
    sec12_pages = [
        idx
        for idx, p in enumerate(pages)
        if idx >= 2 and "Reconstructed Typed Text (Backspaces Applied):" in p
    ]
    assert sec12_pages, "Section 12 missing from report body pages"
    first_sec12_page = sec12_pages[0]

    tail_pages = [
        idx
        for idx, p in enumerate(pages)
        if idx >= first_sec12_page and tail_marker in re.sub(r"\s+", "", p)
    ]
    assert tail_pages, "Stress test tail marker clipped or missing from PDF!"
    assert tail_pages[-1] > first_sec12_page, "Expected Section 12 to span multiple PDF pages"

    assert head_marker in compact_pdf
    assert "[cntrl+C]" in compact_pdf
    assert "[fn+F12]" in compact_pdf
    assert "(cont.)" in full_pdf_text
    assert "(cont. 2)" in full_pdf_text

    # Markdown, TXT, JSON also retain full content without truncation
    md_text = result.markdown_path.read_text(encoding="utf-8")
    txt_text = result.txt_path.read_text(encoding="utf-8")
    json_data = json.loads(result.json_path.read_text(encoding="utf-8"))
    ext_json = json_data["external_keylogger_log"]

    assert head_marker in ext_json["reconstructed_text"]
    assert tail_marker in ext_json["reconstructed_text"]
    assert tail_marker in ext_json["preview_lines"][0]
    assert tail_marker in md_text
    assert tail_marker in txt_text


def test_ctrl_a_to_z_undo_redo_across_log_analytics_and_report(tmp_path, monkeypatch):
    from gdfo.adapters.base import ActiveWindowInfo, BaseOSAdapter, PlatformCapabilities
    from gdfo.core.security import SecurityPrivacyManager
    from gdfo.monitoring.keyboard_analytics import KeyboardAnalyticsCollector

    class _Win(BaseOSAdapter):
        def get_capabilities(self):
            return PlatformCapabilities("Windows", "11", True, True, True, True, False)

        def get_active_window(self):
            return ActiveWindowInfo("Code.exe", "editor.py", 1)

        def get_idle_seconds(self):
            return 0.0

    # 1. keypen.py: Ctrl+A..Z control codes, Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z, and VK fallback
    created: list[_FakeListener] = []
    clock = [700.0]
    monkeypatch.setattr(keypen_mod, "Listener", _make_fake_listener_factory(created))
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)

    log_file = tmp_path / "ctrl_all.txt"
    listener = keypen_mod.start_keypen_listener(log_file)
    ctrl_bytes = [
        ("\x01", "A"), ("\x02", "B"), ("\x03", "C"), ("\x04", "D"), ("\x05", "E"),
        ("\x06", "F"), ("\x07", "G"), ("\x0b", "K"), ("\x0c", "L"), ("\x0e", "N"),
        ("\x0f", "O"), ("\x10", "P"), ("\x11", "Q"), ("\x12", "R"), ("\x13", "S"),
        ("\x14", "T"), ("\x15", "U"), ("\x16", "V"), ("\x17", "W"), ("\x18", "X"),
        ("\x19", "Y"), ("\x1a", "Z"),
    ]
    events = []
    for ch, _ in ctrl_bytes:
        events += [("press", Key.ctrl_l), ("press", KeyCode.from_char(ch)), ("release", Key.ctrl_l)]
    # Ctrl+Shift+Z (both control char and vk-only form) + Ctrl+H via vk
    events += [
        ("press", Key.ctrl_l),
        ("press", Key.shift_l),
        ("press", KeyCode.from_char("\x1a")),
        ("release", Key.shift_l),
        ("release", Key.ctrl_l),
        ("press", Key.ctrl_l),
        ("press", Key.shift_l),
        ("press", KeyCode(vk=0x5A, char=None)),
        ("release", Key.shift_l),
        ("release", Key.ctrl_l),
        ("press", Key.ctrl_l),
        ("press", KeyCode(vk=0x48, char=None)),
        ("release", Key.ctrl_l),
    ]
    _press_seq(listener, events, clock, step=0.05)
    listener.stop()

    raw = log_file.read_text(encoding="utf-8")
    for _, letter in ctrl_bytes:
        assert f"[cntrl+{letter}]" in raw
    assert "[cntrl+Shift+Z]" in raw
    assert "[cntrl+H]" in raw

    summary = load_external_keylogger_log(log_file)
    assert summary is not None
    assert summary.special_key_counts["cntrl+Z"] == 1
    assert summary.special_key_counts["cntrl+Y"] == 1
    assert summary.special_key_counts["cntrl+Shift+Z"] == 2
    assert summary.special_key_counts["cntrl+A"] == 1
    assert summary.special_key_counts["cntrl+H"] == 1
    assert "[cntrl+Z]" in summary.reconstructed_text
    assert "[cntrl+Y]" in summary.reconstructed_text
    assert "[cntrl+Shift+Z]" in summary.reconstructed_text

    # 2. keyboard_analytics.py: UNDO, REDO (Ctrl+Y & Ctrl+Shift+Z), SELECT_ALL, SAVE
    db = ForensicsDatabase(tmp_path / "ctrl_report.db")
    sec = SecurityPrivacyManager()
    sec.set_keyboard_consent(True)
    kb = KeyboardAnalyticsCollector(db, sec, _Win(), enable_os_hook=False)
    kb.start()
    t = 10.0
    for vk, with_shift in [(0x5A, False), (0x59, False), (0x5A, True), (0x41, False), (0x53, False)]:
        kb.record_key_event(0x11, True, "Code.exe", monotonic_now=t); t += 0.01
        if with_shift:
            kb.record_key_event(0x10, True, "Code.exe", monotonic_now=t); t += 0.01
        kb.record_key_event(vk, True, "Code.exe", monotonic_now=t); t += 0.02
        kb.record_key_event(vk, False, "Code.exe", monotonic_now=t); t += 0.01
        if with_shift:
            kb.record_key_event(0x10, False, "Code.exe", monotonic_now=t); t += 0.01
        kb.record_key_event(0x11, False, "Code.exe", monotonic_now=t); t += 0.05
    kb.flush("GLOBAL", None)
    kb.stop()

    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=log_file,
    )
    db.close()

    md_text = result.markdown_path.read_text(encoding="utf-8")
    assert "| UNDO | 1 |" in md_text
    assert "| REDO | 2 |" in md_text
    assert "| SELECT_ALL | 1 |" in md_text
    assert "| SAVE | 1 |" in md_text

    # Section 12 in PDF must NOT truncate Special Key Tokens at 12 items
    pdf_text = "\n".join(_extract_pdf_pages(result.pdf_path))
    assert "cntrl+Z=1" in pdf_text
    assert "cntrl+Y=1" in pdf_text
    assert "cntrl+Shift+Z=2" in pdf_text
    assert "cntrl+A=1" in pdf_text
    assert "cntrl+W=1" in pdf_text


def test_unconditional_ctrl_bytes_main_row_vks_and_legacy_ctrl_sanitization(tmp_path, monkeypatch):
    """Control bytes without held_ctrls become [cntrl+X]; main-row VKs decode properly; PDF stays clean."""
    created: list[_FakeListener] = []
    clock = [900.0]
    monkeypatch.setattr(keypen_mod, "Listener", _make_fake_listener_factory(created))
    monkeypatch.setattr(keypen_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(keypen_mod, "_active_listener", None)
    monkeypatch.setattr(keypen_mod, "_active_log_path", None)

    # 1. keypen.py: raw control bytes with held_ctrls EMPTY + main-row VKs + CapsLock XOR Shift
    caps_shift = {"state": (False, False)}
    monkeypatch.setattr(keypen_mod, "_get_windows_lock_states", lambda: caps_shift["state"])

    log_file = tmp_path / "uncond_ctrl_vk.txt"
    listener = keypen_mod.start_keypen_listener(log_file)

    # Control bytes WITHOUT any preceding Key.ctrl_l press
    events = [
        ("press", KeyCode(char="\x01")),  # -> [cntrl+A]
        ("press", KeyCode(char="\x02")),  # -> [cntrl+B]
        ("press", KeyCode(char="\x03")),  # -> [cntrl+C]
        ("press", KeyCode(char="\x07")),  # -> [cntrl+G]
        ("press", KeyCode(char="\x18")),  # -> [cntrl+X]
        ("press", KeyCode(char="\x19")),  # -> [cntrl+Y]
        ("press", KeyCode(char="\x1a")),  # -> [cntrl+Z]
        ("press", KeyCode(char="\x08")),  # -> [BACKSPACE] (not cntrl+H)
        ("press", KeyCode(char="\x09")),  # -> literal tab
        ("press", KeyCode(char="\x0d")),  # -> newline
        ("press", KeyCode(vk=52, char=None)),   # -> "4"
        ("press", KeyCode(vk=54, char=None)),   # -> "6"
        ("press", KeyCode(vk=55, char=None)),   # -> "7"
        ("press", KeyCode(vk=0x20, char=None)), # -> " "
        ("press", KeyCode(char="\x1b")),        # -> [CTRL_0x1B], never raw \x1b
    ]
    _press_seq(listener, events, clock, step=0.05)

    # CapsLock XOR Shift for KeyCode(vk=65, char=None) -> a / A / A / a
    for state in ((False, False), (True, False), (False, True), (True, True)):
        caps_shift["state"] = state
        clock[0] += 0.05
        listener.on_press(KeyCode(vk=65, char=None))

    listener.stop()
    raw = log_file.read_text(encoding="utf-8")

    # No raw control bytes (except \n and \t)
    bad_ctrl = [ch for ch in raw if ord(ch) < 0x20 and ch not in ("\n", "\t")]
    assert bad_ctrl == [], f"Unexpected raw control bytes in log: {[hex(ord(c)) for c in bad_ctrl]}"

    for letter in ("A", "B", "C", "G", "X", "Y", "Z"):
        assert f"[cntrl+{letter}]" in raw
    assert "[cntrl+H]" not in raw
    assert "[BACKSPACE]" in raw
    assert "\t" in raw
    assert "\n" in raw
    assert "[VK_52]" not in raw
    assert "[VK_54]" not in raw
    assert "[VK_55]" not in raw
    assert "467 " in raw
    assert "[CTRL_0x1B]" in raw
    assert raw.endswith("aAAa")

    summary = load_external_keylogger_log(log_file)
    assert summary is not None
    for letter in ("A", "B", "C", "G", "X", "Y", "Z"):
        assert summary.special_key_counts[f"cntrl+{letter}"] == 1
    assert "\t" not in summary.reconstructed_text
    assert [ch for ch in summary.reconstructed_text if ord(ch) < 0x20 and ch != "\n"] == []

    # 2. _vk_to_char main-row mapping unit checks (while unknown vk=255 stays None)
    assert keypen_mod._vk_to_char(48, None) == "0"
    assert keypen_mod._vk_to_char(52, None) == "4"
    assert keypen_mod._vk_to_char(54, None) == "6"
    assert keypen_mod._vk_to_char(57, None) == "9"
    assert keypen_mod._vk_to_char(65, None) == "A"
    assert keypen_mod._vk_to_char(90, None) == "Z"
    assert keypen_mod._vk_to_char(0x20, None) == " "
    assert keypen_mod._vk_to_char(255, None) is None

    # 3. Legacy log containing raw \x01..\x1a bytes, main-row <VK>, and literal \t
    legacy_log = tmp_path / "legacy_raw_ctrl.txt"
    legacy_raw = "hi\x01\x03\x19\x1a\t<52><54><65><255>end"
    legacy_log.write_text(legacy_raw, encoding="utf-8")
    leg_summary = load_external_keylogger_log(legacy_log)
    assert leg_summary is not None
    assert leg_summary.reconstructed_text == "hi[cntrl+A][cntrl+C][cntrl+Y][cntrl+Z]    46A[VK_255]end"
    assert leg_summary.special_key_counts["cntrl+A"] == 1
    assert leg_summary.special_key_counts["cntrl+C"] == 1
    assert leg_summary.special_key_counts["cntrl+Y"] == 1
    assert leg_summary.special_key_counts["cntrl+Z"] == 1
    assert [ch for ch in leg_summary.reconstructed_text if ord(ch) < 0x20 and ch != "\n"] == []

    # 4. PDF renders cleanly without raw control bytes or literal tabs
    db = ForensicsDatabase(tmp_path / "legacy_ctrl_pdf.db")
    result = ConsolidatedPDFGenerator(db).generate_report(
        output_dir=tmp_path / "reports",
        external_log_path=legacy_log,
    )
    db.close()
    assert result.overall_health == "HEALTHY"
    pdf_text = "\n".join(_extract_pdf_pages(result.pdf_path))
    assert "cntrl+A=1" in pdf_text
    assert "cntrl+C=1" in pdf_text
    assert "cntrl+Y=1" in pdf_text
    assert "cntrl+Z=1" in pdf_text
    assert "46A[VK_255]end" in re.sub(r"\s+", "", pdf_text)
    assert [ch for ch in pdf_text if ord(ch) < 0x20 and ch not in ("\n", "\r", "\t")] == []
    txt_text = result.txt_path.read_text(encoding="utf-8")
    recon_section = txt_text.split("Reconstructed Typed Text (Backspaces Applied):", 1)[1].split("\n\n", 1)[0]
    assert "hi[cntrl+A][cntrl+C][cntrl+Y][cntrl+Z]    46A[VK_255]end" in recon_section
    assert [ch for ch in recon_section if ord(ch) < 0x20 and ch not in ("\n", "\r")] == []


# Keyboard Heatmap Validation

## Layout & Reconciliation Checks
1. **Cluster Completeness**:
   - **Function Row**: `ESC`, `F1`–`F12`, `PRTSCR`, `SCRLK`, `PAUSE` (16 keys)
   - **Main Typing**: `0`–`9`, `A`–`Z`, symbols, `BACKSPACE`, `TAB`, `CAPS`, `ENTER`, `LSHIFT`/`RSHIFT`, `LCTRL`/`RCTRL`, `LALT`/`RALT`, `LWIN`/`RWIN`, `APPS`, `SPACE` (61 ANSI / 62 ISO keys)
   - **Navigation**: `INSERT`, `HOME`, `PGUP`, `DELETE`, `END`, `PGDN` (6 keys)
   - **Arrows**: `UP`, `DOWN`, `LEFT`, `RIGHT` (4 keys)
   - **Numeric Keypad**: `NUMLOCK`, `NUMPAD_DIV`, `NUMPAD_MUL`, `NUMPAD_SUB`, `NUMPAD_ADD`, `NUMPAD_0`–`NUMPAD_9`, `NUMPAD_DEC`, `NUMPAD_ENTER` (17 keys)

2. **Heat Intensity Scale**:
   - `0` presses: Neutral dark keycap (`#1D222C` UI / `#E2E8F0` PDF)
   - `0 < ratio < 0.25`: Low (`#3B191E` UI / `#FECACA` PDF)
   - `0.25 <= ratio < 0.55`: Medium (`#7F1D1D` UI / `#F87171` PDF)
   - `0.55 <= ratio < 0.85`: High (`#B91C1C` UI / `#DC2626` PDF)
   - `ratio >= 0.85`: Highest (`#EF4444` UI / `#B91C1C` PDF)

3. **PDF Landscape Rendering**:
   - Section 7 renders on a dedicated `LandscapeBody` (`landscape(A4)`) page (`width > 700` pt drawing) with all 104 keys, intensity legend, and section breakdown table without splitting across pages.

"""Self-contained HTML calendar renderer.

The generated file has no external assets or network dependencies, so a single
.html file can be opened or shared on its own.
"""

from __future__ import annotations

import html
import os
from datetime import date
from pathlib import Path
from typing import Any

from storage import (
    COLORS,
    COLOR_ORDER,
    HTML_DIR,
    DataError,
    days_in_month,
    format_hours,
    iter_months,
    parse_iso_date,
)

_WEEKDAYS = ("一", "二", "三", "四", "五", "六", "日")
MARKER_BG = "#f2bd6b"
MARKER_INK = "#4a2b06"
_MARKER_SYMBOLS = {"❕", "！", "!"}

_CSS = r"""
:root {
  --paper: #f4f1ea;
  --card: #fffdf9;
  --ink: #26302b;
  --muted: #7c827c;
  --line: #d9d6cd;
  --line-strong: #bdb9ae;
  --unrecorded: #e3e5e6;
  --outside: #f7f5f0;
  --exam: #b94a3e;
  --marker: #f2bd6b;
  --marker-ink: #4a2b06;
  --serif: "Songti SC", "STSong", "SimSun", serif;
  --sans: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC",
    "Hiragino Sans GB", "Noto Sans CJK SC", sans-serif;
}

* { box-sizing: border-box; }

html { -webkit-text-size-adjust: 100%; }

body {
  margin: 0;
  color: var(--ink);
  background:
    radial-gradient(circle at 8% 2%, rgba(196, 215, 196, 0.34), transparent 28rem),
    radial-gradient(circle at 92% 18%, rgba(226, 203, 173, 0.28), transparent 26rem),
    var(--paper);
  font-family: var(--sans);
  line-height: 1.55;
}

.page {
  width: min(980px, calc(100% - 48px));
  margin: 0 auto;
  padding: 56px 0 48px;
}

.hero {
  padding: 6px 4px 28px;
  border-bottom: 1px solid var(--line-strong);
}

.eyebrow {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #6f766f;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.18em;
}

.eyebrow::before {
  content: "";
  width: 26px;
  height: 2px;
  background: var(--ink);
  display: inline-block;
}

h1 {
  margin: 15px 0 12px;
  font-family: var(--serif);
  font-size: clamp(32px, 5vw, 48px);
  font-weight: 700;
  letter-spacing: 0.03em;
  line-height: 1.15;
}

.meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  color: #60675f;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
}

.exam-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 4px 11px;
  border: 1px solid rgba(185, 74, 62, 0.34);
  border-radius: 999px;
  background: rgba(185, 74, 62, 0.07);
  color: var(--exam);
  font-weight: 700;
}

.exam-pill::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--exam);
}

.legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 18px;
  padding: 20px 4px 26px;
  color: #5b625b;
  font-size: 13px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}

.swatch {
  width: 13px;
  height: 13px;
  border-radius: 4px;
  border: 1px solid rgba(38, 48, 43, 0.12);
  display: inline-block;
}

.legend .hint {
  margin-left: auto;
  color: #8a8f88;
  font-size: 12px;
}

.month {
  margin: 0 0 30px;
  padding: 22px 22px 20px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--card);
  box-shadow: 0 16px 38px rgba(67, 62, 49, 0.06);
}

.month-head {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin: 0 2px 14px;
}

.month-head h2 {
  margin: 0;
  font-family: var(--serif);
  font-size: 23px;
  letter-spacing: 0.03em;
}

.month-head .month-en {
  color: #a0a39c;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
}

.calendar-wrap {
  overflow: hidden;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
}

table.calendar {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  background: #fffefb;
}

.calendar th {
  height: 34px;
  padding: 0;
  border-right: 1px solid var(--line);
  border-bottom: 1px solid var(--line-strong);
  background: #f1efe9;
  color: #737970;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.calendar th:last-child { border-right: 0; }

.calendar td {
  position: relative;
  height: 92px;
  padding: 0;
  border-right: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  vertical-align: top;
}

.calendar tr:last-child td { border-bottom: 0; }
.calendar td:last-child { border-right: 0; }

.day {
  position: relative;
  height: 100%;
  min-height: 92px;
  padding: 9px 10px 8px;
}

.date-number {
  display: block;
  color: #59615a;
  font-size: 13px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

td.blank {
  background:
    linear-gradient(135deg, rgba(244, 241, 234, 0.62), rgba(255, 253, 249, 0.9));
}

td.outside { background: var(--outside); }
td.outside .date-number { color: #b0aca1; font-weight: 500; }

td.unrecorded {
  background: var(--unrecorded);
}
td.unrecorded .date-number { color: #646a6b; }

td.recorded {
  transition: filter 0.14s ease, transform 0.14s ease;
}

td.recorded .day {
  cursor: pointer;
  outline: none;
}

td.recorded:hover,
td.recorded:focus-within {
  filter: saturate(1.04) brightness(0.985);
}

td.recorded:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 3px rgba(38, 48, 43, 0.55);
}

td.recorded:focus-visible .day {
  box-shadow: inset 0 0 0 3px rgba(38, 48, 43, 0.55);
  border-radius: 2px;
}

.hours {
  position: absolute;
  left: 10px;
  bottom: 10px;
  font-size: 25px;
  font-weight: 800;
  letter-spacing: -0.04em;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}

.hours small {
  margin-left: 2px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0;
  opacity: 0.58;
}

.has-note::after {
  content: "";
  position: absolute;
  right: 11px;
  bottom: 12px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.3;
}

/* Date markers (exams / milestones). Orange is intentional and takes
   precedence over the mood background; a thin strip keeps the mood color. */
td.marked {
  background: var(--marker);
  color: var(--marker-ink);
}

td.marked .marker-label {
  position: absolute;
  left: 9px;
  right: 9px;
  top: 29px;
  max-height: 28px;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
  font-size: 10.5px;
  font-weight: 800;
  line-height: 1.28;
  letter-spacing: 0.01em;
}

td.marked .hours {
  bottom: 7px;
  font-size: 21px;
}

td.marked .mood-strip {
  position: absolute;
  inset: 0 auto 0 0;
  width: 4px;
  background: var(--mood-color, transparent);
}

td.marker-only .marker-label {
  top: 36px;
  bottom: 8px;
  max-height: none;
  display: flex;
  align-items: center;
  font-size: 13px;
  line-height: 1.3;
}

td.marker-only .marker-symbol {
  justify-content: center;
  font-size: 27px;
  line-height: 1;
}

.exam-mark {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 2px 6px;
  border-radius: 999px;
  background: var(--exam);
  color: #fff;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.06em;
  line-height: 1.5;
}

td.exam-day { box-shadow: inset 0 0 0 2px rgba(185, 74, 62, 0.58); }

.footer {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  padding: 4px 4px 0;
  color: #91958e;
  font-size: 12px;
}

.footer .foot-note { text-align: right; }

/* ---- detail dialog: study receipt ---- */
.modal[hidden] { display: none; }

.modal {
  position: fixed;
  inset: 0;
  z-index: 20;
  display: grid;
  place-items: center;
  padding: 22px 16px;
  overflow: auto;
}

.modal-backdrop {
  position: absolute;
  inset: 0;
  background: rgba(24, 22, 18, 0.52);
  backdrop-filter: blur(5px);
}

.receipt-stage {
  position: relative;
  animation: receipt-in 0.38s cubic-bezier(0.22, 0.9, 0.32, 1) both;
}

@keyframes receipt-in {
  from { transform: translateY(18px) rotate(-1.1deg); opacity: 0; }
  to { transform: translateY(0) rotate(0deg); opacity: 1; }
}

.receipt {
  --rc-paper: #f6f3eb;
  --rc-ink: #242320;
  --rc-muted: #77736b;
  --rc-line: #a8a399;
  --rc-mono: "IBM Plex Mono", "Space Mono", "Courier New", "Consolas", monospace;
  --rc-serif: "Noto Serif SC", "Songti SC", "STSong", "SimSun", serif;
  position: relative;
  width: min(340px, calc(100vw - 44px));
  color: var(--rc-ink);
  background:
    url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='140' height='140' filter='url(%23n)' opacity='0.05'/%3E%3C/svg%3E") repeat,
    repeating-linear-gradient(93deg, transparent 0 52px, rgba(36, 35, 32, 0.022) 52px 53px),
    linear-gradient(177deg, rgba(255, 255, 255, 0.42), rgba(36, 35, 32, 0.035)),
    var(--rc-paper);
  box-shadow:
    0 1px 2px rgba(36, 35, 32, 0.1),
    0 10px 24px rgba(36, 35, 32, 0.16),
    0 26px 56px rgba(20, 18, 14, 0.24);
}

/* thermal-paper torn edges (paper-colored sawteeth, offline inline SVG) */
.rc-teeth {
  position: absolute;
  left: 0;
  right: 0;
  height: 6px;
  pointer-events: none;
}

.rc-teeth-top {
  top: -6px;
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='6'%3E%3Cpath d='M0 6 L6 0 L12 6 Z' fill='%23f6f3eb'/%3E%3C/svg%3E") repeat-x;
}

.rc-teeth-bottom {
  bottom: -6px;
  background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='6'%3E%3Cpath d='M0 0 L6 6 L12 0 Z' fill='%23f6f3eb'/%3E%3C/svg%3E") repeat-x;
}

.rc-body { padding: 30px 26px 24px; }

.rc-emoji {
  font-size: 56px;
  line-height: 1.15;
  text-align: center;
}

.rc-title {
  margin: 16px 0 0;
  font-family: var(--rc-mono);
  font-size: 19px;
  font-weight: 700;
  letter-spacing: 0.22em;
  text-indent: 0.22em;
  text-align: center;
}

.rc-subtitle {
  margin-top: 8px;
  color: var(--rc-muted);
  font-family: var(--rc-serif);
  font-size: 11.5px;
  letter-spacing: 0.42em;
  text-indent: 0.42em;
  text-align: center;
}

.rc-rule {
  margin: 20px 2px;
  border-top: 1px dashed var(--rc-line);
}

.rc-fields { margin: 0; }

.rc-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 14px;
  padding: 4.5px 0;
  font-family: var(--rc-mono);
  font-size: 12.5px;
}

.rc-row dt {
  color: var(--rc-muted);
  font-weight: 700;
  letter-spacing: 0.14em;
  white-space: nowrap;
}

.rc-row dd {
  margin: 0;
  text-align: right;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.rc-row-time dd {
  font-size: 17px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.rc-note-head {
  margin-bottom: 12px;
  color: var(--rc-muted);
  font-family: var(--rc-mono);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.3em;
  text-indent: 0.3em;
  text-align: center;
}

.rc-note {
  margin: 0 2px;
  font-family: var(--rc-serif);
  font-size: 14px;
  line-height: 2;
  text-align: center;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.rc-note.is-long { text-align: left; }

.rc-note.is-empty {
  color: var(--rc-muted);
  font-size: 12.5px;
  letter-spacing: 0.12em;
}

.rc-barcode {
  display: flex;
  align-items: stretch;
  justify-content: center;
  gap: 0;
  height: 38px;
  margin: 2px 0 8px;
}

.rc-barcode i {
  display: block;
  height: 100%;
  background: var(--rc-ink);
  opacity: 0.88;
}

.rc-no {
  font-family: var(--rc-mono);
  font-size: 11px;
  letter-spacing: 0.26em;
  text-indent: 0.26em;
  text-align: center;
}

.rc-thanks {
  margin-top: 16px;
  color: var(--rc-muted);
  font-family: var(--rc-mono);
  font-size: 9.5px;
  letter-spacing: 0.5em;
  text-indent: 0.5em;
  text-align: center;
}

.modal-close {
  position: absolute;
  top: -18px;
  right: -14px;
  width: 30px;
  height: 30px;
  border: 0;
  border-radius: 50%;
  background: rgba(246, 243, 235, 0.9);
  color: #4a473f;
  font-size: 19px;
  line-height: 1;
  cursor: pointer;
  box-shadow: 0 2px 8px rgba(20, 18, 14, 0.3);
}

.modal-close:hover { background: #fffdf7; }

body.modal-open { overflow: hidden; }

@media (max-width: 420px) {
  .rc-body { padding: 24px 20px 20px; }
  .rc-emoji { font-size: 48px; }
  .rc-title { font-size: 17px; }
  .modal-close { top: -14px; right: -6px; }
}

@media (max-width: 720px) {
  .page { width: calc(100% - 24px); padding-top: 26px; }
  .hero { padding-bottom: 20px; }
  .legend { gap: 8px 12px; padding: 16px 2px 18px; }
  .legend .hint { width: 100%; margin-left: 0; }
  .month { padding: 14px 12px 12px; border-radius: 14px; }
  .month-head h2 { font-size: 19px; }
  .calendar th { height: 28px; letter-spacing: 0.04em; }
  .calendar td, .day { height: 68px; min-height: 68px; }
  .day { padding: 7px 7px 6px; }
  .hours { left: 7px; bottom: 7px; font-size: 18px; }
  .hours small { font-size: 9px; }
  .date-number { font-size: 11px; }
  .exam-mark { top: 5px; right: 5px; font-size: 8px; padding: 1px 4px; }
  .has-note::after { right: 7px; bottom: 8px; width: 5px; height: 5px; }
  td.marked .marker-label {
    left: 7px; right: 7px; top: 22px; max-height: 21px; font-size: 9px;
  }
  td.marked .hours { bottom: 6px; font-size: 16px; }
  td.marker-only .marker-label {
    top: 24px; bottom: 6px; font-size: 10.5px;
  }
  td.marker-only .marker-symbol { font-size: 20px; }
  td.marked .mood-strip { width: 3px; }
  .footer { display: block; }
  .footer .foot-note { text-align: left; margin-top: 4px; }
}

@media print {
  body { background: #fff; }
  .page { width: 100%; padding: 0; }
  .month { break-inside: avoid; box-shadow: none; }
  .legend .hint { display: none; }
  .modal { display: none !important; }
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
"""

_JS = r"""
(() => {
  const modal = document.getElementById('detail-modal');
  if (!modal) return;

  const emojiEl = document.getElementById('rc-emoji');
  const dateEl = document.getElementById('rc-date');
  const dayEl = document.getElementById('rc-day');
  const moodEl = document.getElementById('rc-mood');
  const timeEl = document.getElementById('rc-time');
  const noteEl = document.getElementById('rc-note');
  const barcodeEl = document.getElementById('rc-barcode');
  const noEl = document.getElementById('rc-no');
  const closeBtn = modal.querySelector('.modal-close');
  const DAYS_EN = ['SUNDAY', 'MONDAY', 'TUESDAY', 'WEDNESDAY',
                   'THURSDAY', 'FRIDAY', 'SATURDAY'];
  let activeCell = null;

  function parseDate(iso) {
    const parts = iso.split('-').map(Number);
    if (parts.length !== 3 || parts.some(Number.isNaN)) return null;
    return new Date(parts[0], parts[1] - 1, parts[2]);
  }

  function drawBarcode(seed) {
    barcodeEl.textContent = '';
    const bars = [];
    bars.push(2, 1);
    for (const ch of seed) {
      const d = ch.charCodeAt(0);
      bars.push((d % 3) + 1, 1, ((d >> 2) % 2) + 1, 2, ((d >> 1) % 3) + 1, 1);
    }
    bars.push(1, 2);
    for (const width of bars) {
      const bar = document.createElement('i');
      bar.style.width = width + 'px';
      bar.style.marginRight = '1px';
      barcodeEl.appendChild(bar);
    }
  }

  function openModal(cell) {
    activeCell = cell;
    const iso = cell.dataset.date;
    const d = parseDate(iso);
    emojiEl.textContent = cell.dataset.emoji || '';
    dateEl.textContent = d ? iso.replace(/-/g, '.') : iso;
    dayEl.textContent = d ? DAYS_EN[d.getDay()] : '';
    moodEl.textContent = `${cell.dataset.colorName} · ${cell.dataset.emotion}`;
    timeEl.textContent = `${cell.dataset.time} HRS`;
    const text = cell.dataset.description || '';
    noteEl.textContent = text || '· 这天没有留下文字 ·';
    noteEl.classList.toggle('is-empty', !text);
    noteEl.classList.toggle('is-long', text.length > 24 || text.includes('\n'));
    const serial = d
      ? `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`
      : iso;
    drawBarcode(serial);
    noEl.textContent = `NO. ${serial}`;
    modal.hidden = false;
    document.body.classList.add('modal-open');
    closeBtn.focus();
  }

  function closeModal() {
    if (modal.hidden) return;
    modal.hidden = true;
    document.body.classList.remove('modal-open');
    if (activeCell) activeCell.focus();
    activeCell = null;
  }

  document.querySelectorAll('td.recorded').forEach((cell) => {
    cell.addEventListener('click', () => openModal(cell));
    cell.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openModal(cell);
      }
    });
  });

  closeBtn.addEventListener('click', closeModal);
  modal.querySelector('.modal-backdrop').addEventListener('click', closeModal);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeModal();
  });
})();
"""

_CALENDAR_JS = _JS


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _month_name_en(year: int, month: int) -> str:
    english = (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )
    return f"{english[month - 1]} {year}"


def _cell_html(
    day: date,
    in_period: bool,
    record: dict[str, Any] | None,
    exam_day: date,
    marker: str = "",
) -> str:
    number = day.day
    if not in_period:
        return (
            '<td class="outside"><div class="day">'
            f'<span class="date-number">{number}</span></div></td>'
        )

    marker = (marker or "").strip()
    exam_mark = '<span class="exam-mark">考试</span>' if day == exam_day else ""

    if record is None and not marker:
        exam_class = " exam-day" if day == exam_day else ""
        return (
            f'<td class="unrecorded{exam_class}"><div class="day">'
            f'<span class="date-number">{number}</span>{exam_mark}</div></td>'
        )

    if marker:
        label_class = "marker-label"
        label_text = marker
        if marker in _MARKER_SYMBOLS:
            label_class += " marker-symbol"
            # Use a dark glyph rather than the white emoji so the mark stays
            # legible on the orange cell.
            label_text = "!"
        label_html = f'<span class="{label_class}">{_e(label_text)}</span>'
        exam_class = " exam-day" if day == exam_day else ""

        if record is None:
            tooltip = f"标记：{marker}"
            if day == exam_day:
                tooltip += "\n考试日"
            aria = f"{day.isoformat()}，标记：{marker}"
            return (
                f'<td class="marked marker-only{exam_class}" '
                f'style="background:{MARKER_BG};color:{MARKER_INK}" '
                f'title="{_e(tooltip)}" aria-label="{_e(aria)}">'
                f'<div class="day"><span class="date-number">{number}</span>'
                f'{exam_mark}{label_html}</div></td>'
            )

        color = COLORS[record["color"]]
        hours = format_hours(record["time"])
        description = record.get("description", "")
        note_class = " has-note" if description else ""
        classes = ["recorded", "marked"]
        if description:
            classes.append("has-note")
        if day == exam_day:
            classes.append("exam-day")

        aria = f"{day.isoformat()}，标记：{marker}，{hours} 小时，{color['emotion']}"
        if description:
            aria += f"，描述：{description}"
        tooltip = f"标记：{marker}\n{hours} 小时 · {color['name']} · {color['emotion']}"
        tooltip += f"\n{description}" if description else "\n点击查看记录"
        return (
            f'<td class="{" ".join(classes)}" style="background:{MARKER_BG};'
            f'color:{MARKER_INK}" data-date="{day.isoformat()}" '
            f'data-time="{hours}" data-emoji="{_e(color["emoji"])}" '
            f'data-color-name="{_e(color["name"])}" '
            f'data-emotion="{_e(color["emotion"])}" '
            f'data-bg="{color["bg"]}" data-ink="{color["ink"]}" '
            f'data-marker="{_e(marker)}" '
            f'data-description="{_e(description)}" tabindex="0" '
            f'role="button" aria-label="{_e(aria)}" '
            f'title="{_e(tooltip)}">'
            f'<div class="day{note_class}">'
            f'<span class="mood-strip" style="--mood-color:{color["bg"]}"></span>'
            f'<span class="date-number">{number}</span>{exam_mark}'
            f'{label_html}'
            f'<span class="hours">{hours}<small>h</small></span>'
            f"</div></td>"
        )

    color = COLORS[record["color"]]
    hours = format_hours(record["time"])
    description = record.get("description", "")
    classes = ["recorded"]
    if description:
        classes.append("has-note")
    if day == exam_day:
        classes.append("exam-day")
    note_class = " has-note" if description else ""
    aria = f"{day.isoformat()}，{hours} 小时，{color['emotion']}"
    if description:
        aria += f"，描述：{description}"
    tooltip = f"{hours} 小时 · {color['name']} · {color['emotion']}"
    tooltip += f"\n{description}" if description else "\n点击查看记录"
    return (
        f'<td class="{" ".join(classes)}" style="background:{color["bg"]};'
        f'color:{color["ink"]}" data-date="{day.isoformat()}" '
        f'data-time="{hours}" data-emoji="{_e(color["emoji"])}" '
        f'data-color-name="{_e(color["name"])}" '
        f'data-emotion="{_e(color["emotion"])}" '
        f'data-bg="{color["bg"]}" data-ink="{color["ink"]}" '
        f'data-description="{_e(description)}" tabindex="0" '
        f'role="button" aria-label="{_e(aria)}" '
        f'title="{_e(tooltip)}">'
        f'<div class="day{note_class}">'
        f'<span class="date-number">{number}</span>{exam_mark}'
        f'<span class="hours">{hours}<small>h</small></span>'
        f"</div></td>"
    )


def _month_html(
    year: int,
    month: int,
    start: date,
    end: date,
    exam: date,
    records: dict[str, dict[str, Any]],
    markers: dict[str, str],
) -> str:
    first = date(year, month, 1)
    total = days_in_month(year, month)
    leading = first.weekday()  # Monday = 0
    cells: list[str] = []

    for _ in range(leading):
        cells.append('<td class="blank"></td>')

    for day_number in range(1, total + 1):
        day = date(year, month, day_number)
        in_period = start <= day <= end
        key = day.isoformat()
        record = records.get(key) if in_period else None
        marker = markers.get(key, "") if in_period else ""
        cells.append(_cell_html(day, in_period, record, exam, marker))

    while len(cells) % 7:
        cells.append('<td class="blank"></td>')

    rows = []
    for index in range(0, len(cells), 7):
        rows.append("<tr>" + "".join(cells[index : index + 7]) + "</tr>")

    headers = "".join(f"<th scope=\"col\">{name}</th>" for name in _WEEKDAYS)
    return f"""
    <section class="month" aria-label="{year}年{month}月">
      <div class="month-head">
        <h2>{year}年{month}月</h2>
        <span class="month-en">{_month_name_en(year, month)}</span>
      </div>
      <div class="calendar-wrap">
        <table class="calendar">
          <thead><tr>{headers}</tr></thead>
          <tbody>
            {''.join(rows)}
          </tbody>
        </table>
      </div>
    </section>
    """


def _legend_html(has_markers: bool = False) -> str:
    items = []
    for color_id in COLOR_ORDER:
        color = COLORS[color_id]
        items.append(
            '<span class="legend-item">'
            f'<i class="swatch" style="background:{color["bg"]}"></i>'
            f'{color["emoji"]} {color["name"]} · {color["emotion"]}</span>'
        )
    items.append(
        '<span class="legend-item">'
        '<i class="swatch" style="background:#e3e5e6"></i>未记录</span>'
    )
    if has_markers:
        items.append(
            '<span class="legend-item">'
            f'<i class="swatch" style="background:{MARKER_BG}"></i>日期标记</span>'
        )
    items.append(
        '<span class="legend-item">'
        '<span class="exam-mark" style="position:static;padding:2px 6px">考试</span>'
        "考试日</span>"
    )
    return '<div class="legend">' + "".join(items) + (
        '<span class="hint">点击有学习时长的日期，查看当天文字描述</span></div>'
    )


def render_period_html(period: dict[str, Any]) -> str:
    start = parse_iso_date(period["start"])
    end = parse_iso_date(period["end"])
    exam = parse_iso_date(period["exam"])
    name = str(period["name"])
    records = period.get("records", {}) or {}
    markers = period.get("markers", {}) or {}

    months = [
        _month_html(year, month, start, end, exam, records, markers)
        for year, month in iter_months(start, end)
    ]

    span_days = (end - start).days + 1
    title = f"{name} · 期末学习记录"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>{_e(title)}</title>
<style>{_CSS}</style>
</head>
<body>
<main class="page">
  <header class="hero">
    <div class="eyebrow">期末学习记录</div>
    <h1>{_e(name)}</h1>
    <div class="meta">
      <span>{start.isoformat()} — {end.isoformat()}</span>
      <span>{span_days} 天</span>
      <span class="exam-pill">考试日 {exam.isoformat()}</span>
    </div>
  </header>

  {_legend_html(bool(markers))}

  {''.join(months)}

  <footer class="footer">
    <span>记录周期：{_e(name)}</span>
    <span class="foot-note">本地生成 · 单个 HTML 文件即可查看与分享</span>
  </footer>
</main>

<div class="modal" id="detail-modal" hidden>
  <div class="modal-backdrop"></div>
  <div class="receipt-stage">
    <button class="modal-close" type="button" aria-label="关闭">×</button>
    <div class="receipt" role="dialog" aria-modal="true" aria-labelledby="rc-title">
      <span class="rc-teeth rc-teeth-top" aria-hidden="true"></span>
      <div class="rc-body">
        <!-- 顶部图形：第一版直接用当天心情 Emoji；后续可替换为手绘/线稿 SVG -->
        <div class="rc-emoji" id="rc-emoji" aria-hidden="true"></div>
        <h2 class="rc-title" id="rc-title">STUDY RECEIPT</h2>
        <div class="rc-subtitle">期末周 · 学习记录</div>
        <div class="rc-rule" aria-hidden="true"></div>
        <dl class="rc-fields">
          <div class="rc-row"><dt>DATE</dt><dd id="rc-date"></dd></div>
          <div class="rc-row"><dt>DAY</dt><dd id="rc-day"></dd></div>
          <div class="rc-row"><dt>MOOD</dt><dd id="rc-mood"></dd></div>
          <div class="rc-row rc-row-time"><dt>STUDY TIME</dt><dd id="rc-time"></dd></div>
        </dl>
        <div class="rc-rule" aria-hidden="true"></div>
        <div class="rc-note-head" aria-hidden="true">- DAILY NOTE -</div>
        <p class="rc-note" id="rc-note"></p>
        <div class="rc-rule" aria-hidden="true"></div>
        <div class="rc-barcode" id="rc-barcode" aria-hidden="true"></div>
        <div class="rc-no" id="rc-no"></div>
        <div class="rc-thanks">THANK YOU FOR TODAY</div>
      </div>
      <span class="rc-teeth rc-teeth-bottom" aria-hidden="true"></span>
    </div>
  </div>
</div>

<script>{_CALENDAR_JS}</script>
</body>
</html>
"""


def write_period_html(period: dict[str, Any]) -> Path:
    """Atomically write one shareable HTML file and return its path."""
    filename = Path(str(period.get("html_file", ""))).name
    if not filename or not filename.casefold().endswith(".html"):
        raise DataError("HTML 文件名无效")

    HTML_DIR.mkdir(parents=True, exist_ok=True)
    target = HTML_DIR / filename
    temp = HTML_DIR / f".{filename}.{os.getpid()}.tmp"
    content = render_period_html(period)
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except OSError as exc:
        raise DataError(f"无法写入 HTML 文件：{target}\n{exc}") from exc
    finally:
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass
    return target

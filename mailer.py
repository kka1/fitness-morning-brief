"""SMTP email sender with Material Design HTML email template.

Formats the Claude morning brief into a polished HTML email and sends it
via Gmail SMTP with App Password. No OAuth dependency for sending.

CLI: python mailer.py  — sends a test email with sample data.
"""

from __future__ import annotations

import logging
import re
import smtplib
import ssl
import traceback
from datetime import date, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import config
from engine import ReadinessResult

logger = logging.getLogger("fitness_brief")


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

READINESS_COLORS = {
    "green": {"bg": "#34a853", "label": "PUSH HARD"},
    "yellow": {"bg": "#fbbc04", "label": "TRAIN AS PLANNED"},
    "red": {"bg": "#ea4335", "label": "DELOAD / REST"},
}

# Material 3 palette
PRIMARY = "#1a73e8"
ON_PRIMARY = "#ffffff"
SURFACE = "#ffffff"
ON_SURFACE = "#1f1f1f"
ON_SURFACE_VARIANT = "#444746"
OUTLINE = "#e0e0e0"
SURFACE_CONTAINER = "#f8f9fa"

FONT_STACK = "'Roboto', 'Helvetica Neue', Arial, sans-serif"


# ---------------------------------------------------------------------------
# HTML template helpers
# ---------------------------------------------------------------------------

def _fmt_bound(v: float) -> str:
    """Format a zone boundary value — use int if whole, else 1 decimal."""
    return f"{v:.0f}" if v == int(v) else f"{v:.1f}"


def _zone_gauge(
    value: float,
    zones: list[tuple[str, float, float, str]],
    unit: str = "",
    baseline: float | None = None,
    reversed_scale: bool = False,
) -> str:
    """Render a 4-zone colored gauge bar with marker, range labels, and trend.

    Args:
        value: Current metric value.
        zones: List of (label, lo, hi, color) in **display order** (left to
               right = BAD → OPTIMAL).  For normal metrics lo < hi and values
               increase left-to-right.  For reversed metrics (like RHR) pass
               zones with lo > hi (e.g. BAD 100→75) and set reversed_scale.
        unit: Unit suffix for trend display (e.g. "ms", "h", "bpm").
        baseline: 7-day average for trend arrow.  None = no trend shown.
        reversed_scale: True when lower values are better (RHR).  Flips the
                        marker position so low values appear on the right.
    """
    n = len(zones)
    zone_widths = [abs(hi - lo) for _, lo, hi, _ in zones]
    total = sum(zone_widths) or 1

    # --- Determine scale endpoints ---
    if not reversed_scale:
        scale_lo = zones[0][1]
        scale_hi = zones[-1][2]
    else:
        scale_hi = max(zones[0][1], zones[0][2])   # highest value (bad end)
        scale_lo = min(zones[-1][1], zones[-1][2])  # lowest value (optimal end)
    scale_range = scale_hi - scale_lo or 1

    # --- Find active zone ---
    active_zone = zones[-1][0]
    for label, lo, hi, _ in zones:
        real_lo, real_hi = min(lo, hi), max(lo, hi)
        if real_lo <= value < real_hi:
            active_zone = label
            break
    else:
        # Value at or beyond last zone boundary
        last_lo, last_hi = min(zones[-1][1], zones[-1][2]), max(zones[-1][1], zones[-1][2])
        if value >= last_hi:
            active_zone = zones[-1][0] if not reversed_scale else zones[0][0]
        if value < min(zones[0][1], zones[0][2]):
            active_zone = zones[0][0] if not reversed_scale else zones[-1][0]

    # --- Marker position (0-100%) ---
    clamped = max(scale_lo, min(value, scale_hi))
    if not reversed_scale:
        marker_pct = ((clamped - scale_lo) / scale_range) * 100
    else:
        marker_pct = ((scale_hi - clamped) / scale_range) * 100
    marker_pct = max(2, min(98, marker_pct))

    # --- Build zone bar cells + range label cells ---
    zone_cells = ""
    range_cells = ""
    for i, (label, lo, hi, color) in enumerate(zones):
        w_pct = (zone_widths[i] / total) * 100
        is_active = label == active_zone
        opacity = "1.0" if is_active else "0.35"
        border = f"border-right:1px solid {SURFACE};" if i < n - 1 else ""
        zone_cells += (
            f'<td style="width:{w_pct:.1f}%;background:{color};opacity:{opacity};'
            f'height:12px;{border}"></td>'
        )
        real_lo, real_hi = min(lo, hi), max(lo, hi)
        range_cells += (
            f'<td style="width:{w_pct:.1f}%;text-align:center;font-size:9px;'
            f'color:{ON_SURFACE_VARIANT};font-family:{FONT_STACK};padding-top:1px;">'
            f'{_fmt_bound(real_lo)}–{_fmt_bound(real_hi)}</td>'
        )

    # --- Trend arrow ---
    trend_html = ""
    if baseline is not None and baseline > 0:
        trend_html = _trend_arrow(value, baseline, unit)

    # Marker row: use two table cells as spacers (left% | marker | right%)
    # This is email-safe — no position:absolute needed.
    left_pct = max(0, marker_pct - 1)
    right_pct = max(0, 100 - marker_pct - 1)

    return f"""\
<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:6px 0 2px 0;">
  <tr>
    <td style="padding:0;">
      <table width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td style="width:{left_pct:.1f}%;"></td>
          <td style="width:2%;text-align:center;font-size:14px;color:{ON_SURFACE};line-height:16px;padding:0;">▼</td>
          <td style="width:{right_pct:.1f}%;"></td>
        </tr>
      </table>
    </td>
    <td style="width:100px;"></td>
  </tr>
  <tr>
    <td style="padding:0;">
      <table width="100%" cellpadding="0" cellspacing="0" border="0"
             style="border-radius:6px;overflow:hidden;">
        <tr>{zone_cells}</tr>
        <tr>{range_cells}</tr>
      </table>
    </td>
    <td style="padding-left:8px;white-space:nowrap;font-size:11px;color:{ON_SURFACE_VARIANT};
               font-family:{FONT_STACK};vertical-align:middle;">
      {active_zone} {trend_html}
    </td>
  </tr>
</table>"""


def _trend_arrow(current: float, baseline: float, unit: str = "") -> str:
    """Return an HTML trend arrow comparing current to baseline.

    Green ↑ if >5% above, red ↓ if >5% below, gray → if within 5%.
    """
    if baseline == 0:
        return ""
    diff = current - baseline
    pct_change = (diff / baseline) * 100

    if pct_change > 5:
        arrow = "↑"
        color = "#34a853"
    elif pct_change < -5:
        arrow = "↓"
        color = "#ea4335"
    else:
        arrow = "→"
        color = "#9e9e9e"

    sign = "+" if diff > 0 else ""
    if unit in ("h",):
        diff_str = f"{sign}{diff:.1f}{unit}"
    else:
        diff_str = f"{sign}{diff:.0f}{unit}"

    return f'<span style="color:{color};font-weight:600;">{arrow} {diff_str}</span>'


def _degradation_notice(message: str) -> str:
    """Render an amber-styled inline degradation notice (Gmail-safe)."""
    return (
        f'<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:8px 0;">'
        f'<tr><td style="background:#fff8e1;border-left:3px solid #ffc107;'
        f'padding:8px 12px;font-size:12px;color:#795548;font-family:{FONT_STACK};">'
        f'&#9888; {message}</td></tr></table>'
    )


def _card(title: str, icon: str, content: str) -> str:
    """Wrap content in a Material Design card."""
    return f"""\
<table width="100%" cellpadding="0" cellspacing="0" border="0"
       style="margin-bottom:16px;background:{SURFACE};border-radius:12px;
              border:1px solid {OUTLINE};overflow:hidden;">
  <tr>
    <td style="padding:20px 24px 16px 24px;">
      <table width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td style="font-family:{FONT_STACK};font-size:13px;font-weight:600;
                     letter-spacing:0.5px;color:{ON_SURFACE_VARIANT};
                     text-transform:uppercase;padding-bottom:12px;">
            {icon} {title}
          </td>
        </tr>
        <tr>
          <td style="font-family:{FONT_STACK};font-size:14px;color:{ON_SURFACE};line-height:1.6;">
            {content}
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>"""


def _metric_row(label: str, value: str) -> str:
    return f"""\
<tr>
  <td style="padding:2px 0;font-family:{FONT_STACK};font-size:13px;color:{ON_SURFACE_VARIANT};">{label}</td>
  <td style="padding:2px 0 2px 12px;font-family:{FONT_STACK};font-size:14px;color:{ON_SURFACE};font-weight:500;">{value}</td>
</tr>"""


def _mini_bars(values: list[float], color: str = PRIMARY) -> str:
    """Render a 7-day sparkline using tiny table cells."""
    if not values:
        return ""
    max_val = max(values) if values else 1
    min_val = min(values) if values else 0
    spread = max_val - min_val if max_val != min_val else 1
    cells = ""
    for v in values:
        h = max(4, int(((v - min_val) / spread) * 24))
        cells += f'<td style="vertical-align:bottom;padding:0 1px;"><div style="width:8px;height:{h}px;background:{color};border-radius:2px;"></div></td>'
    return f'<table cellpadding="0" cellspacing="0" border="0" style="display:inline-table;"><tr>{cells}</tr></table>'


# ---------------------------------------------------------------------------
# Parse Claude brief into sections
# ---------------------------------------------------------------------------

def _parse_brief_sections(brief_text: str) -> dict[str, str]:
    """Parse Claude's brief text into sections by header patterns.

    Looks for headers like **READINESS**, **TODAY'S SESSION**, etc.
    Returns a dict mapping normalized section names to their content.
    """
    sections: dict[str, str] = {}
    current_key = "preamble"
    current_lines: list[str] = []

    section_patterns = {
        r"readiness\s*(assessment)?": "readiness",
        r"today.?s?\s*session": "session",
        r"today.?s?\s*workout": "session",
        r"workout\s*prescription": "session",
        r"execute\s*full\s*body": "session",
        r"progressive\s*overload": "session",
        r"execution\s*notes": "session",
        r"daily\s*targets": "daily_targets",
        r"nutrition.*activity": "daily_targets",
        r"fuel.*move": "daily_targets",
        r"nutrition\s+coaching": "nutrition_coaching",
        r"body\s*recomp": "recomp",
        r"coaching\s*note": "coaching",
        r"train\s*smart": "coaching",
    }

    for line in brief_text.split("\n"):
        stripped = line.strip().lower()
        # Remove markdown bold/header markers for matching
        clean = re.sub(r"[#*_\d.]+", "", stripped).strip()

        # Only treat lines that look like top-level headers (## or **TITLE**)
        # as section breaks — skip sub-headers (### or deeper)
        is_header = (
            re.match(r"^#{1,2}\s", line.strip())  # ## Header
            or re.match(r"^\*\*[A-Z]", line.strip())  # **BOLD HEADER**
        )

        matched = False
        if is_header:
            for pattern, key in section_patterns.items():
                if re.search(pattern, clean):
                    # If same section key, keep accumulating (don't split)
                    if key == current_key:
                        current_lines.append(line)
                        matched = True
                        break
                    # Save previous section
                    sections[current_key] = "\n".join(current_lines).strip()
                    current_key = key
                    current_lines = []
                    matched = True
                    break

        if not matched:
            current_lines.append(line)

    sections[current_key] = "\n".join(current_lines).strip()
    return sections


def _md_to_html(text: str) -> str:
    """Minimal markdown-to-HTML conversion for Claude's output."""
    lines = text.split("\n")
    result = []
    in_list = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if in_list:
                result.append("</ul>")
                in_list = False
            result.append("<br>")
            continue

        # Headers (### or ##)
        header_match = re.match(r"^(#{2,3})\s+(.+)", stripped)
        if header_match:
            if in_list:
                result.append("</ul>")
                in_list = False
            level = len(header_match.group(1))
            text = header_match.group(2)
            text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)  # strip bold in headers
            size = "15px" if level == 2 else "13px"
            result.append(
                f"<p style='margin:12px 0 4px 0;font-size:{size};font-weight:600;"
                f"color:{ON_SURFACE};'>{text}</p>"
            )
            continue

        # Bold
        stripped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", stripped)
        # Italic
        stripped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", stripped)

        # List items
        if re.match(r"^[-•]\s", stripped):
            if not in_list:
                result.append("<ul style='margin:4px 0;padding-left:20px;'>")
                in_list = True
            result.append(f"<li style='margin:2px 0;'>{stripped[2:]}</li>")
        else:
            if in_list:
                result.append("</ul>")
                in_list = False
            result.append(f"<p style='margin:4px 0;'>{stripped}</p>")

    if in_list:
        result.append("</ul>")

    return "\n".join(result)


# ---------------------------------------------------------------------------
# Nutrition card helpers
# ---------------------------------------------------------------------------

def _macro_progress_bar(actual: float, target: float, color: str, label: str) -> str:
    """Render a Gmail-safe table-based macro progress bar.

    Shows label with actual/target and a colored fill bar.
    Uses table-based rendering (no CSS position:absolute -- Gmail strips it).
    """
    if target <= 0:
        pct = 0
    else:
        pct = min(100, round((actual / target) * 100))

    # Over-target indicator
    over = actual > target
    border_color = "#ef5350" if over else color

    return f"""\
<table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:4px 0;">
  <tr>
    <td style="font-family:{FONT_STACK};font-size:12px;color:{ON_SURFACE_VARIANT};padding-bottom:2px;width:60px;">
      {label}
    </td>
    <td style="font-family:{FONT_STACK};font-size:12px;color:{ON_SURFACE};padding-bottom:2px;text-align:right;">
      {actual:.0f}g / {target:.0f}g ({pct}%)
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <table width="100%" cellpadding="0" cellspacing="0" border="0"
             style="background:#e8e8e8;border-radius:4px;overflow:hidden;border:1px solid {border_color};">
        <tr>
          <td style="width:{pct}%;background:{color};height:8px;border-radius:3px;">&nbsp;</td>
          <td style="height:8px;">&nbsp;</td>
        </tr>
      </table>
    </td>
  </tr>
</table>"""


def _build_nutrition_card(
    nutrition_data,   # NutritionData or None
    macro_targets,    # MacroTargets or None
    nutrition_averages: dict | None = None,
    nutrition_coaching_text: str = "",
) -> str:
    """Build the nutrition card: today's targets (prominent) + yesterday's recap (context).

    Returns empty string when macro_targets is None.
    When nutrition_data has no data, shows targets only (silent skip).
    """
    if macro_targets is None:
        return ""

    PROTEIN_COLOR = "#42a5f5"   # blue
    CARBS_COLOR = "#66bb6a"     # green
    FAT_COLOR = "#ffa726"       # orange

    day_type = "Training Day" if macro_targets.is_training_day else "Rest Day"

    # Build content parts
    parts = []

    # Day type badge
    badge_bg = "#e3f2fd" if macro_targets.is_training_day else "#f3e5f5"
    badge_color = "#1565c0" if macro_targets.is_training_day else "#7b1fa2"
    parts.append(
        f'<table cellpadding="0" cellspacing="0" border="0" style="margin-bottom:8px;">'
        f'<tr><td style="background:{badge_bg};color:{badge_color};font-family:{FONT_STACK};'
        f'font-size:11px;font-weight:600;padding:3px 10px;border-radius:12px;'
        f'letter-spacing:0.5px;text-transform:uppercase;">{day_type}</td></tr></table>'
    )

    # ------------------------------------------------------------------
    # TODAY'S TARGETS — the actionable part (always shown, prominent)
    # ------------------------------------------------------------------
    parts.append(
        f'<p style="margin:0 0 4px 0;font-family:{FONT_STACK};font-size:11px;'
        f'color:{ON_SURFACE_VARIANT};font-weight:600;text-transform:uppercase;'
        f'letter-spacing:0.5px;">Today\'s Targets</p>'
    )
    parts.append(
        f'<p style="margin:0 0 4px 0;font-family:{FONT_STACK};font-size:18px;'
        f'color:{ON_SURFACE};font-weight:700;">'
        f'{macro_targets.calories} cal</p>'
    )
    # Macro targets as a 3-column table
    parts.append(
        f'<table cellpadding="0" cellspacing="0" border="0" width="100%" '
        f'style="margin-bottom:4px;">'
        f'<tr>'
        f'<td style="font-family:{FONT_STACK};font-size:14px;color:{PROTEIN_COLOR};'
        f'font-weight:600;padding:4px 0;">'
        f'P {macro_targets.protein_g}g</td>'
        f'<td style="font-family:{FONT_STACK};font-size:14px;color:{CARBS_COLOR};'
        f'font-weight:600;padding:4px 0;">'
        f'C {macro_targets.carbs_g}g</td>'
        f'<td style="font-family:{FONT_STACK};font-size:14px;color:{FAT_COLOR};'
        f'font-weight:600;padding:4px 0;">'
        f'F {macro_targets.fat_g}g</td>'
        f'</tr></table>'
    )

    # Adjustments note (why targets differ from baseline)
    if macro_targets.has_yesterday_data and macro_targets.adjustments:
        adj = macro_targets.adjustments
        adj_parts = []
        for macro_name in ("protein", "carbs", "fat"):
            val = adj.get(macro_name, "")
            if val and val != "+0g (on target)" and val != "+0g (no data)":
                adj_parts.append(f"{macro_name.capitalize()}: {val}")
        if adj_parts:
            parts.append(
                f'<p style="margin:0 0 8px 0;font-family:{FONT_STACK};font-size:11px;'
                f'color:{ON_SURFACE_VARIANT};font-style:italic;">'
                f'Adjusted: {", ".join(adj_parts)}</p>'
            )

    # ------------------------------------------------------------------
    # YESTERDAY'S RECAP — context, smaller (only when data available)
    # ------------------------------------------------------------------
    has_intake = nutrition_data is not None and nutrition_data.has_data

    if has_intake:
        parts.append(
            f'<div style="margin:8px 0 0 0;padding:8px 0 0 0;'
            f'border-top:1px solid {OUTLINE};">'
            f'<p style="margin:0 0 4px 0;font-family:{FONT_STACK};font-size:11px;'
            f'color:{ON_SURFACE_VARIANT};font-weight:600;text-transform:uppercase;'
            f'letter-spacing:0.5px;">Yesterday ({nutrition_data.date.strftime("%-m/%-d")})</p>'
            f'</div>'
        )
        parts.append(
            f'<p style="margin:0 0 4px 0;font-family:{FONT_STACK};font-size:13px;'
            f'color:{ON_SURFACE};">'
            f'{nutrition_data.calories} cal &mdash; '
            f'P {nutrition_data.protein_g:.0f}g &middot; '
            f'C {nutrition_data.carbs_g:.0f}g &middot; '
            f'F {nutrition_data.fat_g:.0f}g</p>'
        )

        # Compact progress bars showing how yesterday compared to today's targets
        parts.append(_macro_progress_bar(
            nutrition_data.protein_g, macro_targets.protein_g, PROTEIN_COLOR, "Protein"
        ))
        parts.append(_macro_progress_bar(
            nutrition_data.carbs_g, macro_targets.carbs_g, CARBS_COLOR, "Carbs"
        ))
        parts.append(_macro_progress_bar(
            nutrition_data.fat_g, macro_targets.fat_g, FAT_COLOR, "Fat"
        ))

    # Weekly averages
    if nutrition_averages is not None:
        na = nutrition_averages
        parts.append(
            f'<p style="margin:8px 0 0 0;font-family:{FONT_STACK};font-size:11px;'
            f'color:{ON_SURFACE_VARIANT};">'
            f'{na["days"]}-day avg: {na["avg_calories"]:.0f} cal '
            f'| P {na["avg_protein_g"]:.0f}g '
            f'| C {na["avg_carbs_g"]:.0f}g '
            f'| F {na["avg_fat_g"]:.0f}g</p>'
        )

    # Nutrition coaching text from Claude
    if nutrition_coaching_text:
        parts.append(
            f'<div style="margin:12px 0 0 0;padding:8px 0 0 0;'
            f'border-top:1px solid {OUTLINE};">'
            f'{_md_to_html(nutrition_coaching_text)}</div>'
        )

    content = "\n".join(parts)
    return _card("Nutrition", "\U0001f372", content)


# ---------------------------------------------------------------------------
# Main HTML formatter
# ---------------------------------------------------------------------------

def format_brief_html(
    brief_text: str,
    readiness: dict,
    bio=None,
    body_comp=None,
    source_status: dict | None = None,
    nutrition_data=None,
    macro_targets=None,
    nutrition_averages: dict | None = None,
) -> str:
    """Build a Material Design HTML email from Claude's brief + structured data.

    Args:
        brief_text: Raw text output from Claude API.
        readiness: Dict from compute_readiness() with status, hrv_today, hrv_avg, etc.
        bio: BiometricData object (optional — used for progress bars).
        body_comp: BodyCompAnalysis object (optional — used for trend bars).

    Returns:
        Complete HTML string ready for email sending.
    """
    today_str = date.today().strftime("%A, %B %-d")

    # Support both ReadinessResult dataclass and legacy dict
    if isinstance(readiness, ReadinessResult):
        status = readiness.status.value
        hrv_today = readiness.hrv_today
        hrv_avg = readiness.hrv_baseline
        readiness_note_text = readiness.reasoning
    else:
        status = readiness.get("status", "yellow")
        hrv_today = readiness.get("hrv_today")
        hrv_avg = readiness.get("hrv_avg")
        readiness_note_text = readiness.get("note", "")

    status_info = READINESS_COLORS.get(status, READINESS_COLORS["yellow"])

    # Parse sections from Claude's text
    sections = _parse_brief_sections(brief_text)

    # Shared zone color palette (consistent across all gauges)
    Z_BAD = "#ef5350"      # red
    Z_OK = "#ffa726"       # orange
    Z_GOOD = "#66bb6a"     # green
    Z_OPTIMAL = "#42a5f5"  # blue

    hrv_zones = [
        ("BAD", 0, 20, Z_BAD),
        ("OK", 20, 35, Z_OK),
        ("GOOD", 35, 50, Z_GOOD),
        ("OPTIMAL", 50, 80, Z_OPTIMAL),
    ]
    sleep_zones = [  # sleep quality score (0-100)
        ("BAD", 0, 40, Z_BAD),
        ("OK", 40, 60, Z_OK),
        ("GOOD", 60, 80, Z_GOOD),
        ("OPTIMAL", 80, 100, Z_OPTIMAL),
    ]
    rhr_zones = [  # display order: BAD (left) → OPTIMAL (right); reversed scale
        ("BAD", 100, 75, Z_BAD),
        ("OK", 75, 65, Z_OK),
        ("GOOD", 65, 55, Z_GOOD),
        ("OPTIMAL", 55, 40, Z_OPTIMAL),
    ]

    readiness_metrics = '<table cellpadding="0" cellspacing="0" border="0" width="100%">'
    if hrv_today is not None:
        hrv_label = f"{hrv_today:.0f}ms"
        if hrv_avg:
            hrv_label += f" (avg {hrv_avg:.0f}ms)"
        readiness_metrics += _metric_row("HRV", hrv_label)
        readiness_metrics += f'<tr><td colspan="2">{_zone_gauge(hrv_today, hrv_zones, unit="ms", baseline=hrv_avg)}</td></tr>'
    if bio and getattr(bio, "resting_hr", None) is not None:
        rhr_val = bio.resting_hr
        rhr_baseline = getattr(bio, "resting_hr_avg", None)
        readiness_metrics += _metric_row("Resting HR", f"{rhr_val} bpm")
        readiness_metrics += f'<tr><td colspan="2">{_zone_gauge(rhr_val, rhr_zones, unit="bpm", baseline=rhr_baseline, reversed_scale=True)}</td></tr>'
    if bio and getattr(bio, "sleep_hours", None) is not None:
        sleep_h = bio.sleep_hours
        sleep_score = getattr(bio, "sleep_quality_score", None)
        deep = getattr(bio, "deep_minutes", None)
        rem = getattr(bio, "rem_minutes", None)

        # Build sleep label with stage breakdown
        sleep_label = f"{sleep_h:.1f}h"
        stage_parts = []
        if deep is not None:
            stage_parts.append(f"{deep}min deep")
        if rem is not None:
            stage_parts.append(f"{rem}min REM")
        if stage_parts:
            sleep_label += f" ({', '.join(stage_parts)})"

        if sleep_score is not None:
            readiness_metrics += _metric_row("Sleep Quality", f"{sleep_score}/100 — {sleep_label}")
            readiness_metrics += f'<tr><td colspan="2">{_zone_gauge(sleep_score, sleep_zones, unit="pts")}</td></tr>'
        else:
            readiness_metrics += _metric_row("Sleep", sleep_label)
            # Fallback: hours-based gauge if no quality score
            hours_zones = [
                ("BAD", 0, 5, Z_BAD), ("OK", 5, 6.5, Z_OK),
                ("GOOD", 6.5, 8, Z_GOOD), ("OPTIMAL", 8, 10, Z_OPTIMAL),
            ]
            readiness_metrics += f'<tr><td colspan="2">{_zone_gauge(sleep_h, hours_zones, unit="h")}</td></tr>'
    readiness_metrics += "</table>"

    # --- Fitbit degradation notice for readiness ---
    fitbit_notice = ""
    if source_status:
        from data_fetchers import SourceStatus
        fitbit_fr = source_status.get("fitbit")
        if fitbit_fr and fitbit_fr.status == SourceStatus.FAILED:
            fitbit_notice = _degradation_notice(
                f"Fitbit data unavailable ({fitbit_fr.error_hint}). Readiness defaulting to yellow."
            )
        elif fitbit_fr and fitbit_fr.status == SourceStatus.STALE:
            stale_detail = fitbit_fr.error_hint or "stale data"
            fitbit_notice = _degradation_notice(
                f"Fitbit biometrics are stale -- {stale_detail}. Readiness based on stale data."
            )

    readiness_note = sections.get("readiness", readiness_note_text)
    if readiness_note:
        readiness_metrics += f'<p style="margin:8px 0 0 0;font-size:13px;color:{ON_SURFACE_VARIANT};">{_md_to_html(readiness_note)}</p>'

    readiness_card = f"""\
<table width="100%" cellpadding="0" cellspacing="0" border="0"
       style="margin-bottom:16px;border-radius:12px;overflow:hidden;border:1px solid {OUTLINE};">
  <tr>
    <td style="background:{status_info['bg']};padding:16px 24px;">
      <table width="100%" cellpadding="0" cellspacing="0" border="0">
        <tr>
          <td style="font-family:{FONT_STACK};font-size:13px;font-weight:600;
                     letter-spacing:0.5px;color:{ON_PRIMARY};text-transform:uppercase;">
            READINESS: {status.upper()}
          </td>
          <td align="right" style="font-family:{FONT_STACK};font-size:22px;color:{ON_PRIMARY};">
            {"🟢" if status == "green" else "🟡" if status == "yellow" else "🔴"}
          </td>
        </tr>
        <tr>
          <td colspan="2" style="font-family:{FONT_STACK};font-size:14px;color:{ON_PRIMARY};padding-top:4px;">
            {status_info['label']}
          </td>
        </tr>
      </table>
    </td>
  </tr>
  <tr>
    <td style="padding:16px 24px;background:{SURFACE};">
      {fitbit_notice}
      {readiness_metrics}
    </td>
  </tr>
</table>"""

    # --- Session card (with workout degradation notice) ---
    session_content = _md_to_html(sections.get("session", "See your training plan."))
    workout_notice = ""
    if source_status:
        from data_fetchers import SourceStatus
        workout_fr = source_status.get("workouts")
        if workout_fr and workout_fr.status == SourceStatus.FAILED:
            workout_notice = _degradation_notice(
                f"Workout data unavailable ({workout_fr.error_hint}). Recommending rest day."
            )
    session_card = _card("Today's Workout", "🏋️", workout_notice + session_content)

    # --- Nutrition card (replaces Daily Targets) ---
    nutrition_coaching_text = sections.get("nutrition_coaching", "")
    nutrition_card = _build_nutrition_card(
        nutrition_data,
        macro_targets,
        nutrition_averages=nutrition_averages,
        nutrition_coaching_text=nutrition_coaching_text,
    )

    # --- Body recomp card (with Withings degradation notice) ---
    withings_notice = ""
    if source_status:
        from data_fetchers import SourceStatus
        withings_fr = source_status.get("withings")
        if withings_fr and withings_fr.status == SourceStatus.FAILED:
            withings_notice = _degradation_notice(
                f"Withings data unavailable ({withings_fr.error_hint}). No body composition data today."
            )
        elif withings_fr and withings_fr.status == SourceStatus.STALE:
            stale_date = ""
            if withings_fr.last_available:
                la_date = withings_fr.last_available
                if hasattr(la_date, 'strftime'):
                    stale_date = la_date.strftime("%Y-%m-%d")
                    days_stale = (date.today() - la_date.date() if hasattr(la_date, 'date') and callable(la_date.date) else date.today() - la_date).days
                    stale_date = f"{stale_date} ({days_stale} day{'s' if days_stale != 1 else ''} ago)"
            withings_notice = _degradation_notice(
                f"Body composition data is from {stale_date}." if stale_date else "Body composition data is stale."
            )

    recomp_parts = []
    if body_comp:
        weight_kg = getattr(body_comp, "latest_weight_kg", None)
        fat_pct = getattr(body_comp, "latest_fat_pct", None)
        muscle_kg = getattr(body_comp, "latest_muscle_kg", None)
        if weight_kg is not None:
            weight_lbs = round(weight_kg * 2.20462, 1)
            recomp_parts.append(f"<strong>Weight:</strong> {weight_kg:.1f}kg ({weight_lbs}lb)")
        if fat_pct is not None:
            recomp_parts.append(f"<strong>Body fat:</strong> {fat_pct:.1f}%")
        if muscle_kg is not None:
            recomp_parts.append(f"<strong>Muscle:</strong> {muscle_kg:.1f}kg")

    recomp_text = sections.get("recomp", "")
    if recomp_parts:
        recomp_content = "<br>".join(recomp_parts)
        if recomp_text:
            recomp_content += f"<br><br>{_md_to_html(recomp_text)}"
    elif recomp_text:
        recomp_content = _md_to_html(recomp_text)
    else:
        recomp_content = "No body composition data available."

    recomp_card = _card("Body Recomp Pulse", "📊", withings_notice + recomp_content)

    # --- Coaching note card ---
    coaching_text = sections.get("coaching", "")
    coaching_card = ""
    if coaching_text:
        coaching_card = _card("Coaching Note", "💡", _md_to_html(coaching_text))

    # --- Assemble full email ---
    html = f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1.0">
  <title>Morning Training Brief</title>
</head>
<body style="margin:0;padding:0;background:{SURFACE_CONTAINER};font-family:{FONT_STACK};">
  <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{SURFACE_CONTAINER};">
    <tr>
      <td align="center" style="padding:24px 16px;">
        <table width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;">
          <!-- Header -->
          <tr>
            <td style="padding:0 0 20px 0;">
              <table width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  <td style="font-family:{FONT_STACK};font-size:22px;font-weight:700;color:{ON_SURFACE};">
                    🏋️ Morning Training Brief
                  </td>
                </tr>
                <tr>
                  <td style="font-family:{FONT_STACK};font-size:14px;color:{ON_SURFACE_VARIANT};padding-top:4px;">
                    {today_str}
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Readiness -->
          <tr><td>{readiness_card}</td></tr>

          <!-- Today's Workout -->
          <tr><td>{session_card}</td></tr>

          <!-- Nutrition -->
          <tr><td>{nutrition_card}</td></tr>

          <!-- Body Recomp -->
          <tr><td>{recomp_card}</td></tr>

          <!-- Coaching Note -->
          <tr><td>{coaching_card}</td></tr>

          <!-- Footer -->
          <tr>
            <td style="padding:16px 0 0 0;text-align:center;
                       font-family:{FONT_STACK};font-size:11px;color:{ON_SURFACE_VARIANT};">
              Generated by Fitness Morning Brief
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return html


# ---------------------------------------------------------------------------
# SMTP sender
# ---------------------------------------------------------------------------

def send_brief_smtp(
    subject: str,
    html_body: str,
    plain_text: str,
    to: str,
    dry_run: bool = False,
) -> bool:
    """Send an email via Gmail SMTP with App Password.

    Args:
        subject: Email subject line.
        html_body: HTML version of the email body.
        plain_text: Plain-text fallback.
        to: Recipient email address.
        dry_run: If True, build the message but don't send.

    Returns:
        True if sent successfully (or dry_run), False on error.
    """
    # Build MIME message
    msg = MIMEMultipart("alternative")
    sender = config.SENDER_EMAIL
    msg["To"] = to
    msg["From"] = sender
    msg["Subject"] = subject
    msg.attach(MIMEText(plain_text, "plain"))
    msg.attach(MIMEText(html_body, "html"))

    if dry_run:
        logger.info("[DRY RUN] Would send email to %s — Subject: %s — HTML size: %d bytes",
                     to, subject, len(html_body))
        return True

    if not config.GMAIL_APP_PASSWORD:
        logger.error("GMAIL_APP_PASSWORD not set in .env — cannot send email")
        return False

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context, timeout=30) as server:
            server.login(sender, config.GMAIL_APP_PASSWORD)
            server.sendmail(sender, to, msg.as_string())
        logger.info("Email sent to %s — Subject: %s", to, subject)
        return True
    except smtplib.SMTPAuthenticationError:
        logger.error(
            "SMTP authentication failed — check GMAIL_APP_PASSWORD in .env. "
            "Generate at: myaccount.google.com/apppasswords (requires 2FA enabled)"
        )
        return False
    except smtplib.SMTPException as e:
        logger.error("SMTP error sending email: %s", e)
        return False
    except OSError as e:
        logger.error("Network error sending email: %s", e)
        return False


def send_error_alert(error: Exception, step: str, to: str) -> bool:
    """Send a pipeline crash notification email with traceback.

    Args:
        error: The exception that caused the crash.
        step: Name of the pipeline step that failed.
        to: Recipient email address.

    Returns:
        True if alert sent, False on failure.
    """
    tb_lines = traceback.format_exception(type(error), error, error.__traceback__)
    tb_text = "".join(tb_lines)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    subject = "Pipeline Error - Fitness Morning Brief"
    html_body = f"""\
<!DOCTYPE html>
<html>
<body style="font-family:monospace;padding:20px;margin:0;background:#fff;">
  <h2 style="color:#ea4335;margin-top:0;">Pipeline Failed</h2>
  <p><strong>Step:</strong> {step}</p>
  <p><strong>Error:</strong> {type(error).__name__}: {error}</p>
  <p><strong>Time:</strong> {timestamp}</p>
  <h3>Traceback</h3>
  <pre style="background:#f5f5f5;padding:16px;overflow-x:auto;font-size:12px;">{tb_text}</pre>
</body>
</html>"""

    plain_text = (
        f"Pipeline Failed\n\n"
        f"Step: {step}\n"
        f"Error: {type(error).__name__}: {error}\n"
        f"Time: {timestamp}\n\n"
        f"Traceback:\n{tb_text}"
    )

    return send_brief_smtp(subject, html_body, plain_text, to)


def send_all_failed_email(errors: dict, to: str) -> bool:
    """Send an error-only email when all data sources have failed.

    Args:
        errors: Dict mapping source name to error hint string.
        to: Recipient email address.

    Returns:
        True if sent, False on failure.
    """
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    error_rows = ""
    error_lines = []
    for source, hint in errors.items():
        error_rows += (
            f'<tr><td style="padding:8px 12px;border-bottom:1px solid #e0e0e0;'
            f'font-family:{FONT_STACK};font-size:14px;font-weight:600;color:#1f1f1f;">'
            f'{source}</td>'
            f'<td style="padding:8px 12px;border-bottom:1px solid #e0e0e0;'
            f'font-family:{FONT_STACK};font-size:13px;color:#795548;">'
            f'{hint}</td></tr>'
        )
        error_lines.append(f"  - {source}: {hint}")

    subject = "Pipeline Error - Fitness Morning Brief"
    html_body = f"""\
<!DOCTYPE html>
<html>
<body style="margin:0;padding:0;background:#f8f9fa;font-family:{FONT_STACK};">
  <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f8f9fa;">
    <tr>
      <td align="center" style="padding:24px 16px;">
        <table width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;">
          <tr>
            <td style="background:#ea4335;padding:16px 24px;border-radius:12px 12px 0 0;">
              <p style="margin:0;font-size:18px;font-weight:700;color:#ffffff;">
                All Data Sources Failed
              </p>
              <p style="margin:4px 0 0 0;font-size:13px;color:#ffffff;opacity:0.9;">
                {timestamp}
              </p>
            </td>
          </tr>
          <tr>
            <td style="background:#ffffff;padding:20px 24px;border:1px solid #e0e0e0;border-top:none;border-radius:0 0 12px 12px;">
              <p style="margin:0 0 16px 0;font-size:14px;color:#1f1f1f;">
                The morning brief could not be generated because all data sources failed.
                No brief was sent today.
              </p>
              <table width="100%" cellpadding="0" cellspacing="0" border="0"
                     style="border:1px solid #e0e0e0;border-radius:8px;overflow:hidden;">
                <tr style="background:#f5f5f5;">
                  <td style="padding:8px 12px;font-size:12px;font-weight:600;color:#444746;text-transform:uppercase;">Source</td>
                  <td style="padding:8px 12px;font-size:12px;font-weight:600;color:#444746;text-transform:uppercase;">Error</td>
                </tr>
                {error_rows}
              </table>
              <p style="margin:16px 0 0 0;font-size:13px;color:#444746;">
                <strong>Suggestions:</strong> Check API credentials, network connectivity,
                and service status pages. Re-authorize tokens if expired.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    plain_text = (
        f"All Data Sources Failed\n"
        f"Time: {timestamp}\n\n"
        f"No brief was generated today.\n\n"
        f"Errors:\n"
        + "\n".join(error_lines)
        + "\n\nCheck API credentials, network connectivity, and service status pages."
    )

    return send_brief_smtp(subject, html_body, plain_text, to)


def save_brief_fallback(brief_text: str, html_body: str) -> str:
    """Save brief to local file when email send fails.

    Args:
        brief_text: Plain-text version of the brief.
        html_body: HTML version of the brief.

    Returns:
        Path to the saved text file.
    """
    fallback_dir = Path(config.LOG_DIR) / "unsent_briefs"
    fallback_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    txt_path = fallback_dir / f"brief_{timestamp}.txt"
    html_path = fallback_dir / f"brief_{timestamp}.html"

    txt_path.write_text(brief_text, encoding="utf-8")
    html_path.write_text(html_body, encoding="utf-8")

    logger.warning("Brief saved to fallback: %s (email send failed)", txt_path)
    return str(txt_path)


# ---------------------------------------------------------------------------
# CLI test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Configure basic logging for CLI test
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )

    # Sample data for testing
    sample_readiness = {
        "status": "green",
        "hrv_today": 35.0,
        "hrv_avg": 32.0,
        "ratio": 1.094,
        "note": "Push hard",
    }

    sample_brief = """\
## Readiness

Your HRV is 9% above your 7-day average — you're recovered and ready to push.
Sleep was solid at 8.1 hours. Green light for a hard session today.

## Today's Session

Session A: Full Body Strength

- **Barbell Squat**: 4x5 @ 185lb (up from 180lb last session — add 5lb)
- **Bench Press**: 4x8 @ 135lb (hit all reps last time — try 140lb)
- **Barbell Row**: 3x8 @ 115lb (keep weight, focus on controlled eccentric)
- **Overhead Press**: 3x8 @ 75lb (all reps completed — move to 80lb)
- **Romanian Deadlift**: 3x10 @ 135lb (maintain, focus on hamstring stretch)

## Body Recomp Pulse

Weight trending stable at 53.8kg (118.6lb) over the past week. Body fat at 23.6%
is holding steady. At your current rate, expect visible changes in 4-6 weeks.
Keep protein at 120g+ daily.

## Coaching Note

Progressive overload priority today: Squat +5lb and Bench +5lb. If the last
rep on squats feels like RPE 9+, stay at 180lb for one more session.
"""

    print("Formatting test email...\n")
    html = format_brief_html(sample_brief, sample_readiness)

    today = date.today().strftime("%A, %B %-d")
    subject = f"Your Morning Training Brief — {today}"

    print("Sending test email (dry run)...")
    ok = send_brief_smtp(
        subject=subject,
        html_body=html,
        plain_text=sample_brief,
        to=config.EMAIL_ADDRESS,
        dry_run=True,
    )

    if ok:
        print(f"\n[DRY RUN] Test passed for {config.EMAIL_ADDRESS}")
    else:
        print("\nFailed dry run test. Check errors above.")

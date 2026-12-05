"""Render the five final actionable-Pareto experiment figures from frozen CSVs."""

from __future__ import annotations

import csv
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent / "results"
FONT_REGULAR = Path("C:/Windows/Fonts/segoeui.ttf")
FONT_BOLD = Path("C:/Windows/Fonts/segoeuib.ttf")
INK = "#243447"
MUTED = "#64748b"
GRID = "#dbe3ea"
BLUE = "#187ca5"
ORANGE = "#d97706"
GREEN = "#248146"
RED = "#c44938"
PURPLE = "#7c5caa"
TARGET_COLORS = [BLUE, ORANGE, GREEN, RED, PURPLE]


def font(size: int, bold: bool = False):
    path = FONT_BOLD if bold else FONT_REGULAR
    return ImageFont.truetype(str(path) if path.exists() else "DejaVuSans.ttf", size)


def canvas(title: str, subtitle: str = ""):
    image = Image.new("RGB", (1800, 1050), "white")
    draw = ImageDraw.Draw(image)
    draw.text((70, 45), title, font=font(42, True), fill=INK)
    if subtitle:
        draw.text((70, 105), subtitle, font=font(22), fill=MUTED)
    return image, draw


def text(draw, xy, value, size=20, color=INK, anchor="la", bold=False):
    draw.text(xy, str(value), font=font(size, bold), fill=color, anchor=anchor)


def save(image: Image.Image, name: str):
    image.save(ROOT / f"{name}.png", dpi=(180, 180))
    image.save(ROOT / f"{name}.pdf", "PDF", resolution=180.0)


def rows(name: str):
    with (ROOT / name).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def axes(draw, box, xlabels, ymax, yticks, ylabel=""):
    left, top, right, bottom = box
    for tick in yticks:
        y = bottom - (bottom - top) * tick / ymax
        draw.line((left, y, right, y), fill=GRID, width=2)
        text(draw, (left - 18, y), f"{tick:g}", 18, MUTED, "rm")
    draw.line((left, top, left, bottom), fill=INK, width=3)
    draw.line((left, bottom, right, bottom), fill=INK, width=3)
    width = (right - left) / len(xlabels)
    centers = [left + width * (index + 0.5) for index in range(len(xlabels))]
    for center, label in zip(centers, xlabels):
        lines = str(label).split("\n")
        for line_index, line in enumerate(lines):
            text(draw, (center, bottom + 20 + line_index * 25), line, 18, MUTED, "mt")
    if ylabel:
        text(draw, (35, (top + bottom) / 2), ylabel, 19, MUTED, "mm")
    return centers, lambda value: bottom - (bottom - top) * value / ymax


def ablation():
    data = rows("actionable-ablation.csv")
    values = [
        sum(int(row["ordinary_candidates"]) for row in data),
        sum(int(row["temporal_0_24h_min10"]) for row in data),
        sum(int(row["actionable_1_24h_min10"]) for row in data),
        sum(int(row["pareto_frontier"]) for row in data),
    ]
    labels = ["TaSRM\ncandidates", "0–24 h\nmin. 10 hits", "1–24 h\nmin. 10 hits", "Pareto\nfrontier"]
    image, draw = canvas("Ablation: how each stage reduces the rule set", "Five purchase targets; 10,000 training users")
    centers, y = axes(draw, (150, 210, 1710, 870), labels, 450, [0, 100, 200, 300, 400], "Rules")
    colors = ["#94a3b8", BLUE, ORANGE, GREEN]
    bar_width = 220
    for center, value, color in zip(centers, values, colors):
        draw.rounded_rectangle((center - bar_width / 2, y(value), center + bar_width / 2, 870), radius=14, fill=color)
        text(draw, (center, y(value) - 18), value, 31, color, "mb", True)
    for index in range(len(values) - 1):
        reduction = 100 * (1 - values[index + 1] / values[index])
        x = (centers[index] + centers[index + 1]) / 2
        text(draw, (x, 355), f"−{reduction:.1f}%", 21, MUTED, "mm", True)
    save(image, "fig9_actionable_ablation")


def independent_test():
    data = rows("actionable-multitarget-independent.csv")
    labels = [f"Target {row['target_rank']}" for row in data]
    image, draw = canvas("Independent-test validation across five purchase targets", "Frontier rules found on training users and independently evaluated on test users")
    centers, y = axes(draw, (150, 230, 1710, 850), labels, 6, [0, 1, 2, 3, 4, 5, 6], "Rules")
    width = 64
    series = [("train_frontier", "Train frontier", BLUE, -width), ("test_frontier", "Test frontier", ORANGE, 0), ("frontier_overlap", "Overlap", GREEN, width)]
    for key, _, color, offset in series:
        for center, row in zip(centers, data):
            value = int(row[key])
            draw.rectangle((center + offset - 27, y(value), center + offset + 27, 850), fill=color)
            text(draw, (center + offset, y(value) - 9), value, 18, color, "mb", True)
    x = 190
    for _, label, color, _ in series:
        draw.rectangle((x, 165, x + 30, 187), fill=color)
        text(draw, (x + 42, 176), label, 19, MUTED, "lm")
        x += 260
    text(draw, (1510, 176), "All 14 train-frontier rules", 19, GREEN, "mm", True)
    text(draw, (1510, 205), "remain valid on test", 19, GREEN, "mm")
    save(image, "fig10_independent_test")


def pareto_shift():
    data = rows("actionable-selected-frontiers.csv")
    image, draw = canvas("Selected Pareto rules: train-to-test movement", "Coverage versus actionable confidence; lines connect the same rule")
    box = (170, 220, 1690, 875)
    left, top, right, bottom = box
    xmax, ymax = 0.36, 0.12
    for tick in [0, .05, .10, .15, .20, .25, .30, .35]:
        x = left + (right - left) * tick / xmax
        draw.line((x, top, x, bottom), fill=GRID, width=2)
        text(draw, (x, bottom + 17), f"{tick:.0%}", 17, MUTED, "mt")
    for tick in [0, .02, .04, .06, .08, .10, .12]:
        y = bottom - (bottom - top) * tick / ymax
        draw.line((left, y, right, y), fill=GRID, width=2)
        text(draw, (left - 15, y), f"{tick:.0%}", 17, MUTED, "rm")
    draw.rectangle(box, outline=INK, width=3)
    text(draw, ((left + right) / 2, 950), "Coverage", 22, INK, "mm", True)
    text(draw, (left, 205), "Actionable confidence", 18, INK, "lt", True)
    for row in data:
        rank = ["10941868", "11542572", "5856468", "16583256", "19024424"].index(row["target_item"])
        color = TARGET_COLORS[rank]
        tx = left + (right - left) * float(row["train_coverage"]) / xmax
        ty = bottom - (bottom - top) * float(row["train_confidence"]) / ymax
        vx = left + (right - left) * float(row["test_coverage"]) / xmax
        vy = bottom - (bottom - top) * float(row["test_confidence"]) / ymax
        draw.line((tx, ty, vx, vy), fill=color, width=3)
        draw.ellipse((tx - 8, ty - 8, tx + 8, ty + 8), fill=color, outline="white", width=2)
        draw.polygon([(vx, vy - 10), (vx - 10, vy + 9), (vx + 10, vy + 9)], fill=color)
    text(draw, (260, 172), "● Train", 20, BLUE)
    text(draw, (420, 172), "▲ Test", 20, BLUE)
    x = 730
    for index, color in enumerate(TARGET_COLORS, 1):
        draw.rectangle((x, 164, x + 24, 184), fill=color)
        text(draw, (x + 34, 174), f"T{index}", 18, MUTED, "lm")
        x += 145
    save(image, "fig11_pareto_train_test")


def sensitivity():
    data = rows("actionable-parameter-sensitivity.csv")
    lookup = {(float(row["minimum_lead_hours"]), float(row["horizon_hours"]), int(row["minimum_hits"])): int(row["frontier_rules"]) for row in data}
    leads, horizons, hits = [0.0, 1.0, 2.0], [12.0, 24.0, 48.0], [3, 5, 10, 20]
    image, draw = canvas("Parameter sensitivity of the Pareto-frontier size", "Cell value: number of frontier rules for the most frequent purchase target")
    palette = ["#edf6f9", "#c8e6ef", "#8bc9dc", "#45a4c4", "#187ca5"]
    for panel, lead in enumerate(leads):
        left = 30 + panel * 585
        top, cell_w, cell_h = 305, 100, 145
        text(draw, (left + 310, 195), f"Minimum lead: {lead:g} h", 25, INK, "mm", True)
        for col, hit in enumerate(hits):
            text(draw, (left + 110 + col * cell_w + cell_w / 2, top - 18), hit, 18, MUTED, "mb")
        text(draw, (left + 310, top - 65), "Minimum actionable hits", 18, MUTED, "mm")
        for row_index, horizon in enumerate(horizons):
            text(draw, (left + 100, top + row_index * cell_h + cell_h / 2), f"{horizon:g} h", 18, MUTED, "rm")
            for col, hit in enumerate(hits):
                value = lookup[lead, horizon, hit]
                shade = palette[min(4, value // 3)]
                x0 = left + 110 + col * cell_w
                y0 = top + row_index * cell_h
                draw.rectangle((x0, y0, x0 + cell_w - 5, y0 + cell_h - 5), fill=shade, outline="white", width=3)
                text(draw, (x0 + (cell_w - 5) / 2, y0 + (cell_h - 5) / 2), value, 30, "white" if value >= 9 else INK, "mm", True)
    text(draw, (35, top - 18), "Horizon", 17, MUTED, "lb")
    draw.rounded_rectangle((670, 810, 1130, 890), radius=16, fill="#e9f5ee", outline=GREEN, width=2)
    text(draw, (900, 850), "Final setting: 1–24 h, minimum 10 hits", 22, GREEN, "mm", True)
    save(image, "fig12_parameter_sensitivity")


def scaling():
    data = rows("actionable-scale-summary.csv")
    users = [int(row["users"]) for row in data]
    image, draw = canvas("Scalability: search operations fall, runtime stays similar", "Median of three alternating runs at each user count")
    panels = [
        ((110, 250, 850, 850), "Expansion calls", 100, [0, 20, 40, 60, 80, 100], "baseline_expansions", "pareto_expansions"),
        ((1010, 250, 1750, 850), "Runtime (seconds)", .6, [0, .1, .2, .3, .4, .5, .6], "baseline_seconds", "pareto_seconds"),
    ]
    for box, title, ymax, ticks, base_key, pareto_key in panels:
        left, top, right, bottom = box
        text(draw, ((left + right) / 2, 205), title, 25, INK, "mm", True)
        centers, y = axes(draw, box, [f"{u//1000}k" for u in users], ymax, ticks)
        for key, color in [(base_key, "#94a3b8"), (pareto_key, BLUE)]:
            points = [(center, y(float(row[key]))) for center, row in zip(centers, data)]
            draw.line(points, fill=color, width=5)
            for x, yy in points:
                draw.ellipse((x - 8, yy - 8, x + 8, yy + 8), fill=color, outline="white", width=2)
        text(draw, ((left + right) / 2, 925), "Users", 20, MUTED, "mm")
    draw.rectangle((650, 150, 680, 170), fill="#94a3b8")
    text(draw, (695, 160), "Fixed-consequent baseline", 19, MUTED, "lm")
    draw.rectangle((970, 150, 1000, 170), fill=BLUE)
    text(draw, (1015, 160), "Actionable Pareto", 19, MUTED, "lm")
    save(image, "fig13_actionable_scaling")


if __name__ == "__main__":
    ablation()
    independent_test()
    pareto_shift()
    sensitivity()
    scaling()
    print("generated figures 9–13 as PNG and PDF")

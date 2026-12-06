"""Slice 12: leadership dashboard mock-up (inline SVG, synthetic sample data) and AI pipelines overview."""
import re

from otd.dashboard import (SAMPLE_ACCOUNT_ACTIVITY, SAMPLE_FACULTY_ACTIVITY, SAMPLE_OPPORTUNITIES, SAMPLE_SCATTER,
                           bar_chart_svg, faculty_totals, sample_dashboard, scatter_svg)
from otd.pipelines import PIPELINES, STATUSES


def widths(svg):
    return [float(w) for w in re.findall(r'<rect class="bar"[^>]*? width="([0-9.]+)"', svg)]


# ---- bar chart --------------------------------------------------------------------------------
def test_bar_chart_is_an_accessible_svg_with_one_bar_per_item():
    svg = str(bar_chart_svg("Opportunities by faculty", [("A", 10), ("B", 5), ("C", 0)]))
    assert svg.startswith("<svg") and 'role="img"' in svg and 'aria-label="Opportunities by faculty"' in svg
    assert "<title>Opportunities by faculty</title>" in svg and "viewBox" in svg
    assert svg.count('<rect class="bar"') == 3 and ">10<" in svg and ">5<" in svg


def test_bar_widths_are_proportional_and_zero_is_allowed():
    a, b, c = widths(str(bar_chart_svg("t", [("A", 10), ("B", 5), ("C", 0)])))
    assert a > b > c == 0 and abs(b - a / 2) < 1


def test_bad_values_are_treated_as_zero_and_never_crash():
    svg = str(bar_chart_svg("t", [("A", -4), ("B", "x"), ("C", None), ("D", 3.0)]))
    assert widths(svg)[:3] == [0, 0, 0] and widths(svg)[3] > 0


def test_empty_data_says_so_instead_of_drawing_nothing():
    svg = str(bar_chart_svg("t", []))
    assert "No data" in svg and "<rect" not in svg


def test_all_zero_data_does_not_divide_by_zero():
    assert widths(str(bar_chart_svg("t", [("A", 0), ("B", 0)]))) == [0, 0]


def test_hostile_labels_and_titles_are_escaped():
    svg = str(bar_chart_svg('<img onerror=x>', [("<script>alert(1)</script>", 3)]))
    assert "<script" not in svg and "<img" not in svg and "&lt;script&gt;" in svg and "&lt;img" in svg


def test_long_labels_are_shortened():
    svg = str(bar_chart_svg("t", [("X" * 200, 1)]))
    assert "X" * 60 not in svg and "…" in svg


def test_chart_height_grows_with_the_number_of_bars():
    def height(n):
        return int(re.search(r'viewBox="0 0 \d+ (\d+)"', str(bar_chart_svg("t", [("A", 1)] * n))).group(1))
    assert height(10) > height(2)


# ---- scatter ----------------------------------------------------------------------------------
POINTS = [(3, 2, "2099-ENGR-0001"), (10, 5, "2099-ENGR-0002")]


def test_scatter_has_one_dot_per_point_with_an_accessible_description():
    svg = str(scatter_svg("Idle time vs deliverables", POINTS, "Days idle", "Deliverables"))
    assert svg.startswith("<svg") and 'role="img"' in svg and svg.count('<circle class="dot"') == 2
    assert "2099-ENGR-0001: 3 days idle, 2 deliverables" in svg and "Days idle" in svg and "Deliverables" in svg


def test_scatter_positions_follow_the_values():
    svg = str(scatter_svg("t", POINTS, "x", "y"))
    cx = [float(v) for v in re.findall(r'<circle class="dot" cx="([0-9.]+)"', svg)]
    cy = [float(v) for v in re.findall(r'<circle class="dot" cx="[0-9.]+" cy="([0-9.]+)"', svg)]
    assert cx[0] < cx[1] and cy[0] > cy[1]  # larger x is further right, larger y is higher (smaller SVG y)


def test_scatter_escapes_and_handles_empty_and_bad_points():
    svg = str(scatter_svg("t", [(1, 1, "<script>x</script>"), ("a", None, "bad")], "x", "y"))
    assert "<script" not in svg and "&lt;script&gt;" in svg and svg.count("<circle") == 1
    assert "No data" in str(scatter_svg("t", [], "x", "y"))


# ---- sample data ------------------------------------------------------------------------------
def test_sample_data_is_non_empty_numeric_and_sorted():
    for data in (SAMPLE_OPPORTUNITIES, SAMPLE_ACCOUNT_ACTIVITY):
        assert len(data) >= 5 and all(isinstance(n, int) and n >= 0 for _, n in data)
        assert [n for _, n in data] == sorted((n for _, n in data), reverse=True)
    assert len(SAMPLE_SCATTER) >= 15
    assert all(isinstance(x, int) and isinstance(y, int) and x >= 0 and y >= 0 for x, y, _ in SAMPLE_SCATTER)


def test_sample_faculties_agree_across_the_charts_and_the_table():
    names = [f for f, _ in SAMPLE_OPPORTUNITIES]
    assert len(set(names)) == len(names)
    assert set(names) == {row["faculty"] for row in SAMPLE_FACULTY_ACTIVITY}


def test_faculty_totals_sum_every_column():
    totals = faculty_totals(SAMPLE_FACULTY_ACTIVITY)
    for key in ("new_concepts", "outreach", "approved", "negotiations"):
        assert totals[key] == sum(row[key] for row in SAMPLE_FACULTY_ACTIVITY)


def test_sample_dashboard_builds_three_charts_and_is_deterministic():
    one, two = sample_dashboard(), sample_dashboard()
    assert one == two and set(one["charts"]) == {"opportunities", "accounts", "scatter"}
    assert all(str(svg).startswith("<svg") for svg in one["charts"].values())
    assert one["faculty_rows"] and one["faculty_totals"]["new_concepts"] > 0


# ---- pipelines overview -----------------------------------------------------------------------
def test_the_five_report_pipelines_are_listed_in_order_with_their_report_names():
    assert [(p["number"], p["name"]) for p in PIPELINES] == [
        (1, "Document Intelligence"), (2, "Knowledge Intelligence"), (3, "Data Intelligence"),
        (4, "Decision Intelligence"), (6, "Case & Workflow Intelligence")]


def test_statuses_are_honest_and_from_a_fixed_vocabulary():
    assert set(STATUSES) == {"partial", "mock-up", "designed"}
    assert {p["number"]: p["status"] for p in PIPELINES} == {1: "partial", 2: "designed", 3: "mock-up",
                                                              4: "partial", 6: "partial"}


def test_every_pipeline_states_what_is_built_and_what_is_not():
    for p in PIPELINES:
        assert p["purpose"] and p["built"] and p["not_built"], p["number"]
        assert all(isinstance(item, str) and item for item in p["built"] + p["not_built"])
        assert all(re.match(r"^(FR|NFR|IS)-", r) for r in p["requirements"]), p["number"]

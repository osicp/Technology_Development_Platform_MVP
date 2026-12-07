"""Slice 12: leadership dashboard mock-up (inline SVG, synthetic sample data) and AI pipelines overview."""
import re

from otd.dashboard import (SAMPLE_ACCOUNT_ACTIVITY, SAMPLE_FACULTY_ACTIVITY, SAMPLE_INPUT_OUTPUT, SAMPLE_OPPORTUNITIES,
                           SAMPLE_REVENUE_VS_COSTS, bar_chart_svg, faculty_totals, sample_dashboard, scatter_svg)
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
POINTS = [(3, 2, "Tech A", "Engineering"), (10, 5, "Tech B", "Science")]
SERIES = ["Engineering", "Science", "Medicine"]


def dots(svg):
    return re.findall(r'<circle class="dot" cx="([0-9.]+)" cy="([0-9.]+)" r="\d+" data-series="(\d)"', svg)


def test_scatter_has_one_dot_per_point_with_an_accessible_description():
    svg = str(scatter_svg("Revenue vs costs", POINTS, "Legal costs ($K)", "Gross revenue ($K)", SERIES))
    assert svg.startswith("<svg") and 'role="img"' in svg and svg.count('<circle class="dot"') == 2
    assert "Tech A (Engineering): Legal costs ($K) 3, Gross revenue ($K) 2" in svg
    assert "Legal costs ($K)" in svg and "Gross revenue ($K)" in svg


def test_scatter_positions_follow_the_values():
    cx, cy, _ = zip(*dots(str(scatter_svg("t", POINTS, "x", "y", SERIES))))
    assert float(cx[0]) < float(cx[1]) and float(cy[0]) > float(cy[1])  # larger y is higher (smaller SVG y)


def test_scatter_gives_each_series_its_own_color_index_and_a_legend():
    svg = str(scatter_svg("t", POINTS, "x", "y", SERIES))
    assert [d[2] for d in dots(svg)] == ["0", "1"]
    assert svg.count('<rect class="swatch"') == 3
    for name in SERIES:
        assert f">{name}</text>" in svg
    assert 'class="swatch" x=' in svg and 'data-series="2"' in svg


def test_scatter_points_without_a_known_series_use_the_neutral_color():
    svg = str(scatter_svg("t", [(1, 1, "a"), (2, 2, "b", "Unlisted")], "x", "y", SERIES))
    assert [d[2] for d in dots(svg)] == ["7", "7"]
    assert svg.count('<rect class="swatch"') == 3


def test_scatter_escapes_and_handles_empty_and_bad_points():
    svg = str(scatter_svg("t", [(1, 1, "<script>x</script>", "<b>s</b>"), ("a", None, "bad")], "x", "y", ["<b>s</b>"]))
    assert "<script" not in svg and "<b>" not in svg and "&lt;script&gt;" in svg and svg.count("<circle") == 1
    assert "No data" in str(scatter_svg("t", [], "x", "y"))


def test_bars_get_a_distinct_color_per_category_and_follow_a_shared_series_order():
    svg = str(bar_chart_svg("t", [("B", 1), ("A", 2), ("C", 3)]))
    assert re.findall(r'<rect class="bar"[^>]*data-series="(\d)"', svg) == ["0", "1", "2"]
    svg = str(bar_chart_svg("t", [("B", 1), ("A", 2), ("C", 3)], series=["A", "B", "C"]))
    assert re.findall(r'<rect class="bar"[^>]*data-series="(\d)"', svg) == ["1", "0", "2"]


def test_a_category_past_the_palette_uses_the_neutral_color():
    items = [(f"c{i}", 1) for i in range(10)]
    assert re.findall(r'<rect class="bar"[^>]*data-series="(\d)"', str(bar_chart_svg("t", items)))[-1] == "7"


# ---- sample data ------------------------------------------------------------------------------
def test_sample_data_is_non_empty_numeric_and_sorted():
    for data in (SAMPLE_OPPORTUNITIES, SAMPLE_ACCOUNT_ACTIVITY):
        assert len(data) >= 5 and all(isinstance(n, int) and n >= 0 for _, n in data)
        assert [n for _, n in data] == sorted((n for _, n in data), reverse=True)


def test_sample_scatter_data_is_numeric_deterministic_and_uses_the_shared_faculty_names():
    faculties = [f for f, _ in SAMPLE_OPPORTUNITIES]
    assert len(SAMPLE_REVENUE_VS_COSTS) >= 15
    for x, y, label, faculty in SAMPLE_REVENUE_VS_COSTS + SAMPLE_INPUT_OUTPUT:
        assert isinstance(x, int) and isinstance(y, int) and x >= 0 and y >= 0 and label and faculty in faculties
    assert {f for *_, f in SAMPLE_REVENUE_VS_COSTS} == set(faculties)
    assert [f for *_, f in SAMPLE_INPUT_OUTPUT] == faculties  # one point per faculty, same order as the bar chart


def test_sample_faculties_agree_across_the_charts_and_the_table():
    names = [f for f, _ in SAMPLE_OPPORTUNITIES]
    assert len(set(names)) == len(names)
    assert set(names) == {row["faculty"] for row in SAMPLE_FACULTY_ACTIVITY}


def test_faculty_totals_sum_every_column():
    totals = faculty_totals(SAMPLE_FACULTY_ACTIVITY)
    for key in ("new_concepts", "outreach", "approved", "negotiations"):
        assert totals[key] == sum(row[key] for row in SAMPLE_FACULTY_ACTIVITY)


def test_sample_dashboard_builds_four_charts_and_is_deterministic():
    one, two = sample_dashboard(), sample_dashboard()
    assert one == two and set(one["charts"]) == {"opportunities", "accounts", "revenue_costs", "input_output"}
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

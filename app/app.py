from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.dashboard import (  # noqa: E402
    KPI_CHECK_NAMES,
    KPI_NAMES,
    break_even_orders,
    control_city_scenario,
    duckdb_kpis,
    filter_orders,
    load_dashboard_data,
    margin_waterfall_values,
    make_kpi_checks,
    pandas_kpis,
    sql_answer_kpis,
)


st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

COLORS = {
    "background": "#0B1220",
    "panel": "#111C2E",
    "accent": "#2DD4BF",
    "profit": "#22C55E",
    "loss": "#EF4444",
    "text": "#E5E7EB",
    "muted": "#94A3B8",
}

st.markdown(
    f"""
    <style>
    .stApp {{ background: {COLORS['background']}; color: {COLORS['text']}; }}
    [data-testid="stSidebar"] {{ background: {COLORS['panel']}; }}
    .dashboard-kpi {{
        background: {COLORS['panel']};
        border: 1px solid #26344A;
        border-radius: 0.7rem;
        padding: 0.9rem 1rem;
        min-height: 7rem;
    }}
    .dashboard-kpi-label {{ color: {COLORS['muted']}; font-size: 0.85rem; }}
    .dashboard-kpi-value {{ font-size: 1.45rem; font-weight: 650; margin-top: 0.35rem; }}
    .dashboard-kpi-note {{ color: {COLORS['muted']}; font-size: 0.72rem; margin-top: 0.3rem; }}
    </style>
    """,
    unsafe_allow_html=True,
)


def indian_grouping(value: float, decimals: int = 2) -> str:
    numeric = float(value)
    sign = "-" if numeric < 0 else ""
    number = f"{abs(numeric):.{decimals}f}"
    whole, separator, fraction = number.partition(".")
    if len(whole) > 3:
        final_group = whole[-3:]
        prefix = whole[:-3]
        groups = []
        while prefix:
            groups.insert(0, prefix[-2:])
            prefix = prefix[:-2]
        whole = ",".join(groups + [final_group])
    return sign + whole + (separator + fraction if separator else "")


def inr(value: float) -> str:
    return f"₹{indian_grouping(value)}"


def signed_inr(value: float) -> str:
    sign = "+" if value >= 0 else "-"
    return f"{sign}₹{indian_grouping(abs(value))}"


def display_kpi_value(name: str, value: float) -> str:
    if not np.isfinite(value):
        return "—"
    if name == "Orders":
        return indian_grouping(value, decimals=0)
    if name in ("GMV", "Net GMV", "AOV"):
        return inr(value)
    if name == "Margin per order":
        return signed_inr(value)
    return f"{value:,.2f}%"


def display_check_value(name: str, value: float) -> str:
    return display_kpi_value(name, value)


def formatted_checks(checks: pd.DataFrame, reference_column: str) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "KPI": checks["KPI"],
            "Dashboard (pandas)": [
                display_check_value(name, value)
                for name, value in zip(
                    checks["KPI"], checks["Dashboard (pandas)"]
                )
            ],
            reference_column: [
                display_check_value(name, value)
                for name, value in zip(checks["KPI"], checks[reference_column])
            ],
            "Match": checks["Match"],
        }
    )


def signed_color(value: float) -> str:
    return COLORS["profit"] if value >= 0 else COLORS["loss"]


def chart_layout(fig: go.Figure, title: str, y_title: str | None = None) -> go.Figure:
    fig.update_layout(
        title=title,
        template="plotly_dark",
        paper_bgcolor=COLORS["background"],
        plot_bgcolor=COLORS["background"],
        font={"color": COLORS["text"], "size": 12},
        margin={"l": 45, "r": 25, "t": 65, "b": 45},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
    )
    if y_title:
        fig.update_yaxes(title_text=y_title)
    return fig


def render_kpi_card(
    column,
    label: str,
    value: str,
    note: str,
    color: str = COLORS["text"],
) -> None:
    column.markdown(
        f"""
        <div class="dashboard-kpi">
          <div class="dashboard-kpi-label">{label}</div>
          <div class="dashboard-kpi-value" style="color:{color}">{value}</div>
          <div class="dashboard-kpi-note">{note}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner="Rebuilding the cleaned data and analysis from data/raw…")
def cached_dashboard_data():
    return load_dashboard_data()


def sidebar_multiselect(label: str, options: list[str], key: str) -> list[str]:
    if key not in st.session_state:
        st.session_state[key] = options
    return st.sidebar.multiselect(label, options, key=key)


data = cached_dashboard_data()
orders = data.orders
city_options = sorted(orders["city"].dropna().unique().tolist())
hour_options = ["00-04", "04-12", "12-17", "17-22", "22-24"]
week_options = sorted(orders["week_start"].astype(str).unique().tolist())
group_options = sorted(orders["experiment_group"].dropna().unique().tolist())
period_options = ["Since launch", "All 16 weeks"]

st.sidebar.title("Filters")
if st.sidebar.button("Reset filters", key="reset_filters", width="stretch"):
    st.session_state["filter_period"] = "Since launch"
    st.session_state["filter_city"] = city_options
    st.session_state["filter_hour_band"] = hour_options
    st.session_state["filter_week"] = week_options
    st.session_state["filter_experiment_group"] = group_options
    st.rerun()

selected_period = st.sidebar.selectbox(
    "Period",
    period_options,
    index=0,
    key="filter_period",
)
selected_cities = sidebar_multiselect("City", city_options, "filter_city")
selected_hours = sidebar_multiselect(
    "Hour band", hour_options, "filter_hour_band"
)
selected_weeks = sidebar_multiselect("Week", week_options, "filter_week")
selected_groups = sidebar_multiselect(
    "Experiment group", group_options, "filter_experiment_group"
)
st.sidebar.caption("Clear a selection to inspect an empty or narrower result.")

filtered_orders = filter_orders(
    orders,
    selected_cities,
    selected_hours,
    selected_weeks,
    selected_groups,
    selected_period,
)
pandas_values = pandas_kpis(filtered_orders)
duckdb_values = duckdb_kpis(filtered_orders)
current_checks = make_kpi_checks(pandas_values, duckdb_values, "Filtered DuckDB")
baseline_orders = filter_orders(
    orders,
    city_options,
    hour_options,
    week_options,
    group_options,
    "Since launch",
)
baseline_values = pandas_kpis(baseline_orders)
answer_values = sql_answer_kpis(data.sql_answers)
baseline_checks = make_kpi_checks(baseline_values, answer_values, "Stage 4 SQL answer")

st.title("Zippto Night Owl")
st.caption(f"Period: {selected_period}. KPIs and order-based charts use this period and the selected sidebar filters.")
night_scope = filtered_orders.loc[filtered_orders["is_night"]]
if night_scope.empty:
    st.info("No night orders match the current filters.")
else:
    current_margin = float(night_scope["margin_before_refunds"].mean())
    verdict_color = signed_color(current_margin)
    verdict_word = "profitable" if current_margin >= 0 else "loss-making"
    st.markdown(
        f"Night orders are **{verdict_word}** under the cost-sheet calculation: "
        f"<span style='color:{verdict_color}'>{signed_inr(current_margin)} per order</span> "
        "after night-store cost, before refunds.",
        unsafe_allow_html=True,
    )

if filtered_orders.empty:
    st.info("No rows match the selected filters. Use Reset filters to restore all data.")

kpi_notes = {
    "Orders": f"Cleaned delivered orders; {selected_period}",
    "GMV": "Gross GMV; net shown below",
    "AOV": "Gross GMV ÷ selected orders",
    "Margin per order": f"Main cost-sheet result; {selected_period}",
    "Repeat rate": f"Night customers with 2+ orders; {selected_period}",
    "On-time %": f"Delivered ≤ promised; {selected_period}",
}
kpi_columns = st.columns(6)
for column, name in zip(kpi_columns, KPI_NAMES):
    value = pandas_values[name]
    color = signed_color(value) if name == "Margin per order" and np.isfinite(value) else COLORS["text"]
    render_kpi_card(
        column,
        name,
        display_kpi_value(name, value),
        kpi_notes[name],
        color,
    )
st.caption(
    f"Net GMV (gross GMV less linked refunds; {selected_period}): "
    f"{inr(pandas_values['Net GMV'])}"
    if np.isfinite(pandas_values["Net GMV"])
    else f"Net GMV (gross GMV less linked refunds; {selected_period}): —"
)

overview_tab, economics_tab, experiment_tab, drilldown_tab, quality_tab = st.tabs(
    ["Overview", "Unit Economics", "Experiment", "Drill-down", "Data Quality"]
)

with overview_tab:
    st.subheader("Weekly orders and GMV")
    if filtered_orders.empty:
        st.info("No weekly data to chart for the current filters.")
    else:
        weekly = (
            filtered_orders.groupby("week_start", as_index=False)
            .agg(orders=("order_id", "size"), gmv=("gmv", "sum"))
            .sort_values("week_start")
        )
        fig = make_subplots(
            rows=2,
            cols=1,
            shared_xaxes=True,
            vertical_spacing=0.16,
            subplot_titles=("Delivered orders", "Gross GMV"),
        )
        fig.add_trace(
            go.Scatter(
                x=weekly["week_start"],
                y=weekly["orders"],
                name="Orders",
                mode="lines+markers",
                line={"color": COLORS["accent"]},
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=weekly["week_start"],
                y=weekly["gmv"],
                name="GMV",
                mode="lines+markers",
                line={"color": "#60A5FA"},
            ),
            row=2,
            col=1,
        )
        fig.add_vline(
            x=pd.Timestamp("2026-09-28"),
            line_dash="dash",
            line_color=COLORS["accent"],
            annotation_text="Launch",
        )
        fig.update_yaxes(title_text="Orders", row=1, col=1)
        fig.update_yaxes(title_text="GMV (₹)", row=2, col=1)
        chart_layout(fig, "Weekly delivered orders and gross GMV")
        st.plotly_chart(fig, width="stretch")
        st.caption("Weeks start Monday. The dashed line marks the 28 September 2026 launch.")

    left, right = st.columns(2)
    with left:
        st.subheader("Night vs day orders")
        if filtered_orders.empty:
            st.info("No orders match the current filters.")
        else:
            comparison = (
                filtered_orders.assign(period=np.where(filtered_orders["is_night"], "Night", "Day"))
                .groupby("period", as_index=False)
                .size()
                .rename(columns={"size": "orders"})
            )
            fig = go.Figure(
                go.Bar(
                    x=comparison["period"],
                    y=comparison["orders"],
                    marker_color=[COLORS["accent"], "#60A5FA"],
                    text=[indian_grouping(value, 0) for value in comparison["orders"]],
                    textposition="outside",
                )
            )
            chart_layout(fig, f"Delivered orders — {selected_period}", "Orders")
            st.plotly_chart(fig, width="stretch")
        st.caption("Counts use the cleaned delivered-order table and current sidebar filters.")

    with right:
        st.subheader("Night vs day margin")
        period_margin = (
            filtered_orders.assign(period=np.where(filtered_orders["is_night"], "Night", "Day"))
            .groupby("period")["margin_before_refunds"]
            .mean()
            .reindex(["Night", "Day"])
        )
        if period_margin.isna().all():
            st.info("No margin data to compare for the current filters.")
        else:
            values = period_margin.dropna()
            fig = go.Figure(
                go.Bar(
                    x=values.index,
                    y=values.values,
                    marker_color=[signed_color(value) for value in values.values],
                    text=[signed_inr(value) for value in values.values],
                    textposition="inside",
                )
            )
            fig.add_hline(y=0, line_color=COLORS["muted"])
            chart_layout(fig, f"Average contribution margin per order — {selected_period}", "Margin per order (₹)")
            st.plotly_chart(fig, width="stretch")
        st.caption("Main cost-sheet margin for matching delivered orders; refunds are not deducted.")

    with st.expander("KPI validation details"):
        st.markdown("Selected period and sidebar filters: pandas vs independent DuckDB")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "KPI": name,
                        "Value": display_kpi_value(name, pandas_values[name]),
                        "Pandas vs DuckDB": current_checks.loc[
                            current_checks["KPI"].eq(name), "Match"
                        ].iloc[0],
                    }
                    for name in KPI_CHECK_NAMES
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        st.markdown("Unfiltered since-launch dashboard values vs Stage 4 SQL answers")
        st.dataframe(
            formatted_checks(baseline_checks, "Stage 4 SQL answer"),
            hide_index=True,
            width="stretch",
        )

with economics_tab:
    st.subheader("Night unit economics")
    night_orders = filtered_orders.loc[filtered_orders["is_night"]]
    unit_columns = st.columns(4)
    if night_orders.empty:
        for column, label in zip(
            unit_columns,
            [
                "Margin before store cost",
                "Store cost per order",
                "Break-even orders / store-night",
                "Night orders in view",
            ],
        ):
            render_kpi_card(column, label, "—", "No matching night orders")
        st.info("Choose at least one night hour band with matching orders.")
    else:
        pre_store_margin = float(night_orders["core_margin"].mean())
        allocated_store_cost = float(night_orders["night_store_cost_share"].sum())
        store_cost_per_order = allocated_store_cost / len(night_orders)
        store_night_cost = float(
            data.economics.cost_sheet["night_store_cost_per_store_per_night_inr"]
        )
        break_even = break_even_orders(pre_store_margin, store_night_cost)
        render_kpi_card(
            unit_columns[0],
            "Margin before store cost",
            signed_inr(pre_store_margin),
            "Per selected night order; before refunds",
            signed_color(pre_store_margin),
        )
        render_kpi_card(
            unit_columns[1],
            "Store cost per order",
            inr(store_cost_per_order),
            "Selected orders' allocated fixed cost",
        )
        render_kpi_card(
            unit_columns[2],
            "Break-even orders / store-night",
            str(break_even) if break_even is not None else "Not attainable",
            f"₹{indian_grouping(store_night_cost)} per store-night ÷ pre-store margin",
        )
        render_kpi_card(
            unit_columns[3],
            "Night orders in view",
            indian_grouping(len(night_orders), 0),
            "Since launch; selected filters",
        )

        st.caption(
            "Break-even uses the selected night orders' average contribution before fixed "
            f"store cost. Store cost per order uses the selected orders' allocated shares; "
            f"period: {selected_period}."
        )

    st.subheader("Contribution margin waterfall")
    if filtered_orders.empty:
        st.info("No orders match the current filters.")
    else:
        waterfall = margin_waterfall_values(
            filtered_orders,
            data.economics.cost_sheet,
        )
        steps = list(waterfall)
        values = list(waterfall.values())
        measures = ["relative"] * (len(values) - 1) + ["total"]
        fig = go.Figure(
            go.Waterfall(
                x=steps,
                y=values,
                measure=measures,
                connector={"line": {"color": "#64748B"}},
                increasing={"marker": {"color": COLORS["profit"]}},
                decreasing={"marker": {"color": COLORS["loss"]}},
                totals={"marker": {"color": COLORS["accent"]}},
                text=[signed_inr(value) for value in values],
                textposition="outside",
            )
        )
        chart_layout(fig, f"From GMV to contribution margin — {selected_period}", "₹")
        st.plotly_chart(fig, width="stretch")
        st.caption(
            "Uses the supplied margin rate, delivery fees, rider, packaging and allocated "
            f"store costs for {selected_period} and the selected sidebar filters."
        )

    st.subheader("Margin by hour band and city")
    left, right = st.columns(2)
    for column, dimension, title in (
        (left, "hour_band", "Margin by hour band"),
        (right, "city", "Margin by city"),
    ):
        with column:
            grouped = filtered_orders.groupby(dimension)["margin_before_refunds"].mean()
            if grouped.empty:
                st.info(f"No {dimension.replace('_', ' ')} margin data.")
            else:
                grouped = grouped.sort_index()
                fig = go.Figure(
                    go.Bar(
                        x=grouped.index.astype(str),
                        y=grouped.values,
                        marker_color=[signed_color(value) for value in grouped.values],
                        text=[signed_inr(value) for value in grouped.values],
                        textposition="inside",
                    )
                )
                fig.add_hline(y=0, line_color=COLORS["muted"])
                chart_layout(fig, f"{title} — {selected_period}", "Average margin per order (₹)")
                st.plotly_chart(fig, width="stretch")
            st.caption("Signed values are green for profit and red for loss.")

    st.subheader("Estimated city night margin if everyone behaved like control")
    if "control" not in selected_groups:
        st.info("Select the control experiment group to calculate this estimate.")
    elif filtered_orders.empty or not filtered_orders["is_night"].any():
        st.info("No night orders match the current period and sidebar filters.")
    else:
        scenario_users = data.assigned_users.loc[
            data.assigned_users["city"].isin(selected_cities)
            & data.assigned_users["experiment_group"].isin(selected_groups)
        ]
        scenario_store_nights = data.economics.store_nights.loc[
            data.economics.store_nights["city"].isin(selected_cities)
            & data.economics.store_nights["week_start"].astype(str).isin(selected_weeks)
        ]
        scenario = control_city_scenario(
            filtered_orders,
            scenario_users,
            scenario_store_nights,
        )
        estimate_fig = go.Figure(
            go.Bar(
                x=scenario["city"],
                y=scenario["estimated_night_margin"],
                marker_color=[
                    signed_color(value) for value in scenario["estimated_night_margin"]
                ],
                text=[
                    signed_inr(value) for value in scenario["estimated_night_margin"]
                ],
                textposition="inside",
                customdata=np.column_stack(
                    [
                        scenario["estimated_night_orders"],
                        scenario["night_store_cost"],
                        scenario["estimated_night_margin_after_refunds"],
                    ]
                ),
                hovertemplate=(
                    "%{x}<br>Estimated margin: ₹%{y:,.2f}"
                    "<br>Estimated night orders: %{customdata[0]:,.1f}"
                    "<br>Fixed store cost: ₹%{customdata[1]:,.2f}"
                    "<br>Estimated margin after refunds: ₹%{customdata[2]:,.2f}<extra></extra>"
                ),
            )
        )
        estimate_fig.add_hline(y=0, line_color=COLORS["muted"])
        chart_layout(
            estimate_fig,
            f"Estimate: city night margin under control behavior — {selected_period}",
            "Estimated margin (₹)",
        )
        st.plotly_chart(estimate_fig, width="stretch")
        estimate_table = scenario[
            [
                "city",
                "control_users",
                "assigned_users",
                "estimated_night_orders",
                "estimated_margin_before_store_cost",
                "night_store_cost",
                "estimated_night_margin",
                "estimated_night_margin_after_refunds",
            ]
        ].rename(
            columns={
                "city": "Cleaned city",
                "control_users": "Control users observed",
                "assigned_users": "Selected assigned users",
                "estimated_night_orders": "Estimated night orders",
                "estimated_margin_before_store_cost": "Estimated margin before store cost",
                "night_store_cost": "Full fixed store cost",
                "estimated_night_margin": "Estimated night margin",
                "estimated_night_margin_after_refunds": "Estimated margin after refunds",
            }
        )
        st.dataframe(estimate_table, hide_index=True, width="stretch")
        st.caption(
            "Estimate: control-group night orders, core margin and refunds per selected "
            "assigned user are projected to users in the selected city/group cohort. The "
            "full fixed cost for selected store-nights is subtracted; hour-band filters "
            "apply to observed outcomes, not the fixed store cost. This is not measured."
        )

with experiment_tab:
    st.subheader("Total contribution margin per assigned user")
    st.caption(
        "The randomized comparison uses all assigned users, including zero-order users. "
        "It uses the full experiment period and is not narrowed by the sidebar filters, "
        "so the treatment and control groups remain comparable."
    )
    primary_rows = data.experiment.metrics.loc[
        data.experiment.metrics["metric"].isin(
            [
                "Total contribution margin per assigned user, proportional cost, before refunds",
                "Total contribution margin per assigned user, proportional cost, refunds deducted",
            ]
        )
    ]
    margin_table = []
    for row in primary_rows.itertuples(index=False):
        margin_table.append(
            {
                "Measure": "Refunds deducted" if "refunds deducted" in row.metric else "Before refunds",
                "Free delivery": signed_inr(row.free_value),
                "Control": signed_inr(row.control_value),
                "Free − control": signed_inr(row.difference),
                "95% customer-bootstrap CI": (
                    f"[{signed_inr(row.ci_low)}, {signed_inr(row.ci_high)}]"
                ),
                "Permutation p-value": f"{row.p_value:.4g}",
            }
        )
    st.dataframe(pd.DataFrame(margin_table), hide_index=True, width="stretch")

    differences = [
        {
            "measure": "Before refunds",
            "difference": float(primary_rows.iloc[0]["difference"]),
            "low": float(primary_rows.iloc[0]["ci_low"]),
            "high": float(primary_rows.iloc[0]["ci_high"]),
        },
        {
            "measure": "Refunds deducted",
            "difference": float(primary_rows.iloc[1]["difference"]),
            "low": float(primary_rows.iloc[1]["ci_low"]),
            "high": float(primary_rows.iloc[1]["ci_high"]),
        },
    ]
    effect_fig = go.Figure()
    for row in differences:
        effect_fig.add_trace(
            go.Scatter(
                x=[row["difference"]],
                y=[row["measure"]],
                mode="markers",
                marker={"size": 11, "color": signed_color(row["difference"])},
                error_x={
                    "type": "data",
                    "symmetric": False,
                    "array": [row["high"] - row["difference"]],
                    "arrayminus": [row["difference"] - row["low"]],
                    "color": COLORS["text"],
                    "thickness": 1.5,
                    "width": 5,
                },
                name=row["measure"],
                showlegend=False,
            )
        )
    effect_fig.add_vline(x=0, line_dash="dash", line_color=COLORS["muted"])
    chart_layout(
        effect_fig,
        "Free-delivery effect on total margin per assigned user",
    )
    effect_fig.update_xaxes(title_text="Free delivery − control (₹ per user)")
    st.plotly_chart(effect_fig, width="stretch")
    st.caption("Whiskers are 95% customer-bootstrap confidence intervals; zero is no difference.")

    st.subheader("Weekly night-order lift")
    weekly = data.experiment.weekly
    weekly_fig = go.Figure(
        go.Scatter(
            x=pd.to_datetime(weekly["week_start"]),
            y=weekly["lift_pct"],
            mode="lines+markers",
            line={"color": COLORS["accent"]},
            marker={"color": COLORS["accent"]},
            error_y={
                "type": "data",
                "symmetric": False,
                "array": weekly["lift_ci_high_pct"] - weekly["lift_pct"],
                "arrayminus": weekly["lift_pct"] - weekly["lift_ci_low_pct"],
                "color": COLORS["text"],
                "thickness": 1.3,
                "width": 4,
            },
            hovertemplate="%{x|%d %b %Y}<br>Lift: %{y:.1f}%<extra></extra>",
        )
    )
    weekly_fig.add_hline(y=0, line_color=COLORS["muted"], line_dash="dash")
    chart_layout(weekly_fig, "Weekly lift in night orders per assigned user", "Lift vs control (%)")
    weekly_fig.update_xaxes(title_text="Week starting")
    st.plotly_chart(weekly_fig, width="stretch")
    st.caption("Points show (free ÷ control − 1); bars show 95% customer-bootstrap intervals.")

with drilldown_tab:
    st.subheader("City → store → orders")
    if filtered_orders.empty:
        st.info("No orders match the current filters.")
    else:
        drill_city = st.selectbox("City", sorted(filtered_orders["city"].unique()))
        city_orders = filtered_orders.loc[filtered_orders["city"].eq(drill_city)]
        store_options = sorted(city_orders["store_id"].astype(str).unique())
        if not store_options:
            st.info("No stores match this city and the current filters.")
        else:
            drill_store = st.selectbox("Store", store_options)
            detail = city_orders.loc[
                city_orders["store_id"].astype(str).eq(drill_store)
            ].sort_values("created_at_ist")
            display_columns = [
                "order_id",
                "created_at_ist",
                "city",
                "store_id",
                "hour",
                "gmv",
                "refund_amount",
                "margin_before_refunds",
            ]
            st.dataframe(
                detail[display_columns],
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download these orders as CSV",
                detail[display_columns].to_csv(index=False).encode("utf-8"),
                file_name=f"zippto_{drill_city}_{drill_store}_orders.csv",
                mime="text/csv",
            )
            st.caption("Margins use the main cost-sheet calculation; linked refunds remain on their parent order.")

with quality_tab:
    st.subheader("Cleaning counts")
    audit = data.cleaning_audit
    count_rows = [
        {
            "Step": "Raw orders",
            "Rows before": 0,
            "Rows removed": 0,
            "Rows after": audit["raw_rows"],
        },
        {
            "Step": "Deduplicate order IDs",
            "Rows before": audit["raw_rows"],
            "Rows removed": audit["duplicate_rows_removed"],
            "Rows after": audit["rows_after_deduplication"],
        },
        {
            "Step": "Remove test orders",
            "Rows before": audit["rows_after_deduplication"],
            "Rows removed": audit["test_rows_removed"],
            "Rows after": audit["rows_after_test_removal"],
        },
        {
            "Step": "Link and remove refund rows",
            "Rows before": audit["rows_after_test_removal"],
            "Rows removed": audit["refund_rows_linked"],
            "Rows after": audit["rows_after_refund_linking"],
        },
        {
            "Step": "Keep delivered orders",
            "Rows before": audit["rows_after_refund_linking"],
            "Rows removed": audit["non_delivered_rows_removed"],
            "Rows after": audit["final_delivered_rows"],
        },
    ]
    counts = pd.DataFrame(count_rows)
    for column in ("Rows before", "Rows removed", "Rows after"):
        counts[column] = counts[column].map(lambda value: indian_grouping(value, 0))
    st.dataframe(counts, hide_index=True, width="stretch")
    st.caption(
        f"{indian_grouping(audit['legacy_timestamp_rows'], 0)} legacy UTC timestamps "
        "were converted to IST. Raw input files are read-only."
    )

    st.subheader("Unfiltered since-launch KPI match against the Stage 4 SQL answers")
    baseline_display = formatted_checks(baseline_checks, "Stage 4 SQL answer")
    st.dataframe(baseline_display, hide_index=True, width="stretch")
    if baseline_checks["Match"].eq("FAIL").any():
        st.error("At least one of seven unfiltered since-launch measures does not match the SQL answer.")
    else:
        st.success("All seven unfiltered since-launch measures match their SQL-answer definitions.")

    st.subheader("Current filters: pandas vs independent DuckDB calculation")
    current_display = formatted_checks(current_checks, "Filtered DuckDB")
    st.dataframe(current_display, hide_index=True, width="stretch")
    if current_checks["Match"].eq("FAIL").any():
        st.error("At least one of seven current-filter measures does not match DuckDB.")
    else:
        st.success("All seven current-filter measures match the independent DuckDB calculation.")

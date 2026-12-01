"""报销测算结果的 Plotly 图表。"""

from __future__ import annotations

import plotly.graph_objects as go

from medical_insurance.models import CalculationResult
from medical_insurance.ui.formatting import format_fen


def build_cost_breakdown_chart(result: CalculationResult) -> go.Figure:
    """生成与测算结果逐项对账的费用构成环形图。"""

    labels = [
        "基本医保支付",
        "目录外全自费",
        "乙类先自付",
        "起付线",
        "个人比例分担",
        "限额截断",
    ]
    values = [
        result.basic_payment_fen,
        result.full_self_pay_fen,
        result.partial_first_self_pay_fen,
        result.deductible_applied_fen,
        result.coinsurance_fen,
        result.cap_limited_fen,
    ]
    figure = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                customdata=[format_fen(value) for value in values],
                hole=0.55,
                textinfo="label",
                hovertemplate="%{label}<br>%{customdata}<extra></extra>",
                marker={
                    "colors": [
                        "#2E86AB",
                        "#6C757D",
                        "#F4A261",
                        "#E9C46A",
                        "#E76F51",
                        "#8D6E63",
                    ]
                },
            )
        ]
    )
    figure.update_layout(
        title="费用构成（课程演示）",
        margin={"l": 12, "r": 12, "t": 54, "b": 12},
        legend={"orientation": "h", "yanchor": "bottom", "y": -0.18},
        height=420,
    )
    return figure

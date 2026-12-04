"""Componentes compartidos y formato de presentación."""

from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

STYLE = """
<style>
[data-testid="stAppViewContainer"] { color: #172943; }
[data-testid="stHeader"] { background: #f4f7fb; }
[data-testid="stSidebar"] { border-right: 1px solid #d8e2ed; }
[data-testid="stMainBlockContainer"] { max-width: 1450px; padding-top: 2.4rem; padding-bottom: 3rem; }
.masthead { background: #102844; color: #fff; border-radius: 16px; padding: 1.1rem 1.5rem;
    display: flex; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 1.15rem; }
.masthead strong { color: #fff; font-size: 1.15rem; letter-spacing: .01em; }
.masthead span { color: #daebf8; font-size: .82rem; }
[data-testid="stMetric"] { min-height: 106px; }
[data-testid="stMetricValue"] { color: #102844; }
[data-testid="stDataFrame"] { border: 1px solid #e0e8f1; border-radius: 10px; }
@media (max-width: 640px) {
    .masthead { align-items:flex-start; flex-direction:column; gap:.25rem; }
    [data-testid="stMainBlockContainer"] { padding-top: 2.1rem; }
}
</style>
"""
BOGOTA = ZoneInfo("America/Bogota")


def brand():
    st.markdown(STYLE, unsafe_allow_html=True)
    st.markdown(
        '<div class="masthead"><strong>Ferretería Tornillo Andino</strong>'
        '<span>Compras, inventario y cuentas por pagar · Simulación</span></div>',
        unsafe_allow_html=True,
    )


def today():
    return datetime.now(BOGOTA).date()


def cop(cents):
    text = f"{Decimal(cents or 0) / 100:,.2f}"
    return "$ " + text.replace(",", " ").replace(".", ",").replace(" ", ".")


def label_date(value):
    if not value:
        return "Sin dato"
    try:
        if "T" in value:
            return datetime.fromisoformat(value).astimezone(BOGOTA).strftime("%d/%m/%Y %H:%M")
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    except ValueError:
        return value


def table(rows, columns, *, money_fields=(), date_fields=()):
    if not rows:
        st.info("No hay resultados para esta consulta.")
        return
    data = []
    for row in rows:
        values = {}
        for key, label in columns.items():
            value = row.get(key)
            if key in money_fields:
                value = cop(value)
            elif key in date_fields:
                value = label_date(value)
            elif isinstance(value, bool):
                value = "Sí" if value else "No"
            values[label] = value
        data.append(values)
    st.dataframe(pd.DataFrame(data), width="stretch", hide_index=True)


def pager(key, default=25):
    a, b = st.columns(2)
    limit = a.selectbox("Filas por página", (10, 25, 50, 100), index=(10, 25, 50, 100).index(default),
                        key=f"{key}_limite")
    number = b.number_input("Página", min_value=1, max_value=100, step=1, key=f"{key}_pagina")
    return {"limite": limit, "offset": (number - 1) * limit}


def show_error(error):
    st.error(str(error))
    for entry in error.fields:
        if isinstance(entry, dict):
            st.text(f"{entry.get('campo', '')} · {entry.get('detalle', '')}")
    if error.request_id:
        st.caption(f"Referencia de solicitud: {error.request_id}")


def jump(page, message):
    st.session_state["navigation_next"] = page
    st.session_state["flash"] = message
    st.rerun()

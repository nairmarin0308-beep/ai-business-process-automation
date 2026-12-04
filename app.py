"""Portal de compras ficticias de Tornillo Andino."""

import streamlit as st
from pydantic import ValidationError

from src.ui_api import API, APIError
from src.ui_assistant import assistant
from src.ui_common import brand, show_error
from src.ui_documents import documents, upload
from src.ui_views import accounts, audit, catalogs, dashboard, integrations, inventory

ROLES = {"operador": "Operador", "aprobador": "Aprobador", "consulta": "Usuario de consulta"}


def authenticate():
    token = st.session_state.get("api_token")
    if token:
        api = API(token)
        try:
            return api, api.get("/sesion")
        except APIError as error:
            if error.status not in (401, 403):
                raise
            st.session_state.pop("api_token", None)
            st.warning("La sesión ya no tiene acceso. Ingresa nuevamente.")

    st.title("Acceso al portal")
    st.write("Usa el token de tu identidad de FastAPI para abrir tu espacio de trabajo.")
    with st.form("acceso"):
        value = st.text_input("Token de acceso", type="password", max_chars=128)
        enter = st.form_submit_button("Iniciar sesión", type="primary")
    if enter:
        try:
            api = API(value.strip())
            api.get("/sesion")
            st.session_state["api_token"] = value.strip()
            st.rerun()
        except APIError as error:
            show_error(error)
    st.stop()


def main():
    st.set_page_config(page_title="Tornillo Andino | Compras", layout="wide", initial_sidebar_state="expanded")
    brand()
    try:
        api, user = authenticate()
        role = user["rol"]
        pages = {"Panel ejecutivo": dashboard}
        if role == "operador":
            pages["Cargar factura"] = upload
        if role in ("operador", "aprobador"):
            pages.update({"Documentos y revisión": documents, "Proveedores y productos": catalogs})
        pages.update({"Inventario": inventory, "Cuentas por pagar": accounts})
        if role == "aprobador":
            pages["Auditoría"] = audit
        pages["Asistente de consultas"] = assistant
        pages["Integraciones"] = integrations

        st.sidebar.subheader("Espacio de trabajo")
        st.sidebar.text(user["identidad"])
        st.sidebar.caption(ROLES[role])
        if st.sidebar.button("Cerrar sesión"):
            st.session_state.clear()
            st.rerun()
        target = st.session_state.pop("navigation_next", None)
        if target in pages:
            st.session_state["portal_page"] = target
        selected = st.sidebar.radio("Navegación", pages.keys(), key="portal_page")
        notice = st.session_state.pop("flash", None)
        if notice:
            st.success(notice)
        pages[selected](api, user)
    except APIError as error:
        show_error(error)
    except ValidationError as error:
        st.error("Revisa los campos antes de enviar la propuesta.")
        for item in error.errors():
            errors = {
                "missing": "Campo obligatorio.",
                "decimal_parsing": "Escribe un importe decimal con punto.",
                "decimal_max_places": "Usa máximo dos decimales.",
                "date_from_datetime_parsing": "Escribe una fecha válida en formato AAAA-MM-DD.",
                "literal_error": "Selecciona un valor admitido.",
                "string_too_short": "Completa este campo.",
                "too_short": "Agrega por lo menos una línea.",
            }
            field = ".".join(map(str, item["loc"]))
            st.text(f"{field} · {errors.get(item['type'], 'El valor o formato no es válido.')}")


if __name__ == "__main__":
    main()

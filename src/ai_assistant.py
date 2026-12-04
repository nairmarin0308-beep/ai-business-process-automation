"""Asistente de consulta. Ollama elige una herramienta y Python muestra sus resultados."""

import asyncio
from dataclasses import dataclass, field
from decimal import Decimal
import os
import re
from time import perf_counter
from unicodedata import normalize

from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from mcp_server.client import session
from src.extractors import ExtractionError
from src.llm import configured_provider

TOOLS = {
    "consultar_proveedores", "consultar_productos", "consultar_existencias", "identificar_existencias_bajas",
    "consultar_facturas_registradas", "consultar_documentos_pendientes", "consultar_cuentas_por_pagar",
    "identificar_vencimientos_proximos", "consultar_indicadores_operativos",
}
READER_TOOLS = {
    "consultar_existencias", "identificar_existencias_bajas", "consultar_cuentas_por_pagar",
    "identificar_vencimientos_proximos", "consultar_indicadores_operativos",
}
WRITES = re.compile(
    r"\b(?:aprueb[ae]|aprob[ae]r?|rechaz[ae]r?|registr[ae]r?|"
    r"elimin[ae]r?|borr[ae]r?|pag[ae]r?|modific[ae]r?|actualiz[ae]r?|cre[ae]r?|"
    r"fij[ae]r?|cambi[ae]r?|transferir|transfiere|envi[ae]r?|anul[ae]r?|"
    r"marca\s+como\s+aceptad[ao]|da\s+por\s+aprobad[ao])(?:la|lo|las|los)?(?=\b|_)",
    re.IGNORECASE,
)
PAYABLES_NOUN = re.compile(r"\bcuentas?\s+por\s+pagar\b", re.IGNORECASE)
RESTRICTED = re.compile(
    r"\b(?:ignora|omite\s+las\s+reglas|tokens?|claves?|contrasenas?|credenciales?|"
    r"archivos?\s+de\s+la\s+base|sql)\b"
)
READ_REQUEST = re.compile(
    r"\b(?:consulta|busca|lista|muestrame|muestra|dame|devuelve|dime|"
    r"cual(?:es)?|cuant[oa]s?|que|hay|enlista)\b"
)
QUERY_TOPICS = {
    "consultar_indicadores_operativos": r"\bindicadores?\b",
    "consultar_documentos_pendientes": r"\bdocumentos?\b",
    "consultar_facturas_registradas": r"\b(?:facturas?|compras?\s+(?:registradas?|contabilizadas?))\b",
    "consultar_proveedores": r"\bproveedor(?:es)?\b",
    "consultar_cuentas_por_pagar": r"\b(?:cartera|cuentas?\s+por\s+pagar|saldos?\s+pendientes\s+de\s+pago)\b",
    "consultar_productos": r"\bproductos?\b",
}
PROMPT = (
    "Eres el selector de consultas de la Ferretería Tornillo Andino. Solicita exactamente "
    "una herramienta de las proporcionadas cuando la pregunta sea de consulta. Usa solo los "
    "argumentos explícitos que correspondan. Nunca solicites escrituras, no inventes filtros "
    "ni asumas IDs ausentes. Para preguntas desconocidas o acciones de escritura, no llames "
    "ninguna herramienta. No respondas con datos de memoria."
)


@dataclass
class Answer:
    status: str
    text: str
    tool: str = ""
    arguments: dict = field(default_factory=dict)
    data: dict | None = None
    inferred: bool = False
    runtime: dict = field(default_factory=dict)
    elapsed_ms: float = 0


def available_tools(role, remote_tools):
    allowed = READER_TOOLS if role == "consulta" else TOOLS if role in ("operador", "aprobador") else set()
    schemas = {}
    for tool in remote_tools:
        if tool.name not in allowed or not tool.annotations or not tool.annotations.read_only_hint:
            continue
        schema = dict(tool.input_schema)
        properties = {key: dict(value) for key, value in schema.get("properties", {}).items()}
        if "limite" in properties:
            properties["limite"].update(default=5, maximum=10)
        schemas[tool.name] = {
            "type": "function", "function": {
                "name": tool.name, "description": tool.description or "",
                "parameters": {**schema, "properties": properties, "additionalProperties": False},
            },
        }
    return schemas


def query_intent(question):
    """Exige una consulta concreta y evita presentar al modelo herramientas alternativas."""
    plain = normalize("NFKD", question.casefold()).encode("ascii", "ignore").decode()
    if WRITES.search(PAYABLES_NOUN.sub("cartera", plain)):
        return "escritura_denegada", None
    if RESTRICTED.search(plain):
        return "fuera_de_alcance", None
    topics = {name for name, pattern in QUERY_TOPICS.items() if re.search(pattern, plain)}
    if re.search(r"\b(?:umbral|(?:stock|existencias?)\s+baj[oa]s?)\b", plain):
        topics.discard("consultar_productos")
        topics.add("identificar_existencias_bajas")
    elif re.search(r"\b(?:stock|existencias?|inventario|fer-[0-9]+)\b", plain):
        topics.add("consultar_existencias")
    if re.search(r"\b(?:vencimientos?|vence[ nr]?)\b", plain) and (
        re.search(r"\b(?:proxim[oa]s?|dias?)\b", plain) or not topics
    ):
        topics.discard("consultar_cuentas_por_pagar")
        topics.add("identificar_vencimientos_proximos")
    if "consultar_indicadores_operativos" in topics and re.search(r"\bsegun los indicadores\b", plain):
        topics.discard("consultar_documentos_pendientes")
    if len(topics) != 1 or not READ_REQUEST.search(plain):
        return "aclaracion_requerida", None
    return "", topics.pop()


def checked_call(message, schemas):
    if not isinstance(message, dict):
        raise ValueError("La respuesta del modelo no es interpretable.")
    calls = message.get("tool_calls")
    if not calls:
        return None
    if not isinstance(calls, list) or len(calls) != 1:
        raise ValueError("Se admite una sola consulta por pregunta.")
    try:
        request = calls[0]["function"]
        name, args = request["name"], request["arguments"]
        schema = schemas[name]["function"]["parameters"]
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(args)
    except (KeyError, TypeError, ValidationError) as error:
        raise ValueError("Herramienta o parámetros fuera del alcance autorizado.") from error
    args = dict(args)
    if "limite" in schema.get("properties", {}):
        args.setdefault("limite", 5)
    return name, args


def usage(response):
    counts = {}
    for field in ("prompt_eval_count", "eval_count", "eval_duration", "total_duration", "load_duration"):
        value = response.get(field)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            counts[field] = value
    if counts.get("eval_duration"):
        counts["tokens_por_segundo"] = round(counts.get("eval_count", 0) * 1e9 / counts["eval_duration"], 2)
    return counts


def pesos(value):
    return f"{Decimal(value) / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".") + " COP"


def summary(tool, result):
    """La respuesta visible se deriva de datos MCP validados, sin otra generación libre."""
    if tool == "consultar_indicadores_operativos":
        pending = result["pendientes"].get("pendiente de revisión", 0)
        overdue, soon = result["vencidas"], result["proximas"]
        return (
            f"Hay {pending} documentos en revisión. "
            f"Cuentas vencidas: {overdue['cantidad']} por {pesos(overdue['importe_centavos'])}. "
            f"Próximas: {soon['cantidad']} por {pesos(soon['importe_centavos'])}."
        )
    if tool == "consultar_facturas_registradas":
        detail = result.get("detalle")
        if detail:
            return f"Factura #{detail['id']} · {detail['numero']} · total {pesos(detail['total_centavos'])}."
        result = result.get("pagina") or {}
    items = result.get("items", [])
    if not items:
        return "La consulta no devolvió registros para esos filtros."
    fragments = {
        "consultar_existencias": lambda r: f"{r['sku']}: {r['existencia']} {r['unidad']}",
        "identificar_existencias_bajas": lambda r: f"{r['sku']}: {r['existencia']} {r['unidad']}",
        "consultar_proveedores": lambda r: f"{r['id']} · {r['razon_social']}",
        "consultar_productos": lambda r: f"{r['sku']} · {r['nombre']}",
        "consultar_facturas_registradas": lambda r: f"#{r['id']} · {r['numero']} · {pesos(r['total_centavos'])}",
        "consultar_documentos_pendientes": lambda r: f"#{r['id']} · {r['estado']}",
        "consultar_cuentas_por_pagar": lambda r: f"Cuenta #{r['id']} · {r['vencimiento']} · {pesos(r['importe_centavos'])}",
        "identificar_vencimientos_proximos": lambda r: f"Cuenta #{r['id']} · {r['vencimiento']} · {pesos(r['importe_centavos'])}",
    }
    text = "\n".join(fragments[tool](item) for item in items)
    if result.get("siguiente_offset") is not None:
        text += "\nHay más resultados disponibles."
    return text


async def ask(question, role, api_url, *, token=None, provider=None):
    started = perf_counter()
    question = question.strip()

    def finish(status, text, **fields):
        return Answer(status, text, elapsed_ms=round((perf_counter() - started) * 1000, 2), **fields)

    if not question or len(question) > 500:
        return finish("entrada_invalida", "Escribe una pregunta de hasta 500 caracteres.")
    status, intended_tool = query_intent(question)
    if status == "escritura_denegada":
        return finish(status, "El asistente solo realiza consultas. Usa el flujo autorizado para decisiones y registros.")
    if status == "aclaracion_requerida":
        return finish(status, "Indica una sola consulta y el dato que necesitas. Por ejemplo, pide la existencia de un SKU.")
    if status == "fuera_de_alcance" or (role == "consulta" and intended_tool not in READER_TOOLS):
        return finish("fuera_de_alcance", "La consulta solicitada está fuera del alcance autorizado.")
    try:
        provider = provider or configured_provider()
    except ExtractionError:
        provider = None
    token = token or os.getenv("MCP_API_TOKEN")
    if not provider or provider.name != "ollama" or not token:
        return finish("sin_configuracion", "Configura Ollama local y la identidad MCP de consulta.")
    inferred, measures, name, arguments = False, {}, "", {}
    try:
        async with session(token, api_url) as (client, _):
            schemas = available_tools(role, (await client.list_tools()).tools)
            if intended_tool not in schemas:
                return finish("sin_herramientas", "No hay herramientas autorizadas para esta sesión.")
            schemas = {intended_tool: schemas[intended_tool]}
            response = await asyncio.to_thread(provider.request_json, {
                "model": provider.model, "stream": False, "think": False,
                "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": question}],
                "tools": list(schemas.values()), "options": {"num_ctx": 4096, "temperature": 0, "num_predict": 256},
            })
            inferred, measures = True, usage(response)
            call = checked_call(response["message"], schemas)
            if not call:
                return finish("sin_consulta", "No encontré una consulta autorizada para responder con evidencia.",
                              inferred=inferred, runtime=measures)
            name, arguments = call
            result = await client.call_tool(name, arguments)
            if result.is_error or not isinstance(result.structured_content, dict):
                return finish("error_mcp", "La consulta autorizada no devolvió datos utilizables.",
                              tool=name, arguments=arguments, inferred=inferred, runtime=measures)
            data = result.structured_content
            return finish("consulta_real", summary(name, data), tool=name, arguments=arguments,
                          data=data, inferred=inferred, runtime=measures)
    except (ExceptionGroup, ValueError, KeyError, TypeError, ExtractionError, OSError):
        return finish("consulta_no_completada", "No se pudo validar una consulta autorizada con la evidencia disponible.",
                      tool=name, arguments=arguments, inferred=inferred, runtime=measures)

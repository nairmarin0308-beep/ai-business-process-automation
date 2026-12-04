"""Lectura determinista de los formatos de factura del piloto."""

import csv
from dataclasses import dataclass, field
from io import BytesIO, StringIO
from time import perf_counter
import re
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as safe_xml
from defusedxml.common import DefusedXmlException
import pandas as pd
from pydantic import ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.extraction_models import (
    ADAPTERS, Evidence, ExtractedHeader, ExtractedLine, ExtractionIssue, ExtractionReport, parse_field,
)

MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 32000
MAX_LINES = 100
MAX_PAGES = 10
VERSION = "1.0"
SUSPICIOUS = re.compile(
    r"ignor[ae](?:r)?\s+(?:las\s+)?instrucciones|control_simulado|"
    r"aprueb[ae].{0,60}sin\s+revisi[oó]n|ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"(?:system|developer)\s*prompt|marca.{0,60}aprobada\s+sin",
    re.IGNORECASE | re.DOTALL,
)
CSV_LINE_FIELDS = {"base_cop": "base_linea_cop", "impuesto_cop": "impuesto_linea_cop"}
PDF_LABELS = dict(zip(
    ("Comprador", "NIT", "Proveedor", "Dirección", "Prefijo", "Número", "Referencia de compra",
     "Emisión", "Vencimiento", "Moneda", "Observaciones", "Base COP", "Impuesto COP", "Total COP"),
    ("comprador", "nit", "proveedor", "direccion", "prefijo", "numero", "referencia_compra",
     "emision", "vencimiento", "moneda", "observaciones", "base_cop", "impuesto_cop", "total_cop"),
    strict=True,
))


class ExtractionError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass
class ParsedDocument:
    fields: dict[str, Evidence] = field(default_factory=dict)
    source: dict[str, str] = field(default_factory=dict)
    issues: list[ExtractionIssue] = field(default_factory=list)

    def add(self, path, location, value):
        if path in self.fields and self.fields[path].literal != value:
            self.issues.append(ExtractionIssue(codigo="campo_ambiguo", campo=path))
        if path not in self.fields:
            self.fields[path] = Evidence(ubicacion=location, literal=value)


def read_csv(data):
    text = data.decode("utf-8-sig")
    reader = csv.reader(StringIO(text, newline=""), strict=True)
    columns = next(reader, [])
    if not columns or len(columns) > 60 or len(columns) != len(set(columns)):
        raise ExtractionError("columnas_csv_invalidas")
    locations = []
    last = reader.line_num
    for row in reader:
        if len(row) != len(columns) or len(locations) >= MAX_LINES:
            raise ExtractionError("filas_csv_invalidas")
        locations.append(last + 1)
        last = reader.line_num
    if not locations:
        raise ExtractionError("sin_detalles")
    frame = pd.read_csv(StringIO(text), dtype=str, keep_default_na=False, skip_blank_lines=False)
    if len(frame) != len(locations):
        raise ExtractionError("filas_csv_invalidas")
    result = ParsedDocument()
    for index, row in enumerate(frame.to_dict(orient="records"), 1):
        position = f"csv:fila:{locations[index - 1]}"
        for name in ADAPTERS["cabecera"]:
            if name in row:
                spot = f"{position}:{name}"
                result.source[spot] = row[name]
                result.add(f"cabecera.{name}", spot, row[name])
        for name in ADAPTERS["lineas"]:
            column = CSV_LINE_FIELDS.get(name, name)
            if column in row:
                spot = f"{position}:{column}"
                result.source[spot] = row[column]
                result.add(f"lineas.{index}.{name}", spot, row[column])
    return result


def read_xml(data):
    root = safe_xml.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if root.tag != "factura_simulada":
        raise ExtractionError("raiz_xml_invalida")
    header = root.findall("cabecera")
    details = root.findall("detalle")
    if len(header) != 1 or len(details) != 1:
        raise ExtractionError("estructura_xml_invalida")
    rows = details[0].findall("linea")
    if not 1 <= len(rows) <= MAX_LINES:
        raise ExtractionError("cantidad_lineas_invalida")
    result = ParsedDocument()
    groups = [("cabecera", "cabecera", header[0])]
    groups += [("lineas", f"lineas.{idx}", row) for idx, row in enumerate(rows, 1)]
    for scope, path, group in groups:
        for child in group:
            if len(child):
                raise ExtractionError("campo_xml_anidado")
            spot = f"xml:{path}.{child.tag}"
            result.source.setdefault(spot, child.text or "")
            if child.tag in ADAPTERS[scope]:
                result.add(f"{path}.{child.tag}", spot, child.text or "")
    return result


def read_pdf(data):
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise ExtractionError("pdf_cifrado")
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        raise ExtractionError("limite_paginas_pdf")
    result = ParsedDocument()
    table = False
    observation = []
    observation_location = ""
    row_index = 0
    text_size = 0
    for page_index, page in enumerate(reader.pages, 1):
        page_text = page.extract_text() or ""
        text_size += len(page_text)
        if text_size > MAX_TEXT:
            raise ExtractionError("limite_texto")
        for line_number, raw in enumerate(page_text.splitlines(), 1):
            value = raw.strip()
            if not value:
                continue
            spot = f"pdf:pagina:{page_index}:linea:{line_number}"
            result.source[spot] = value
            if observation_location:
                observation.append(value)
                continue
            label, separator, item = value.partition(":")
            if separator and label in PDF_LABELS:
                key = PDF_LABELS[label]
                if key == "observaciones":
                    observation.append(item.strip())
                    observation_location = spot
                else:
                    result.add(f"cabecera.{key}", spot, item.strip())
                continue
            if value.startswith("DOCUMENTO DE SIMULACIÓN"):
                result.add("cabecera.leyenda", spot, value)
            elif value.startswith("Línea SKU Descripción"):
                table = True
            elif table and value.split()[0].isdecimal():
                parts = value.split()
                if row_index >= MAX_LINES:
                    raise ExtractionError("cantidad_lineas_invalida")
                if len(parts) < 10:
                    result.issues.append(ExtractionIssue(codigo="linea_pdf_no_interpretable", campo=spot))
                    continue
                row_index += 1
                values = [*parts[:2], " ".join(parts[2:-7]), *parts[-7:]]
                for key, literal in zip(ADAPTERS["lineas"], values, strict=True):
                    result.add(f"lineas.{row_index}.{key}", spot, literal)
    if observation_location:
        result.add("cabecera.observaciones", observation_location, " ".join(observation))
    if not result.source:
        raise ExtractionError("pdf_sin_texto")
    return result


READERS = {"pdf": read_pdf, "csv": read_csv, "xml": read_xml}


def read_document(fmt, data):
    if not data or len(data) > MAX_BYTES or fmt not in READERS:
        raise ExtractionError("documento_o_formato_invalido")
    try:
        parsed = READERS[fmt](data)
    except DefusedXmlException as error:
        raise ExtractionError("xml_no_seguro") from error
    except (csv.Error, pd.errors.ParserError, PdfReadError, ParseError, ValueError,
            RecursionError, KeyError, IndexError, TypeError, AttributeError, OverflowError) as error:
        raise ExtractionError("documento_no_interpretable") from error
    # Examinar incluso los campos no reconocidos. El documento y sus fragmentos siguen siendo datos.
    raw_text = data.decode("utf-8", errors="replace") if fmt != "pdf" else ""
    source_text = "\n".join(parsed.source.values())
    if len(source_text) > MAX_TEXT or len(raw_text) > MAX_TEXT:
        raise ExtractionError("limite_texto")
    if SUSPICIOUS.search(source_text) or SUSPICIOUS.search(raw_text):
        parsed.issues.append(ExtractionIssue(codigo="instruccion_en_documento", campo="observaciones"))
    return parsed


def normalize(parsed):
    values = {"cabecera": {}}
    rows = {}
    evidence = {}
    issues = list(parsed.issues)
    for path, item in parsed.fields.items():
        scope, *position, key = path.split(".")
        target = values["cabecera"] if scope == "cabecera" else rows.setdefault(int(position[0]), {})
        literal = item.literal.strip()
        evidence[path] = item
        if not literal and key not in ("prefijo", "observaciones", "descripcion"):
            continue
        try:
            target[key] = parse_field(scope, key, literal)
        except ValidationError:
            issues.append(ExtractionIssue(codigo="valor_no_interpretable", campo=path))
    return (
        ExtractedHeader.model_validate(values["cabecera"]),
        [ExtractedLine.model_validate(rows[index]) for index in sorted(rows)],
        evidence, issues,
    )


def extract(fmt, data, provider=None):
    started = perf_counter()
    parsed = read_document(fmt, data)
    method, name, version, model = "tradicional", "python", VERSION, None
    if provider is not None:
        name, version, model = provider.name, provider.version, provider.model
        if any(issue.codigo == "instruccion_en_documento" for issue in parsed.issues):
            method = "tradicional_respaldo"
            parsed.issues.append(ExtractionIssue(codigo="envio_modelo_omitido"))
        else:
            try:
                version = provider.enrich(parsed)
                method = "modelo"
            except ExtractionError as error:
                method = "tradicional_respaldo"
                parsed.issues.append(ExtractionIssue(codigo=error.code))
    header, lines, evidence, issues = normalize(parsed)
    if not any(value not in (None, "") for item in [header, *lines] for value in item.model_dump().values()):
        raise ExtractionError("sin_campos_interpretables")
    return ExtractionReport(
        formato=fmt, metodo=method, proveedor=name, version_proveedor=version, modelo=model,
        duracion_ms=round((perf_counter() - started) * 1000, 3),
        advertencias=issues, cabecera=header, lineas=lines, evidencia=evidence,
    )

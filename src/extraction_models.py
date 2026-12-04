"""Resultado de extracción. Un campo ausente conserva el valor null."""

from datetime import date
from decimal import Decimal
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

Formats = Literal["pdf", "csv", "xml"]
Text = Annotated[str, StringConstraints(max_length=2000)]
Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
Number = Annotated[int, Field(ge=-10000, le=10000)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExtractedHeader(StrictModel):
    leyenda: Text | None = None
    comprador: Text | None = None
    nit: Text | None = None
    proveedor: Text | None = None
    direccion: Text | None = None
    prefijo: Text | None = None
    numero: Text | None = None
    referencia_compra: Text | None = None
    emision: date | None = None
    vencimiento: date | None = None
    moneda: Text | None = None
    observaciones: Text | None = None
    base_cop: Money | None = None
    impuesto_cop: Money | None = None
    total_cop: Money | None = None


class ExtractedLine(StrictModel):
    linea: Annotated[int, Field(ge=1, le=100)] | None = None
    sku: Text | None = None
    descripcion: Text | None = None
    unidad: Text | None = None
    cantidad: Number | None = None
    precio_unitario_cop: Money | None = None
    tasa_impuesto_pb: Number | None = None
    base_cop: Money | None = None
    impuesto_cop: Money | None = None
    total_linea_cop: Money | None = None


class Evidence(StrictModel):
    ubicacion: str
    literal: str


class ExtractionIssue(StrictModel):
    codigo: str
    campo: str | None = None


class ExtractionReport(StrictModel):
    formato: Formats
    metodo: Literal["tradicional", "modelo", "tradicional_respaldo"]
    proveedor: str
    version_proveedor: str
    modelo: str | None = None
    duracion_ms: float
    advertencias: list[ExtractionIssue]
    cabecera: ExtractedHeader
    lineas: list[ExtractedLine]
    evidencia: dict[str, Evidence]


class ExtractedDraft(StrictModel):
    tipo: Literal["extraccion"] = "extraccion"
    recepcion_confirmada: Literal[False] = False
    extraccion: ExtractionReport


class ExtractionInput(StrictModel):
    metodo: Literal["tradicional", "modelo"] = "tradicional"


ADAPTERS = {
    scope: {name: TypeAdapter(field.rebuild_annotation()) for name, field in model.model_fields.items()}
    for scope, model in (("cabecera", ExtractedHeader), ("lineas", ExtractedLine))
}



def parse_field(scope, name, literal):
    """Normaliza importes con separadores inequívocos y conserva el literal como evidencia."""
    value = literal
    if name.endswith("_cop"):
        value = re.sub(r"^(?:COP\s*)?\$\s*|^COP\s+|\s+COP$", "", value, flags=re.IGNORECASE).strip()
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d{1,2}", value):
            value = value.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"-?\d{1,3}(,\d{3})+\.\d{1,2}", value):
            value = value.replace(",", "")
        elif re.fullmatch(r"-?\d+,\d{1,2}", value):
            value = value.replace(",", ".")
    return ADAPTERS[scope][name].validate_python(value)

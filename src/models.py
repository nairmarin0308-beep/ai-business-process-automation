"""Contratos de entrada y salida de la API local."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from src.extraction_models import ExtractedDraft

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
Number = Annotated[int, Field(strict=True, ge=-10000, le=10000)]
Hash = Annotated[str, StringConstraints(pattern="^[a-f0-9]{64}$")]
State = Literal["recibido", "extraído", "pendiente de revisión", "aprobado", "rechazado", "registrado", "error"]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InvoiceLine(InputModel):
    linea: Annotated[int, Field(strict=True, ge=1, le=100)]
    sku: Text
    descripcion: str = Field(default="", max_length=250)
    unidad: Text
    cantidad: Number
    precio_unitario_cop: Money
    tasa_impuesto_pb: Number
    base_cop: Money
    impuesto_cop: Money
    total_linea_cop: Money


class InvoiceHeader(InputModel):
    nit: Text
    prefijo: Text
    numero: Text
    referencia_compra: Text
    emision: date
    vencimiento: date | None = None
    moneda: Literal["COP"] = "COP"
    base_cop: Money
    impuesto_cop: Money
    total_cop: Money
    observaciones: str = Field(default="", max_length=2000)


class ProposalInput(InputModel):
    version_esperada: Annotated[int, Field(strict=True, ge=0)]
    recepcion_confirmada: Annotated[bool, Field(strict=True)]
    evidencia: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    cabecera: InvoiceHeader
    lineas: list[InvoiceLine] = Field(min_length=1, max_length=100)


class DecisionInput(InputModel):
    decision: Literal["aprobar", "rechazar"]
    huella: Hash
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None

    @model_validator(mode="after")
    def require_reason(self):
        if self.decision == "rechazar" and not self.motivo:
            raise ValueError("El rechazo requiere motivo")
        return self


class Finding(BaseModel):
    codigo: str
    severidad: Literal["bloqueo", "advertencia"]
    campo: str
    detalle: str


class Document(BaseModel):
    id: int
    operador_id: int
    nombre: str
    formato: str
    hash: Hash
    recibido_en: str
    estado: State
    fase_error: str | None
    ultimo_estado: State | None


class Proposal(BaseModel):
    id: int
    documento_id: int
    autor_id: int
    version: int
    huella: Hash
    contenido: ProposalInput | ExtractedDraft
    validaciones: list[Finding]
    creada_en: str


class Decision(BaseModel):
    id: int
    propuesta_id: int
    aprobador_id: int
    decision: Literal["aprobar", "rechazar"]
    huella: Hash
    motivo: str | None
    fecha: str


class DocumentDetail(Document):
    propuesta: Proposal | None
    decision: Decision | None
    factura_id: int | None


class Registration(BaseModel):
    factura_id: int
    cuenta_id: int


class Supplier(BaseModel):
    id: str
    nit: str
    razon_social: str
    direccion: str
    activo: bool


class Product(BaseModel):
    sku: str
    nombre: str
    categoria: str
    unidad: str
    precio_referencia_centavos: int
    existencia_inicial: int
    tasa_impuesto_pb: int
    activo: bool


class InvoiceDetail(BaseModel):
    id: int
    factura_id: int
    linea: int
    sku: str
    unidad: str
    cantidad: int
    precio_unitario_centavos: int
    tasa_impuesto_pb: int
    base_centavos: int
    impuesto_centavos: int
    total_centavos: int


class InvoiceSummary(BaseModel):
    id: int
    documento_id: int
    aprobacion_id: int
    proveedor_id: str
    prefijo: str
    numero: str
    referencia_compra: str
    emision: date
    vencimiento: date
    base_centavos: int
    impuesto_centavos: int
    total_centavos: int


class Invoice(InvoiceSummary):
    detalles: list[InvoiceDetail]


class Inventory(BaseModel):
    sku: str
    nombre: str
    unidad: str
    existencia_inicial: int
    entradas: int
    existencia: int


class Payable(BaseModel):
    id: int
    factura_id: int
    proveedor_id: str
    vencimiento: date
    estado: str
    importe_centavos: int


class AuditEvent(BaseModel):
    id: int
    documento_id: int
    usuario_id: int
    propuesta_id: int | None
    evento: str
    fecha: str
    solicitud_id: str
    resultado: str | None


class DueSummary(BaseModel):
    cantidad: int
    importe_centavos: int


class Indicators(BaseModel):
    minutos_mediana: float | None
    exactitud_extraccion: None = None
    documentos_con_bloqueos: int
    documentos_con_errores_tecnicos: int
    duplicados_binarios: int
    duplicados_empresariales: int
    pendientes: dict[str, int]
    errores_recuperables: int
    vencidas: DueSummary
    proximas: DueSummary


class Health(BaseModel):
    estado: Literal["ok"]



class SessionIdentity(BaseModel):
    id: int
    identidad: str
    rol: Literal["operador", "aprobador", "consulta"]


class Movement(BaseModel):
    id: int
    factura_id: int
    sku: str
    unidad: str
    cantidad: int
    tipo: str
    fecha: str

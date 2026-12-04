"""API REST local para el piloto de compras ficticias."""

from datetime import date
import logging
from pathlib import Path
import sqlite3
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, File, Header, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src import purchases, queries
from src.db import connection, database_path, digest
from src.extraction_models import ExtractionInput
from src.extraction_workflow import start_extraction
from src.llm import configured_provider
from src.models import (
    AuditEvent, Decision, DecisionInput, Document, DocumentDetail, Health, Indicators, Inventory,
    Invoice, InvoiceSummary, Movement, Payable, SessionIdentity, Product, Proposal, ProposalInput, Registration, State, Supplier,
)
from src.purchases import Problem
from src.rules import today

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")
bearer = HTTPBearer(auto_error=False)
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=120, pattern=r"^[!-~]+$")]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def get_db(request: Request):
    with connection(request.app.state.database_path) as db:
        yield db


DB = Annotated[sqlite3.Connection, Depends(get_db)]


def authenticated(db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    token = credentials.credentials if credentials else ""
    user = db.execute("""SELECT u.id, u.identidad, u.rol, t.alcance FROM usuarios u
                         LEFT JOIN usuarios_tecnicos t ON t.usuario_id = u.id
                         WHERE u.token_hash = ? AND u.activo = 1""",
                      (digest(token.encode()),)).fetchone() if token and token.isascii() else None
    if not user:
        raise Problem(401, "credencial_invalida", "Se requiere una credencial activa.")
    return dict(user)


Identity = Annotated[dict, Depends(authenticated)]


def allow(*roles, scopes=(), service_roles=()):
    def authorize(user: Identity):
        permitted_roles = (*roles, *service_roles) if user["alcance"] is not None else roles
        if user["rol"] not in permitted_roles or (user["alcance"] is not None and user["alcance"] not in scopes):
            raise Problem(403, "permiso_insuficiente", "El rol no permite realizar la operación.")
        return user["id"]

    return authorize


HumanReader = Annotated[int, Depends(allow("operador", "aprobador", "consulta"))]
Operator = Annotated[int, Depends(allow("operador"))]
Intake = Annotated[int, Depends(allow("operador", scopes=("ingesta",)))]
Approver = Annotated[int, Depends(allow("aprobador"))]
Review = Annotated[int, Depends(allow("operador", "aprobador"))]
CatalogReader = Annotated[int, Depends(allow("operador", "aprobador", scopes=("mcp_consulta",), service_roles=("consulta",)))]
InventoryReader = Annotated[int, Depends(allow("operador", "aprobador", "consulta", scopes=("mcp_consulta",)))]
Reports = Annotated[int, Depends(allow("operador", "aprobador", "consulta", scopes=("indicadores", "mcp_consulta")))]


def error_response(request, status, payload):
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else {}
    return JSONResponse({"solicitud_id": request.state.request_id, **payload}, status, headers=headers)


def deliver(result, request, response):
    if result.status >= 400:
        return error_response(request, result.status, result.body)
    response.status_code = result.status
    return result.body


@router.get("/salud", response_model=Health)
def health(db: DB):
    db.execute("SELECT id FROM usuarios LIMIT 1").fetchone()
    return {"estado": "ok"}


@router.get("/sesion", response_model=SessionIdentity)
def session_identity(user: Identity, actor: HumanReader):
    return user


@router.post("/documentos", response_model=Document, status_code=201)
def upload(request: Request, response: Response, db: DB, actor: Intake, key: Key,
           archivo: Annotated[UploadFile, File()]):
    content = archivo.file.read(purchases.MAX_FILE + 1)
    return deliver(purchases.receive(db, actor, key, request.state.request_id, archivo.filename, content),
                   request, response)


@router.get("/documentos", response_model=list[Document])
def list_documents(db: DB, actor: CatalogReader, estado: State | None = None, desde: date | None = None,
                   hasta: date | None = None, limite: Limit = 50, offset: Offset = 0):
    if db.execute("SELECT 1 FROM usuarios_tecnicos WHERE usuario_id = ?", (actor,)).fetchone():
        if estado not in (None, "pendiente de revisión"):
            raise Problem(403, "alcance_insuficiente", "El servicio solo consulta documentos pendientes.")
        estado = "pendiente de revisión"
    return queries.documents(db, estado, desde, hasta, limite, offset)


@router.get("/documentos/{id}", response_model=DocumentDetail)
def get_document(id: int, db: DB, actor: Review):
    doc = purchases.document(db, id)
    proposed = purchases.latest(db, id)
    decision = purchases.decision_for(db, proposed["id"]) if proposed else None
    invoice = db.execute("SELECT id FROM facturas WHERE documento_id = ?", (id,)).fetchone()
    return {**doc, "propuesta": purchases.proposal_dict(proposed) if proposed else None,
            "decision": dict(decision) if decision else None, "factura_id": invoice["id"] if invoice else None}


@router.post("/documentos/{id}/extraccion", response_model=Proposal, status_code=201)
def extract_document(id: int, request: Request, response: Response, db: DB, actor: Intake, key: Key,
                     payload: ProposalInput | ExtractionInput | None = None):
    request_id = request.state.request_id
    is_service = db.execute("SELECT 1 FROM usuarios_tecnicos WHERE usuario_id = ?", (actor,)).fetchone()
    if is_service and (isinstance(payload, ProposalInput) or (payload and payload.metodo == "modelo")):
        raise Problem(403, "alcance_insuficiente", "El servicio solo puede solicitar extracción tradicional.")
    if isinstance(payload, ProposalInput):
        result = purchases.propose(db, actor, key, request_id, id, payload, capture=True)
    else:
        method = payload.metodo if payload else "tradicional"
        result = start_extraction(db, actor, key, request_id, id, method, request.app.state.provider_factory)
    return deliver(result, request, response)


@router.post("/documentos/{id}/propuestas", response_model=Proposal, status_code=201)
def new_proposal(id: int, request: Request, response: Response, db: DB, actor: Operator, key: Key,
                 payload: ProposalInput):
    return deliver(purchases.propose(db, actor, key, request.state.request_id, id, payload), request, response)


@router.get("/documentos/{id}/propuestas", response_model=list[Proposal])
def list_proposals(id: int, db: DB, actor: Review, limite: Limit = 50, offset: Offset = 0):
    purchases.document(db, id)
    return [purchases.proposal_dict(row) for row in db.execute(
        "SELECT * FROM propuestas WHERE documento_id = ? ORDER BY version DESC LIMIT ? OFFSET ?",
        (id, limite, offset),
    )]


@router.post("/propuestas/{id}/decision", response_model=Decision, status_code=201)
def decide(id: int, request: Request, response: Response, db: DB, actor: Approver, key: Key, payload: DecisionInput):
    return deliver(purchases.decide(db, actor, key, request.state.request_id, id, payload), request, response)


@router.post("/propuestas/{id}/registro", response_model=Registration, status_code=201)
def register(id: int, request: Request, response: Response, db: DB, actor: Approver, key: Key):
    return deliver(purchases.register(db, actor, key, request.state.request_id, id), request, response)


@router.get("/proveedores", response_model=list[Supplier])
def suppliers(db: DB, actor: CatalogReader, limite: Limit = 50, offset: Offset = 0):
    return queries.rows(db, "SELECT * FROM proveedores ORDER BY id LIMIT ? OFFSET ?", (limite, offset))


@router.get("/productos", response_model=list[Product])
def products(db: DB, actor: CatalogReader, limite: Limit = 50, offset: Offset = 0):
    return queries.rows(db, "SELECT * FROM productos ORDER BY sku LIMIT ? OFFSET ?", (limite, offset))


@router.get("/facturas", response_model=list[InvoiceSummary])
def list_invoices(db: DB, actor: CatalogReader, limite: Limit = 50, offset: Offset = 0):
    return queries.rows(db, "SELECT * FROM facturas ORDER BY id LIMIT ? OFFSET ?", (limite, offset))


@router.get("/facturas/{id}", response_model=Invoice)
def get_invoice(id: int, db: DB, actor: CatalogReader):
    invoice = db.execute("SELECT * FROM facturas WHERE id = ?", (id,)).fetchone()
    if invoice is None:
        raise Problem(404, "factura_no_encontrada", "La factura no existe.")
    return {**dict(invoice), "detalles": queries.rows(
        db, "SELECT * FROM detalles_factura WHERE factura_id = ? ORDER BY linea", (id,)
    )}


@router.get("/inventario", response_model=list[Inventory])
def get_inventory(db: DB, actor: InventoryReader, sku: str | None = None, limite: Limit = 50,
                  offset: Offset = 0, existencia_maxima: Annotated[int | None, Query(ge=0, le=100000)] = None):
    return queries.inventory(db, limite, offset, sku, existencia_maxima)


@router.get("/inventario/movimientos", response_model=list[Movement])
def list_movements(db: DB, actor: HumanReader, sku: str | None = None, desde: date | None = None,
                   hasta: date | None = None, limite: Limit = 50, offset: Offset = 0):
    return queries.movements(db, sku, desde, hasta, limite, offset)


@router.get("/cuentas-por-pagar", response_model=list[Payable])
def get_payables(db: DB, actor: Reports, desde: date | None = None, hasta: date | None = None,
                 limite: Limit = 50, offset: Offset = 0):
    return queries.payables(db, desde, hasta, limite, offset)


@router.get("/indicadores", response_model=Indicators)
def get_indicators(db: DB, actor: Reports, desde: date | None = None, hasta: date | None = None):
    return queries.indicators(db, desde, hasta, today())


@router.get("/documentos/{id}/auditoria", response_model=list[AuditEvent])
def audit(id: int, db: DB, actor: Approver, limite: Limit = 50, offset: Offset = 0):
    purchases.document(db, id)
    return queries.rows(db, "SELECT * FROM auditoria WHERE documento_id = ? ORDER BY id LIMIT ? OFFSET ?",
                        (id, limite, offset))


def create_app(path: Path | None = None, provider_factory=configured_provider):
    app = FastAPI(title="Compras simuladas | Ferretería Tornillo Andino", version="0.8.0")
    app.state.database_path = path if path is not None else database_path()
    app.state.provider_factory = provider_factory
    app.include_router(router)

    @app.middleware("http")
    async def request_metadata(request, call_next):
        request.state.request_id = uuid4().hex
        # La carga local usa Content-Length para rechazar solicitudes grandes antes de parsear multipart.
        is_upload = request.url.path.rstrip("/") == "/api/v1/documentos" and request.method == "POST"
        if is_upload:
            length = request.headers.get("content-length", "")
            if not length.isascii() or not length.isdecimal() or len(length) > 10:
                return error_response(request, 411, Problem(411, "longitud_requerida", "Indique Content-Length.").payload())
            if int(length) > purchases.MAX_FILE + 65536:
                return error_response(request, 413, Problem(413, "archivo_excedido", "La carga supera el límite.").payload())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(Problem)
    async def business_error(request, error):
        return error_response(request, error.status, error.payload())

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        fields = [{"campo": ".".join(map(str, field["loc"])), "detalle": field["msg"]} for field in error.errors()]
        return error_response(request, 422, Problem(422, "entrada_invalida", "Revise la solicitud.", fields).payload())

    @app.exception_handler(sqlite3.DatabaseError)
    async def database_error(request, error):
        logger.error("Fallo SQLite %s (%s)", request.state.request_id, getattr(error, "sqlite_errorname", type(error).__name__))
        return error_response(request, 503, Problem(503, "sqlite_no_disponible", "No se pudo completar la operación.").payload())

    return app


app = create_app()

"""Score anonymized features, persist decisions, and review flagged cases."""
from contextlib import asynccontextmanager
from datetime import datetime
import hashlib
from pathlib import Path
import struct
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import psycopg2
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .database import initialize, transaction
from .dataset import FEATURES
from .inference import Model

Decision = Literal["normal", "review"]
Outcome = Literal["confirmed_fraud", "legitimate"]
Status = Literal["not_required", "pending", "confirmed_fraud", "legitimate"]
Origin = Literal["manual", "prototype"]
Numeric = Annotated[float, Field(strict=True, allow_inf_nan=False)]
FIELDS = "transaction_id,origin,model_version,score,threshold,decision,review_status,review_note,evaluated_at,reviewed_at"


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


def check_features(features):
    if set(features) != set(FEATURES):
        raise ValueError("Se requieren exactamente V1–V28 y Amount.")
    if not 0 <= features["Amount"] <= 1e9 or any(abs(features[key]) > 1e6 for key in FEATURES[:-1]):
        raise ValueError("Monto o componentes fuera del rango admitido.")
    return features


class Evaluate(Payload):
    transaction_id: UUID
    features: dict[str, Numeric]
    _validate_features = field_validator("features")(check_features)


class DemoRequest(Payload):
    transaction_id: UUID


class Review(Payload):
    outcome: Outcome
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class Evaluation(BaseModel):
    transaction_id: UUID
    origin: Origin
    model_version: str
    score: float
    threshold: float
    decision: Decision
    review_status: Status
    review_note: str | None
    evaluated_at: datetime
    reviewed_at: datetime | None


@asynccontextmanager
async def lifespan(app):
    app.state.model = Model()
    initialize()
    yield


app = FastAPI(title="FraudGuard", version="1.0.0", lifespan=lifespan, docs_url="/api/docs",
              openapi_url="/api/openapi.json", redoc_url=None,
              description="Evaluación histórica de fraude y cola de revisión para el corte ULB/Worldline.")


@app.exception_handler(psycopg2.Error)
def database_error(request: Request, error: psycopg2.Error):
    return JSONResponse(status_code=503, content={"detail": "El historial de evaluaciones no está disponible."})


@app.get("/api/ready", tags=["Estado"])
def ready(request: Request):
    with transaction(readonly=True) as cursor:
        cursor.execute("SELECT 1 FROM evaluations LIMIT 1")
    return {"status": "ready", "model_version": request.app.state.model.version}


@app.get("/api/v1/benchmark", tags=["Modelo"])
def benchmark(request: Request):
    return request.app.state.model.benchmark()


def record(model, transaction_id, features, origin):
    values = [features[key] or 0.0 for key in FEATURES]
    checksum = hashlib.sha256(struct.pack(f"!{len(values)}d", *values)).hexdigest()
    score = model.score(values)
    decision = "review" if score >= model.threshold else "normal"
    with transaction() as cursor:
        cursor.execute(f"""
            INSERT INTO evaluations
            (transaction_id,input_sha256,origin,model_version,score,threshold,decision,review_status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (transaction_id) DO NOTHING RETURNING {FIELDS}
        """, (transaction_id, checksum, origin, model.version, score, model.threshold,
              decision, "pending" if decision == "review" else "not_required"))
        if row := cursor.fetchone():
            return row
        cursor.execute(f"SELECT {FIELDS},input_sha256 FROM evaluations WHERE transaction_id=%s", (transaction_id,))
        row = cursor.fetchone()
        if row["input_sha256"] != checksum or row["origin"] != origin:
            raise HTTPException(409, "Este ID ya está asociado a una evaluación diferente.")
        return row


@app.post("/api/v1/evaluate", response_model=Evaluation, status_code=201, tags=["Evaluaciones"])
def evaluate(value: Evaluate, request: Request):
    return record(request.app.state.model, value.transaction_id, value.features, "manual")


@app.post("/api/v1/demos/{demo_id}/evaluate", response_model=Evaluation, status_code=201, tags=["Evaluaciones"])
def evaluate_demo(demo_id: int, value: DemoRequest, request: Request):
    model = request.app.state.model
    if not 0 <= demo_id < len(model.manifest["examples"]):
        raise HTTPException(404, "Este prototipo no existe.")
    features = model.manifest["examples"][demo_id]["features"]
    return record(model, value.transaction_id, features, "prototype")


@app.get("/api/v1/evaluations", response_model=list[Evaluation], tags=["Seguimiento"])
def evaluations(
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=101)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    with transaction(readonly=True) as cursor:
        cursor.execute(f"""
            SELECT {FIELDS} FROM evaluations WHERE (%s::text IS NULL OR review_status = %s)
            ORDER BY evaluated_at DESC, transaction_id LIMIT %s OFFSET %s
        """, (status, status, limit, offset))
        return cursor.fetchall()


@app.get("/api/v1/summary", tags=["Seguimiento"])
def summary():
    with transaction(readonly=True) as cursor:
        cursor.execute("""
            SELECT count(*) AS evaluated,
                   count(*) FILTER (WHERE review_status='pending') AS pending,
                   count(*) FILTER (WHERE review_status='confirmed_fraud') AS confirmed_fraud,
                   count(*) FILTER (WHERE review_status='legitimate') AS legitimate
            FROM evaluations
        """)
        return cursor.fetchone()


@app.put("/api/v1/evaluations/{transaction_id}/review", response_model=Evaluation, tags=["Seguimiento"])
def review(transaction_id: UUID, value: Review):
    with transaction() as cursor:
        cursor.execute(f"SELECT {FIELDS} FROM evaluations WHERE transaction_id = %s FOR UPDATE", (transaction_id,))
        row = cursor.fetchone()
        if not row:
            raise HTTPException(404, "La evaluación no existe.")
        if row["review_status"] == value.outcome and row["review_note"] == value.note:
            return row
        if row["review_status"] != "pending":
            raise HTTPException(409, "Solo se pueden cerrar evaluaciones pendientes.")
        cursor.execute(f"""
            UPDATE evaluations SET review_status=%s, review_note=%s, reviewed_at=now()
            WHERE transaction_id=%s RETURNING {FIELDS}
        """, (value.outcome, value.note, transaction_id))
        return cursor.fetchone()


app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True), name="workbench")

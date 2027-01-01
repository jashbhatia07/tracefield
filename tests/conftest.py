import json

import pytest
from fastapi.testclient import TestClient

from app.api import FIXTURE, create_app
from app.ledger import Ledger
from app.schema import TraceQuery, Transaction


@pytest.fixture
def fixture():
    return json.loads(FIXTURE.read_text())


@pytest.fixture
def rows(fixture):
    return [Transaction.model_validate(row) for row in fixture["events"]]


@pytest.fixture
def ledger(fixture, rows):
    database = Ledger()
    database.load(fixture["datasetVersion"], rows)
    database.index()
    yield database
    database.db.close()


@pytest.fixture
def query(fixture):
    return TraceQuery.model_validate(fixture["defaultQuery"])


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "case.duckdb")) as session:
        yield session

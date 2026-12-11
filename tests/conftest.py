"""Shared fixtures for the content_rewrite test suite."""
from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from content_rewrite.domain.facts import compute_facts
from content_rewrite.domain.model import (
    ENV_API_KEY,
    ENV_BASE_URL,
    ENV_MODEL,
    ENV_TIMEOUT,
    build_messages,
)
from content_rewrite.domain.store import Store
from tests.fixture_model import StubModel, build_output

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "content-rewrite-case.json"


def load_sample() -> dict[str, Any]:
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


@pytest.fixture()
def sample_case() -> dict[str, Any]:
    return load_sample()


@pytest.fixture()
def case(sample_case: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(sample_case)


@pytest.fixture()
def facts(case: dict[str, Any]) -> dict[str, Any]:
    return compute_facts(case)


@pytest.fixture()
def output(facts: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(build_messages(facts)[-1]["content"])
    return build_output(payload)


@pytest.fixture()
def stub() -> Iterator[StubModel]:
    with StubModel() as server:
        yield server


@pytest.fixture()
def model_env(stub: StubModel, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv(ENV_BASE_URL, stub.base_url)
    monkeypatch.setenv(ENV_API_KEY, "test-key")
    monkeypatch.setenv(ENV_MODEL, "stub-model")
    monkeypatch.setenv(ENV_TIMEOUT, "5")
    return stub.base_url


@pytest.fixture()
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    db = tmp_path / "content-rewrite.sqlite3"
    monkeypatch.setenv("CONTENT_REWRITE_DB", str(db))
    handle = Store(db)
    try:
        yield handle
    finally:
        handle.close()

"""Regressions: facet totals, mirror/live parity, full-table lookups, loop offload."""

from __future__ import annotations

import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from mavedb_link.config import MaveDBApiConfig
from mavedb_link.data.hybrid import HybridClient
from mavedb_link.data.mapped_cache import _LRU
from mavedb_link.data.repository import MirrorRepository, drop_na_hgvs_columns
from mavedb_link.exceptions import InvalidInputError
from mavedb_link.ingest.builder import build_database
from mavedb_link.services import variant_lookup
from mavedb_link.services.mavedb_service import MaveDBService
from tests.dump_fixture import CALIBRATED_URN, write_mini_dump
from tests.fixtures import BASE_URL, EXPERIMENT_URN, SCORE_SET_URN


@pytest.fixture
async def hybrid(tmp_path: Path) -> AsyncIterator[HybridClient]:
    db = tmp_path / "mavedb.sqlite"
    build_database(write_mini_dump(tmp_path), db)
    repo = MirrorRepository.open(db)
    assert repo is not None
    client = HybridClient(MaveDBApiConfig(base_url=BASE_URL, max_retries=0), repository=repo)
    yield client
    await client.aclose()


def _score_set(index: int) -> dict[str, Any]:
    return {
        "urn": f"urn:mavedb:{index:08d}-a-1",
        "experiment": {"urn": f"urn:mavedb:{index:08d}-a"},
        "targetGenes": [{"name": "BRCA1"}],
    }


async def test_faceted_experiments_count_every_matching_score_set(
    hybrid: HybridClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, Any]] = []

    async def post_json(path: str, *, json: Any = None, params: Any = None) -> Any:
        sent.append(json)
        return {"scoreSets": [_score_set(i) for i in range(1, 251)]}

    monkeypatch.setattr(hybrid, "post_json", post_json)
    out = await MaveDBService(hybrid).search_experiments(
        target_types=["protein_coding"], offset=240
    )
    assert (out["total"], out["returned"], out["truncated"]) == (250, 10, False)
    assert sent[0]["published"] is True


async def test_faceted_experiments_keep_the_authors_filter(
    hybrid: HybridClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, Any]] = []

    async def post_json(path: str, *, json: Any = None, params: Any = None) -> Any:
        sent.append(json)
        return {"scoreSets": []}

    monkeypatch.setattr(hybrid, "post_json", post_json)
    monkeypatch.setattr(
        hybrid,
        "facet_vocabularies",
        lambda: {"targets": {"BRCA2"}, "organisms": set(), "authors": {"fowler dm"}},
    )
    await MaveDBService(hybrid).search_experiments(
        targets=["BRCA2"], authors=["Fowler"], published=False
    )
    assert sent[0]["authors"] == ["Fowler"]
    assert sent[0]["published"] is False


async def test_mirror_honours_drop_na_columns(hybrid: HybridClient) -> None:
    service = MaveDBService(hybrid)
    kept = await service.get_variant_scores(SCORE_SET_URN)
    lean = await service.get_variant_scores(SCORE_SET_URN, drop_na_columns=True)
    assert "hgvs_splice" in kept["columns"]
    assert lean["columns"] == [c for c in kept["columns"] if c != "hgvs_splice"]
    assert [r["score"] for r in lean["rows"]] == [r["score"] for r in kept["rows"]]


def test_drop_na_hgvs_columns_only_drops_hgvs_columns_and_keeps_quoting() -> None:
    text = 'accession,hgvs_nt,hgvs_pro,score,note\na#1,NA,p.M1L,NA,"x, y"\n'
    assert drop_na_hgvs_columns(text) == 'accession,hgvs_pro,score,note\na#1,p.M1L,NA,"x, y"\n'
    assert drop_na_hgvs_columns("accession,hgvs_nt\n") == "accession,hgvs_nt\n"


async def test_mirror_experiment_carries_num_score_sets(
    hybrid: HybridClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = {"urn": EXPERIMENT_URN, "scoreSetUrns": [SCORE_SET_URN, CALIBRATED_URN]}
    monkeypatch.setattr(hybrid._repo, "experiment_record", lambda urn: dict(record))
    monkeypatch.setattr(hybrid._repo, "all_experiments", lambda: [dict(record)])
    service = MaveDBService(hybrid)
    assert (await service.get_experiment(EXPERIMENT_URN))["num_score_sets"] == 2
    assert (await service.search_experiments())["results"][0]["num_score_sets"] == 2


async def test_hgvs_lookup_scans_past_the_first_page(
    hybrid: HybridClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(variant_lookup, "VARIANT_SCAN_LIMIT", 1)
    out = await MaveDBService(hybrid).get_variant_score(CALIBRATED_URN, hgvs="p.Gly2Arg")
    assert [v["variant_urn"] for v in out["variants"]] == [f"{CALIBRATED_URN}#3"]


async def test_mirror_reads_leave_the_event_loop(
    hybrid: HybridClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: list[int] = []
    real = hybrid._repo._records_for

    def spy(urns: list[str]) -> list[dict[str, Any]]:
        threads.append(threading.get_ident())
        return real(urns)

    monkeypatch.setattr(hybrid._repo, "_records_for", spy)
    await MaveDBService(hybrid).search_score_sets()
    assert threads and threading.get_ident() not in threads


@respx.mock(base_url=BASE_URL)
async def test_classified_variants_reject_a_foreign_calibration(
    respx_mock: respx.Router, hybrid: HybridClient
) -> None:
    calibration = "urn:mavedb:calibration-43bae394-1703-401f-bc22-73e95ed7a7cd"
    respx_mock.get(f"/score-calibrations/{calibration}").mock(
        return_value=httpx.Response(200, json={"urn": calibration, "scoreSetUrn": CALIBRATED_URN})
    )
    with pytest.raises(InvalidInputError) as excinfo:
        await MaveDBService(hybrid).get_classified_variants(
            SCORE_SET_URN, calibration_urn=calibration
        )
    assert excinfo.value.field == "calibration_urn"


def test_mapped_lru_is_bounded_by_rows_not_only_by_sets() -> None:
    lru = _LRU(maxsize=64, max_rows=10)
    lru.set("a", ([{}] * 6, None))
    lru.set("b", ([{}] * 6, None))  # 12 rows: "a" is evicted
    assert (lru.get("a"), lru.size) == (None, 1)
    lru.set("huge", ([{}] * 11, None))  # never retained
    assert lru.size == 0
    lru.set("c", ([{}] * 10, None))
    lru.set("c", ([{}] * 10, None))  # a refresh does not count twice
    assert lru.size == 1

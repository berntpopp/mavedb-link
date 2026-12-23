"""Score-set candidate queries shared by the score-set and experiment searches.

``search_score_sets`` and the target-faceted ``search_experiments`` answer from the
same ranked, faceted score-set list. That list is returned WHOLE here, so each caller
pages it itself and reports an honest ``total``. Free functions over a
:class:`MaveDBClient` (data plane).
"""

from __future__ import annotations

from typing import Any

from mavedb_link.api.client import MaveDBClient
from mavedb_link.constants import MAX_SEARCH_LIMIT, SEARCH_FETCH_LIMIT
from mavedb_link.services.search import apply_sparse_facets, rank_by_target_match
from mavedb_link.services.support import extract_items, page_block

_ITEM_KEYS = ("scoreSets", "items", "results")
_TOTAL_KEYS = ("numScoreSets", "total", "count")


def _experiment_urn(score_set: Any) -> str | None:
    """The parent experiment URN of a raw score-set record (or ``None``)."""
    if not isinstance(score_set, dict):
        return None
    urn = (score_set.get("experiment") or {}).get("urn") or score_set.get("experimentUrn")
    return str(urn) if urn else None


async def matching_score_sets(
    client: MaveDBClient,
    text: str | None,
    *,
    published: bool,
    targets: list[str] | None,
    target_organism_names: list[str] | None,
    target_types: list[str] | None,
    authors: list[str] | None,
    strict: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Every raw score set matching the query, ranked, + the facet-excluded counts."""
    body: dict[str, Any] = {"published": published, "limit": SEARCH_FETCH_LIMIT}
    for key, value in (("text", text), ("targets", targets), ("authors", authors)):
        if value:
            body[key] = value
    resp = await client.post_json("/score-sets/search", json=body)
    items, _ = extract_items(resp, _ITEM_KEYS, _TOTAL_KEYS)
    kept, facet_excluded = apply_sparse_facets(
        items, target_organism_names, target_types, strict=strict
    )
    return rank_by_target_match(kept, text), facet_excluded


async def target_experiment_urns(client: MaveDBClient, symbol: str) -> set[str]:
    """Experiment URNs whose score sets target ``symbol`` (best-effort; A2).

    The experiment search endpoint has no target facet, so target-relevance is
    derived from the score-set target search and projected to parent experiment
    URNs. An upstream failure degrades to "no boost", never raises.
    """
    try:
        resp = await client.post_json(
            "/score-sets/search",
            json={"published": True, "targets": [symbol], "limit": MAX_SEARCH_LIMIT},
        )
    except Exception:  # best-effort: the re-rank is an enhancement, not required
        return set()
    items, _ = extract_items(resp, _ITEM_KEYS, _TOTAL_KEYS)
    return {urn for item in items if (urn := _experiment_urn(item))}


async def search_experiments_by_target(
    client: MaveDBClient,
    text: str | None,
    *,
    published: bool,
    targets: list[str] | None,
    target_organism_names: list[str] | None,
    target_types: list[str] | None,
    authors: list[str] | None,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    """Derive a target-faceted experiment list by grouping ALL score-set hits."""
    score_sets, _ = await matching_score_sets(
        client,
        text,
        published=published,
        targets=targets,
        target_organism_names=target_organism_names,
        target_types=target_types,
        authors=authors,
    )
    groups: dict[str, list[str]] = {}
    for score_set in score_sets:
        experiment_urn = _experiment_urn(score_set)
        if experiment_urn is None:
            continue
        members = groups.setdefault(experiment_urn, [])
        if score_set.get("urn"):
            members.append(score_set["urn"])
    page = [
        {
            "urn": experiment_urn,
            "score_set_urns": members,
            "num_matching_score_sets": len(members),
            "source": "derived_from_target_search",
        }
        for experiment_urn, members in list(groups.items())[offset : offset + limit]
    ]
    return {
        "query": text,
        "results": page,
        "derived_from": "score_set_target_search",
        **page_block(total=len(groups), returned=len(page), limit=limit, offset=offset),
    }

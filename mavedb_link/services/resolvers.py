"""P1 resolver operations: cross-dataset VRS lookup, HGVS validation, variant-by-class.

Free functions over a :class:`MaveDBClient` (data plane): each returns a plain
dict and raises a typed exception, never an MCP envelope. They live here rather
than on ``MaveDBService`` to keep that module within the 600-LOC budget; thin
``MaveDBService`` methods delegate to them.
"""

from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from mavedb_link.api.client import MaveDBClient
from mavedb_link.constants import (
    CURRENT_ONLY_NOTE,
    DEFAULT_CLASSIFIED_LIMIT,
    DEFAULT_FIND_LIMIT,
    FUNCTIONAL_CLASSES,
    GENE_IDENTITY_CACHE_MAX,
    GENE_IDENTITY_TIMEOUT_S,
    HGVS_PROBE_CAP,
    MAX_CLASSIFIED_LIMIT,
    MAX_FIND_LIMIT,
    MAX_GENE_LIMIT,
)
from mavedb_link.data import provenance
from mavedb_link.exceptions import AmbiguousQueryError, InvalidInputError, NotFoundError
from mavedb_link.identifiers import (
    is_variant_urn,
    score_set_urn_of_variant,
    validate_hgvs_variant,
    validate_score_set_urn,
    validate_urn,
    variant_index_of,
    vrs_allele_id,
)
from mavedb_link.services import variant_lookup
from mavedb_link.services.calibration import classify_score, coerce_score, shape_calibrations
from mavedb_link.services.scores import hgvs_core
from mavedb_link.services.shaping import shape_mapped_variant, shape_single_variant

#: GA4GH VRS allele ids start with this scheme; the upstream endpoint enforces it.
_VRS_PREFIX = "ga4gh:"

#: Process-wide memo of HGVS validation results. Upstream /hgvs/validate is
#: idempotent (a string is valid-or-not regardless of when asked), so a repeat is
#: served without the ~1.6s round-trip (D.2). Bounded FIFO; only settled results
#: (valid / parseable-but-wrong) are stored -- transient errors raise before here.
#: Each memo entry keeps its upstream fetch time (Response-Envelope v1.2).
_HGVS_CACHE: dict[str, tuple[dict[str, Any], str]] = {}
_HGVS_CACHE_MAX = 2048


def clear_hgvs_validation_cache() -> None:
    """Drop the HGVS validation memo (used for test isolation)."""
    _HGVS_CACHE.clear()


#: Process-wide memo of /genes identity (rich HGNC fields post-date the dump, so it
#: is fetched live; idempotent within a snapshot window). Bounded FIFO.
_GENE_IDENTITY_CACHE: dict[str, tuple[dict[str, Any], str]] = {}


def clear_gene_identity_cache() -> None:
    """Drop the gene-identity memo (used for test isolation)."""
    _GENE_IDENTITY_CACHE.clear()


async def resolve_gene_identity(client: MaveDBClient, symbol: str) -> tuple[dict[str, Any], str]:
    """Return ``(gene_record, source)`` for a symbol: cache | live | mirror-thin.

    Rich HGNC identity is fetched live but process-cached and time-boxed: a cache hit
    is instant; a slow/failed live fetch degrades to the mirror's thin identity
    (symbol + organism) when the mirror knows the gene, else the error propagates.
    """
    sym = symbol.strip()
    cached = _GENE_IDENTITY_CACHE.get(sym)
    if cached is not None:
        provenance.fetched(cached[1])
        return dict(cached[0]), "cache"
    thin_fn = getattr(client, "gene_identity", None)
    thin = await asyncio.to_thread(thin_fn, sym) if callable(thin_fn) else None
    try:
        raw = await asyncio.wait_for(
            client.get_json(f"/genes/{sym}", params={"limit": MAX_GENE_LIMIT, "offset": 0}),
            timeout=GENE_IDENTITY_TIMEOUT_S,
        )
    except Exception:  # degrade to mirror identity when the mirror knows the gene
        if thin is not None:
            return dict(thin), "mirror"
        raise
    if isinstance(raw, dict):
        if len(_GENE_IDENTITY_CACHE) >= GENE_IDENTITY_CACHE_MAX:
            _GENE_IDENTITY_CACHE.pop(next(iter(_GENE_IDENTITY_CACHE)), None)
        _GENE_IDENTITY_CACHE[sym] = (raw, provenance.utc())
    return raw, "live"


def _clamp(value: int, lo: int, hi: int) -> int:
    """Clamp ``value`` into ``[lo, hi]``."""
    return max(lo, min(value, hi))


def _page_block(*, total: int, returned: int, limit: int, offset: int) -> dict[str, Any]:
    """Build the uniform offset-based pagination block for a list payload."""
    truncated = offset + returned < total
    return {
        "total": total,
        "returned": returned,
        "limit": limit,
        "offset": offset,
        "truncated": truncated,
        "next_offset": offset + returned if truncated else None,
    }


async def _enrich_hit(client: MaveDBClient, hit: dict[str, Any]) -> None:
    """Attach a cross-dataset hit's ``score`` + ``classifications`` in place.

    Best-effort: an enrichment failure leaves the hit's identity intact.
    """
    variant_urn = hit.get("variant_urn")
    if not variant_urn:
        return
    try:
        raw = await client.get_json(f"/variants/{variant_urn.replace('#', '%23')}")
    except Exception:  # best-effort: enrichment must not fail the lookup
        return
    shaped = shape_single_variant(raw, "compact")
    hit["score"] = shaped.get("score")
    set_urn = shaped.get("score_set_urn")
    calibrations: list[dict[str, Any]] = []
    if set_urn:
        try:
            record = await client.get_json(f"/score-sets/{set_urn}")
        except Exception:  # best-effort
            record = None
        cals = record.get("scoreCalibrations") if isinstance(record, dict) else None
        if isinstance(cals, list):
            calibrations = cals
    classified = classify_score(shaped.get("score"), calibrations)
    if classified:
        hit["classifications"] = classified


async def _vrs_from_variant(client: MaveDBClient, variant_urn: str) -> str:
    """Resolve a variant URN to its genome-mapped VRS allele id (2.2 consolidation).

    The variant record carries its own ``mappedVariants``, so a caller who has a
    variant (by URN, or via get_variant_score) need not map it first to fan out
    cross-dataset. A variant with no mapping cannot be matched -> ``NotFoundError``.
    """
    candidate = variant_urn.strip()
    if not is_variant_urn(candidate):
        raise InvalidInputError(
            "variant_urn must be a full variant URN ('urn:mavedb:00000001-a-1#2').",
            field="variant_urn",
            hint="It is the 'variant_urn'/'accession' from get_variant_scores or "
            "get_variant_score.",
        )
    # Mirror fast-path (D.3): the annotation index maps the variant URN -> VRS
    # directly, so the common find_variant(variant_urn=) path skips a live variant
    # fetch. Duck-typed so a plain live client just falls through to the record read.
    from_mirror = getattr(client, "mapped_vrs_for_variant", None)
    if callable(from_mirror):
        mirror_vrs = await asyncio.to_thread(from_mirror, candidate)
        if mirror_vrs:
            return str(mirror_vrs)
        set_urn = score_set_urn_of_variant(candidate)
        if set_urn:
            await _warm_mapped_variants(client, [set_urn])
            mirror_vrs = await asyncio.to_thread(from_mirror, candidate)
        if mirror_vrs:
            return str(mirror_vrs)
    raw = await client.get_json(f"/variants/{candidate.replace('#', '%23')}")
    shaped = shape_single_variant(raw, "standard")  # standard carries current mappings
    for mapping in shaped.get("mapped_variants") or []:
        vrs = mapping.get("vrs_id")
        if vrs:
            return str(vrs)
    raise NotFoundError(
        f"{candidate} has no genome-mapped VRS allele, so it cannot be matched across "
        "score sets. It may be unmapped upstream — call get_mapped_variants on its "
        "score set to confirm."
    )


async def _resolve_cross_dataset_ident(
    client: MaveDBClient, vrs_id: str | None, variant_urn: str | None
) -> tuple[str, str]:
    """Return ``(vrs_allele_id, resolved_by)`` from a VRS id OR a variant URN.

    A variant URN (explicit, or auto-detected when passed as ``vrs_id``) is
    resolved to its VRS internally; a ClinGen Allele ID is rejected with a remedy.
    """
    if variant_urn and variant_urn.strip():
        return await _vrs_from_variant(client, variant_urn), "variant_urn"
    candidate = (vrs_id or "").strip()
    if not candidate:
        raise InvalidInputError(
            "Provide vrs_id (a GA4GH 'ga4gh:' allele id) or variant_urn ('urn:mavedb:...-a-1#2').",
            field="vrs_id",
            hint="Get a VRS id from get_mapped_variants/get_variant_score, or pass a "
            "variant_urn to resolve it internally.",
        )
    candidate = vrs_allele_id(candidate)  # a bare digest (mirror form) is accepted
    if candidate.startswith(_VRS_PREFIX):
        return candidate, "vrs_id"
    if is_variant_urn(candidate):  # friendly: a variant URN where a VRS id would go
        return await _vrs_from_variant(client, candidate), "variant_urn"
    raise InvalidInputError(
        "find_variant needs a GA4GH VRS allele id (starts 'ga4gh:') or a variant URN.",
        field="vrs_id",
        hint="ClinGen Allele IDs are not accepted upstream — get the VRS via "
        "get_mapped_variants, or pass the variant_urn to resolve it internally.",
    )


def _distinct_vrs(rows: list[dict[str, Any]]) -> list[str]:
    """Distinct, ordered VRS ids from mapped-variant rows (drops unmapped)."""
    return sorted({r["vrs_id"] for r in rows if r.get("vrs_id")})


def _hgvs_candidates(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Candidate descriptors for an ambiguous-HGVS error."""
    return [
        {"score_set_urn": r.get("score_set_urn") or "", "vrs_id": r.get("vrs_id") or ""}
        for r in rows
        if r.get("vrs_id")
    ]


async def _warm_mapped_variants(client: MaveDBClient, score_set_urns: list[str]) -> None:
    """Best-effort lazy mapped-variant enrichment for cache-aware clients."""
    ensure = getattr(client, "ensure_mapped_variants", None)
    if not callable(ensure) or not score_set_urns:
        return
    await asyncio.gather(*(ensure(urn) for urn in score_set_urns), return_exceptions=True)


def _gene_score_set_urns(client: MaveDBClient, gene: str) -> list[str]:
    """Mirror gene-index URNs when a HybridClient exposes them."""
    urns_fn = getattr(client, "score_set_urns_for_gene", None)
    if not callable(urns_fn):
        return []
    return [str(urn) for urn in urns_fn(gene)[:HGVS_PROBE_CAP]]


async def _live_probe_hgvs(client: MaveDBClient, hgvs: str, gene: str) -> tuple[list[str], bool]:
    """Resolve HGVS->VRS by probing a gene's score sets live (mirror-miss fallback).

    Replicates the manual probe a caller would otherwise do by hand: list the gene's
    score sets, then get_variant_score(by hgvs) on each (capped at HGVS_PROBE_CAP),
    collecting the genome-mapped VRS of every match. Returns ``(distinct_vrs,
    truncated)``.
    """
    gene_raw = await client.get_json(
        f"/genes/{gene}", params={"limit": MAX_GENE_LIMIT, "offset": 0}
    )
    score_sets = gene_raw.get("scoreSets") if isinstance(gene_raw, dict) else None
    urns = [str(s["urn"]) for s in (score_sets or []) if isinstance(s, dict) and s.get("urn")]
    truncated = len(urns) > HGVS_PROBE_CAP
    probes = await asyncio.gather(
        *(
            variant_lookup.get_variant_score(client, urn, hgvs=hgvs, response_mode="standard")
            for urn in urns[:HGVS_PROBE_CAP]
        ),
        return_exceptions=True,
    )
    found: set[str] = set()
    for probe in probes:
        if isinstance(probe, BaseException) or not isinstance(probe, dict):
            continue
        for variant in probe.get("variants") or []:
            for mapping in variant.get("mapped_variants") or []:
                vrs = mapping.get("vrs_id")
                if vrs:
                    found.add(str(vrs))
    if not found:
        raise NotFoundError(
            "No genome-mapped variant was found in the probed score sets. Confirm the "
            "HGVS spelling, or list the gene's score sets with get_gene_score_sets and "
            "look the variant up in each with get_variant_score."
        )
    return sorted(found), truncated


async def _vrs_from_hgvs(
    client: MaveDBClient, hgvs: str, gene: str | None
) -> tuple[list[str], bool]:
    """Resolve an HGVS string to VRS id(s): mirror first, then a capped live probe.

    Returns ``(vrs_ids, probe_truncated)``. Raises AmbiguousQueryError when the mirror
    finds the variant in multiple genes and no ``gene`` was given; InvalidInputError
    when a mirror miss needs ``gene`` for the live probe.
    """
    candidate = hgvs.strip()
    if not candidate:
        raise InvalidInputError(
            "Provide an HGVS string (e.g. 'p.Asp2723His' or 'NM_000059.4:c.8167G>A').",
            field="hgvs",
        )
    core = hgvs_core(candidate)
    from_mirror = getattr(client, "vrs_for_hgvs", None)
    if callable(from_mirror):
        rows = await asyncio.to_thread(from_mirror, core, candidate.lower(), gene=gene)
        vrs = _distinct_vrs(rows)
        if vrs:
            if len(vrs) > 1 and not (gene and gene.strip()):
                raise AmbiguousQueryError(
                    "Multiple distinct variants matched the HGVS query across score sets. "
                    "Re-run with gene= to disambiguate.",
                    candidates=_hgvs_candidates(rows),
                )
            return vrs, False
        if gene and gene.strip():
            urns = await asyncio.to_thread(_gene_score_set_urns, client, gene.strip())
            await _warm_mapped_variants(client, urns)
            rows = await asyncio.to_thread(from_mirror, core, candidate.lower(), gene=gene)
            vrs = _distinct_vrs(rows)
            if vrs:
                return vrs, False
    if not (gene and gene.strip()):
        raise InvalidInputError(
            "The HGVS query is not in the local mirror; resolving it live requires gene= "
            "to scope which score sets to probe.",
            field="gene",
            hint="Pass gene='BRCA1' (the HGNC symbol the variant belongs to).",
        )
    return await _live_probe_hgvs(client, candidate, gene.strip())


async def find_variant(
    client: MaveDBClient,
    vrs_id: str | None = None,
    *,
    variant_urn: str | None = None,
    hgvs: str | None = None,
    gene: str | None = None,
    only_current: bool = True,
    enrich: bool = True,
    limit: int = DEFAULT_FIND_LIMIT,
    offset: int = 0,
    response_mode: str = "compact",
) -> dict[str, Any]:
    """Find one variant across every MaveDB score set (cross-dataset rollup).

    Anchor on a GA4GH VRS allele id, a ``variant_urn`` (resolved to its VRS via the
    variant record), OR a bare ``hgvs`` string (resolved via the mirror's hgvs_index,
    falling back to a capped live probe of ``gene``'s score sets). With ``enrich``
    (default), each hit also carries the variant's ``score`` + calibrated
    ``classifications``.
    """
    extra: dict[str, Any] = {}
    if hgvs:
        # F-09 gate3: validate the RAW, UN-STRIPPED hgvs FIRST. The caller must never
        # strip/shrink the input before the validator sees it, so the raw-length bound
        # (validate_hgvs_variant checks len BEFORE strip) applies to the exact string the
        # caller received -- BEFORE any strip/normalize, mirror cache lookup, or capped live
        # probe. A whitespace-padded oversized HGVS (short valid core) is rejected up front
        # with a FIXED invalid_input error; downstream uses only the validator's return.
        hgvs_candidate = validate_hgvs_variant(hgvs)
        idents, truncated = await _vrs_from_hgvs(client, hgvs_candidate, gene)
        resolved_by = "hgvs"
        extra = {"hgvs_input": hgvs_candidate, "probe_truncated": truncated}
    else:
        ident, resolved_by = await _resolve_cross_dataset_ident(client, vrs_id, variant_urn)
        idents = [ident]
    capped = _clamp(limit, 1, MAX_FIND_LIMIT)
    merged: dict[Any, Any] = {}
    for ident in idents:
        raw = await client.get_json(f"/variants/vrs/{quote(ident, safe='')}")
        rows = raw if isinstance(raw, list) else (raw.get("mappedVariants") or [])
        for row in rows:
            merged.setdefault(_mapped_variant_urn(row) or id(row), row)
    items = sorted(merged.values(), key=_cross_dataset_sort_key)
    total = len(items)
    page = items[offset : offset + capped]
    hits: list[dict[str, Any]] = []
    for row in page:
        hit = shape_mapped_variant(row, response_mode)
        variant_urn_hit = hit.get("variant_urn")
        hit["score_set_urn"] = (
            score_set_urn_of_variant(variant_urn_hit) if variant_urn_hit else None
        )
        hits.append(hit)
    if enrich:
        await asyncio.gather(*(_enrich_hit(client, h) for h in hits))
    # resolved_vrs is additive only when an HGVS mapped to >1 distinct allele; the
    # single-allele case is fully carried by vrs_id, so omit it to keep the common
    # path lean (the user's token-cost concern).
    if len(idents) > 1:
        extra["resolved_vrs"] = idents
    if not only_current:
        extra["note"] = CURRENT_ONLY_NOTE.format(param="only_current")
    return {
        "vrs_id": idents[0],
        "resolved_by": resolved_by,
        "hits": hits,
        "enriched": enrich,
        **extra,
        **_page_block(total=total, returned=len(hits), limit=capped, offset=offset),
    }


def _mapped_variant_urn(item: Any) -> str:
    """A mapped-variant record's source variant URN (or empty)."""
    if not isinstance(item, dict):
        return ""
    return item.get("variantUrn") or (item.get("variant") or {}).get("urn") or ""


def _cross_dataset_sort_key(item: Any) -> tuple[str, int]:
    """Group cross-dataset hits by score set, then order numerically by index.

    A VRS allele can appear in several score sets; ordering by the score-set URN
    then the numeric variant index keeps a stable, human-sensible order (rather
    than the lexical #1,#10,#2 a string sort would give).
    """
    urn = _mapped_variant_urn(item)
    base = score_set_urn_of_variant(urn) or urn
    index = variant_index_of(urn)
    return (base, index if index is not None else 2**62)


async def get_hgvs_validation(client: MaveDBClient, variant: str) -> dict[str, Any]:
    """Validate an HGVS string via ``POST /hgvs/validate``.

    Returns ``{variant, valid, message}``. A valid string yields ``valid=True``;
    a parseable-but-wrong one yields ``valid=False`` with the upstream reason
    (e.g. reference-base disagreement, missing accession) so the caller can fix
    it before a lookup fails.
    """
    # F-09: bound length + syntax BEFORE any cache lookup, upstream POST, or echo.
    # The returned candidate is a separately validated identifier, safe to place in
    # the structured ``variant`` field; a rejection raises a FIXED, caller-safe
    # InvalidInputError (never echoing the caller's text) that the MCP envelope maps
    # to an ``invalid_input`` frame.
    candidate = validate_hgvs_variant(variant)
    cached = _HGVS_CACHE.get(candidate)
    if cached is not None:
        provenance.fetched(cached[1])
        return dict(cached[0])  # a copy so a caller cannot mutate the shared entry
    try:
        result = await client.post_json("/hgvs/validate", json={"variant": candidate})
    except InvalidInputError:  # 400/422: invalid, but NEVER echo the upstream body
        # A caller-influenced HGVS string can make MaveDB reflect hostile prose
        # (incl. control/zero-width/bidi) into the 4xx body; return a fixed,
        # upstream-body-free reason instead of the upstream detail.
        payload = {
            "variant": candidate,
            "valid": False,
            "message": (
                "MaveDB rejected the HGVS string as invalid. Check the accession, "
                "reference bases, and coordinate syntax, then retry."
            ),
        }
    else:
        payload = {
            "variant": candidate,
            "valid": bool(result),
            "message": "Valid per MaveDB validation.",
        }
    if len(_HGVS_CACHE) >= _HGVS_CACHE_MAX:  # bounded FIFO: evict the oldest entry
        _HGVS_CACHE.pop(next(iter(_HGVS_CACHE)), None)
    _HGVS_CACHE[candidate] = (payload, provenance.utc())
    return dict(payload)


def _shape_classified_variant(variant: dict[str, Any], fc: dict[str, Any]) -> dict[str, Any]:
    """Project one calibrated variant (+ its functional-class metadata)."""
    score = coerce_score(((variant.get("data") or {}).get("score_data") or {}).get("score"))
    acmg = fc.get("acmgClassification") or {}
    out: dict[str, Any] = {
        "variant_urn": variant.get("urn"),
        "hgvs_nt": variant.get("hgvsNt"),
        "hgvs_pro": variant.get("hgvsPro"),
        "score": score,
        "classification": fc.get("functionalClassification"),
        "label": fc.get("label"),
        "acmg": acmg.get("criterion"),
        "acmg_strength": acmg.get("evidenceStrength"),
    }
    return {k: v for k, v in out.items() if v is not None}


async def get_classified_variants(
    client: MaveDBClient,
    urn: str,
    *,
    classification: str | None = None,
    calibration_urn: str | None = None,
    limit: int = DEFAULT_CLASSIFIED_LIMIT,
    offset: int = 0,
    response_mode: str = "compact",
) -> dict[str, Any]:
    """Return a score set's variants in a calibrated functional class.

    Resolves the primary calibration (or ``calibration_urn``), then lists its
    variants from ``/score-calibrations/{urn}/variants`` (grouped by class id),
    optionally filtered to one ``classification`` (abnormal | normal |
    not_specified). Paged via offset/limit. ``full`` adds the calibration's
    threshold ladder (``calibration``) so the class ranges are visible.
    """
    score_set_urn = validate_score_set_urn(urn)
    if classification is not None and classification not in FUNCTIONAL_CLASSES:
        raise InvalidInputError(
            "Unknown classification; use one of allowed_values.",
            field="classification",
            allowed=FUNCTIONAL_CLASSES,
        )
    capped = _clamp(limit, 1, MAX_CLASSIFIED_LIMIT)
    if calibration_urn:
        calib = validate_urn(calibration_urn, "calibration", field="calibration_urn")
        calibration = await client.get_json(f"/score-calibrations/{calib}")
        owner = calibration.get("scoreSetUrn") if isinstance(calibration, dict) else None
        if owner and owner != score_set_urn:
            raise InvalidInputError(
                "calibration_urn belongs to a different score set than urn. Omit it to use "
                "the primary calibration, or pick one from get_score_set at "
                "response_mode='full'.",
                field="calibration_urn",
            )
    else:
        calibration = await client.get_json(
            f"/score-calibrations/score-set/{score_set_urn}/primary"
        )
    calib_urn = calibration.get("urn") if isinstance(calibration, dict) else None
    if not calib_urn:
        raise NotFoundError(
            f"No calibration for {score_set_urn}. Call get_score_set to confirm "
            "whether this score set carries any functional-classification thresholds."
        )
    id_to_class: dict[Any, dict[str, Any]] = {
        fc["id"]: fc
        for fc in calibration.get("functionalClassifications") or []
        if fc.get("id") is not None
    }
    groups = await client.get_json(f"/score-calibrations/{calib_urn}/variants")
    groups = groups if isinstance(groups, list) else [groups]
    variants: list[dict[str, Any]] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        fc = id_to_class.get(group.get("functionalClassificationId"), {})
        if classification is not None and fc.get("functionalClassification") != classification:
            continue
        for variant in group.get("variants") or []:
            variants.append(_shape_classified_variant(variant, fc))
    variants.sort(key=lambda v: v.get("variant_urn") or "")
    total = len(variants)
    page = variants[offset : offset + capped]
    payload = {
        "urn": score_set_urn,
        "calibration_urn": calib_urn,
        "calibration_title": calibration.get("title"),
        "classification": classification,
        "variants": page,
        **_page_block(total=total, returned=len(page), limit=capped, offset=offset),
    }
    if response_mode == "full":
        payload["calibration"] = shape_calibrations(
            [calibration], full=True, record_id_base=score_set_urn
        )[0]
    return payload

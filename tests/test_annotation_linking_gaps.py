"""Annotations the linker used to miss (xpteam-backend, 47 specs unlinked):
an annotated top-level `const`, an annotated inline route registration, several
`@spec:` tokens on one line, and a registered slug id reported as `token_shape`.
"""

from __future__ import annotations

import pytest
from fastmcp import Client

from livespec_mcp.domain.matcher import find_unknown_annotation_ids, parse_annotations
from livespec_mcp.server import mcp

from .conftest import requires_grammar

SLUG_A = "xrepo-login-returns-an-access-token"
SLUG_B = "xrepo-login-bad-credentials-answer-401"

ROUTES_TS = """\
import { Hono } from "hono";

/** @spec:be-integration-routes */
export const integrationRoutes = new Hono();

export const plainRoutes = new Hono();

/**
 * @spec:entitlements-cms-gate
 */
integrationRoutes.get("/", async (c) => {
  return c.json({ ok: true });
});

integrationRoutes.post("/plain", async (c) => c.json({}));
"""

AUTH_TS = f"""\
/**
 * @spec:{SLUG_A} @spec:{SLUG_B}
 */
export function login() {{
  return 1;
}}
"""


async def _spec(c: Client, spec_id: str) -> None:
    await c.call_tool("create_spec", {"spec_id": spec_id, "title": spec_id})


async def _linked(c: Client, spec_id: str) -> list[str]:
    out = (await c.call_tool("get_spec_implementation", {"spec_id": spec_id})).data
    return [s["qualified_name"] for s in out["symbols"]]


# ---- S3: every token on a line links (pure matcher) ----


def test_every_spec_token_on_a_line_links():
    ids = {SLUG_A, SLUG_B}
    hits = parse_annotations(f"@spec:{SLUG_A} @spec:{SLUG_B}", known_ids=ids)
    assert {h.spec_id for h in hits} == ids


def test_second_token_keeps_its_own_verb_and_confidence():
    hits = parse_annotations(
        "@spec:alpha-one:0.9 @tests:beta-two @not_spec:gamma-three @spec:gamma-three",
        known_ids={"alpha-one", "beta-two", "gamma-three"},
    )
    by_id = {h.spec_id: (h.relation, h.confidence) for h in hits}
    assert by_id == {"alpha-one": ("implements", 0.9), "beta-two": ("tests", 1.0)}


def test_unknown_id_is_reported_for_every_token_on_a_line():
    unknown = find_unknown_annotation_ids(f"@spec:{SLUG_A} @spec:missing-one", known_ids={SLUG_A})
    assert unknown == ["missing-one"]


# ---- S1 / S2 / S3 through the index ----


async def _index_routes(c: Client) -> None:
    await c.call_tool("index_project", {})
    await _spec(c, "be-integration-routes")
    await _spec(c, "entitlements-cms-gate")
    await c.call_tool("scan_spec_annotations", {})


@pytest.mark.asyncio
async def test_annotated_top_level_const_links(workspace):
    requires_grammar("typescript")
    (workspace / "routes.ts").write_text(ROUTES_TS)
    async with Client(mcp) as c:
        await _index_routes(c)
        assert await _linked(c, "be-integration-routes") == ["routes.integrationRoutes"]
        # An unannotated const stays plain (no symbol per const).
        syms = (await c.call_tool("find_symbol", {"query": "plainRoutes"})).data
        assert not syms.get("matches")


@pytest.mark.asyncio
async def test_annotated_inline_route_handler_links(workspace):
    requires_grammar("typescript")
    (workspace / "routes.ts").write_text(ROUTES_TS)
    async with Client(mcp) as c:
        await _index_routes(c)
        assert await _linked(c, "entitlements-cms-gate") == ["routes.integrationRoutes GET /"]
        # An unannotated registration gets no symbol.
        syms = (await c.call_tool("find_symbol", {"query": "integrationRoutes POST"})).data
        assert not syms.get("matches")


@pytest.mark.asyncio
async def test_two_tokens_on_one_line_link_through_the_index(workspace):
    requires_grammar("typescript")
    (workspace / "auth.ts").write_text(AUTH_TS)
    async with Client(mcp) as c:
        await c.call_tool("index_project", {})
        await _spec(c, SLUG_A)
        await _spec(c, SLUG_B)
        await c.call_tool("scan_spec_annotations", {})
        assert await _linked(c, SLUG_A) == ["auth.login"]
        assert await _linked(c, SLUG_B) == ["auth.login"]


# ---- S4: a registered slug id is not a token_shape finding ----


@pytest.mark.asyncio
async def test_registered_slug_id_is_not_token_shape(workspace):
    (workspace / "code.py").write_text(
        'def known():\n    """@spec:mcp-www-api-redirect"""\n\n\n'
        'def unknown():\n    """@spec:mcp-www-not-registered"""\n'
    )
    async with Client(mcp) as c:
        await c.call_tool("index_project", {})
        await _spec(c, "mcp-www-api-redirect")
        out = (await c.call_tool("scan_annotation_verbs", {})).data
        samples = [s for g in out["verb_groups"] for s in g["sample"]]
        assert out["total_findings"] == 1
        assert [s["qualified_name"] for s in samples] == ["code.unknown"]

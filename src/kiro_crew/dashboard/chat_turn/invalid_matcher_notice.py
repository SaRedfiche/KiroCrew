"""The session-start notice row for spec hooks Crew drops because it cannot read their matcher.

A tool-event spec hook whose matcher is outside the kinds Crew's conversion reads is
dropped whole (``agent_sdk/spec_hooks_matchers.py``); this owner names those hooks in one
``notice`` row per chat, as ``turn_spec_hooks`` names the too-long ones."""

from __future__ import annotations

import asyncio
import functools
from typing import TYPE_CHECKING

from kiro_crew.agent_sdk.spec_hooks import kas_hook_checkout, kas_session_folder, spec_project_dir
from kiro_crew.agent_sdk.spec_hooks_matchers import InvalidMatchers, invalid_matcher_spec_hooks
from kiro_crew.dashboard.chat_utils import SPEC_HOOKS_NOTICE_KIND
from kiro_crew.dashboard.session_notice_marks import _session_notice_is_new

if TYPE_CHECKING:
    from kiro_crew.dashboard.chat_runner import (
        DashboardState,
        _ChatSlot,
        append_and_surface,
        logger,
    )
    from kiro_crew.dashboard.chat_turn.deny_chokepoints import _redact_display_text
    from kiro_crew.dashboard.chat_turn.turn_spec_hooks import _OVERLONG_NOTICE_ENTRIES


def _shown_preview(text: str) -> str:
    """*text* redacted whole, then cut to 64 characters with a ``…`` where it was cut,
    so a cut cannot hide the part of a matcher that makes it unreadable."""
    text = _redact_display_text(text)
    return f"{text[:64]}…" if len(text) > 64 else text


def _invalid_matcher_hooks_notice(agent: str, found: InvalidMatchers) -> str:
    """The session-start notice for spec hooks dropped because Crew cannot read their matcher."""
    # circular import: agent imports hooks, which spec_hooks imports at load time.
    from kiro_crew.agent import _MAX_MATCHER_LEN

    shown = [
        f"{_shown_preview(hook.event)} matcher {_shown_preview(hook.matcher)}"
        for hook in found.hooks[:_OVERLONG_NOTICE_ENTRIES]
    ]
    text = "; ".join(shown)
    more = found.total - len(shown)
    if more > 0:
        text += f"; and {more} more"
    noun, them = ("hook does", "it") if found.total == 1 else ("hooks do", "them")
    reach = "it never runs" if found.total == 1 else "they never run"
    reach = reach if found.lifecycle else f"no tool call reaches {them}"
    lifecycle = (
        " A hook on an event without a tool call (such as SessionStart) reads no "
        "matcher: remove its matcher instead."
        if found.lifecycle
        else ""
    )
    return (
        f"ℹ Agent {agent}: {found.total} {noun} not run because Crew cannot read the "
        f"matcher ({text}), so {reach}. A matcher is read as a tool "
        "name or glob of letters, digits and _ . - * ?, or as @builtin, @<server> or "
        f"@<server>/<tool glob>, up to {_MAX_MATCHER_LEN} characters; a regular "
        "expression is not read. Rewrite a tool hook's matcher in one of those forms, "
        f"with one hook per tool where it named several.{lifecycle}"
    )


async def _surface_invalid_matcher_hooks(
    state: "DashboardState",
    slot: "_ChatSlot",
    agent: str,
    project_dir: str | None,
    session_key: str,
    *,
    kas_checkout: str | None = None,
    kas_folder: str | None = None,
    events: frozenset[str] | None = None,
) -> None:
    """One notice row naming the spec hooks dropped because Crew cannot read their matcher.

    Reads the spec :func:`_surface_overlong_hook_commands` reads. *events* limits the
    row to hooks on the events the session fires, so an observer-only backend does not
    blame the matcher of a ``preToolUse`` hook it would not run anyway. Best-effort: a
    spec that cannot be read renders no row rather than failing the turn.
    """
    by_session = {"session_key": session_key} if session_key else {}
    try:
        found = await asyncio.to_thread(
            functools.partial(
                invalid_matcher_spec_hooks,
                agent,
                project_dir,
                kas_checkout=kas_checkout,
                kas_folder=kas_folder,
                events=events,
                **by_session,
            )
        )
    except Exception:  # noqa: BLE001 - an informational row must never fail a turn
        logger.debug("spec hook matchers for %r could not be read", agent, exc_info=True)
        return
    if found.total:
        text = _redact_display_text(_invalid_matcher_hooks_notice(agent, found))
        if _session_notice_is_new(slot, text, project_dir, kas_checkout):
            append_and_surface(
                state,
                slot,
                "notice",
                text,
                "msg msg-info",
                meta={"kind": SPEC_HOOKS_NOTICE_KIND},
            )


async def _surface_client_invalid_matcher_hooks(
    state: "DashboardState",
    slot: "_ChatSlot",
    client: object,
    agent: str,
    session_key: str,
    *,
    events: frozenset[str] | None = None,
) -> None:
    """:func:`_surface_invalid_matcher_hooks` for the spec the session on *client* reads.

    The project directory and, on KAS, the folder are the ones the firing path reads
    (``spec_hooks.spec_project_dir``, ``kas_hook_checkout``, ``kas_session_folder``).
    """
    await _surface_invalid_matcher_hooks(
        state,
        slot,
        agent,
        spec_project_dir(client),
        session_key,
        kas_checkout=kas_hook_checkout(client),
        kas_folder=kas_session_folder(client),
        events=events,
    )

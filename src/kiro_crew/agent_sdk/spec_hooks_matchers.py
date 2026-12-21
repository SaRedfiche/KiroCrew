"""Spec hooks Crew leaves out because it cannot read their matcher.

A tool-event spec hook whose matcher is outside the kinds Crew's conversion reads
(:func:`kiro_crew.agent_sdk.spec_hooks._matcher_ok`) is dropped whole: running it
with no matcher would widen it to every tool. The object form drops it in
``spec_hooks._hook``, a hook document earlier in ``normalize_spec_hooks``. Both
write a gateway warning and an SEL row, and both report the drop to a
:class:`MatcherDrops` that the conversion keeps beside the hooks it returns, so the
session-start notice (:func:`invalid_matcher_spec_hooks`) names exactly the hooks
that conversion dropped, a cached one included, and never a second reading of the
spec.

This lives here, not in :mod:`kiro_crew.agent_sdk.spec_hooks`, only to keep that
module under its line cap. Its names are imported lazily, so this module has no
import-time dependency on its parent.
"""

from __future__ import annotations

import json
from typing import Any, NamedTuple

from kiro_crew.security import redact_credentials, redact_exfiltration_urls


class InvalidMatcherHook(NamedTuple):
    """A spec hook left out because Crew cannot read its matcher.

    ``event`` is the event or trigger as the spec spells it, ``matcher`` the matcher
    as written (a value that is not a string is shown as its JSON).
    """

    event: str
    matcher: str


class InvalidMatchers(NamedTuple):
    """The hooks the conversion dropped: ``total`` counts them all, ``hooks`` names the
    first :data:`_NAMED_MAX`, each field cut to :data:`_FIELD_MAX` characters. ``lifecycle``
    is true when any of them is on an event without a tool call (a document form
    ``SessionStart`` hook, say), where a matcher is never read."""

    hooks: list[InvalidMatcherHook]
    total: int
    lifecycle: bool = False


#: How many dropped hooks the conversion names; it counts the rest. The notice shows fewer.
_NAMED_MAX = 8
#: The longest event or matcher text the conversion keeps, cut after redaction (:func:`_kept`).
_FIELD_MAX = 1024


def _kept(text: str) -> str:
    """*text* redacted whole, then cut to :data:`_FIELD_MAX`: cutting first could keep
    the head of a credential too short for the notice's own redaction to match."""
    text, _ = redact_exfiltration_urls(text)
    text, _ = redact_credentials(text)
    return text[:_FIELD_MAX]


def _shown(matcher: object) -> str:
    if isinstance(matcher, str):
        return _kept(matcher)
    return _kept(json.dumps(matcher, ensure_ascii=False, default=str))


def _command_ok(command: object) -> bool:
    # circular import: agent imports hooks, which spec_hooks imports at load time.
    from kiro_crew.agent_sdk.spec_hooks import _MAX_COMMAND_LEN

    # ``_hook`` rejects these for their command before it reads the matcher.
    return isinstance(command, str) and bool(command.strip()) and len(command) <= _MAX_COMMAND_LEN


class MatcherDrops:
    """The hooks one conversion dropped for their matcher alone, kept with its result.

    :meth:`add` is called where the conversion drops a hook, so the record is the
    conversion's own and the cache returns it with the hooks. Memory is bounded by
    :data:`_NAMED_MAX` records per hook event plus a count per event, however many
    hooks a spec drops; :meth:`result` then names the first :data:`_NAMED_MAX`
    for the events a session fires.
    """

    def __init__(self) -> None:
        self._named: list[tuple[str, InvalidMatcherHook]] = []
        self._count: dict[str, int] = {}

    def add(self, written: object, matcher: object, event: str) -> None:
        """Record one dropped hook: its event as the spec spells it, its matcher as
        written, and the hook event Crew reads it as (``spec_hooks._TOOL_EVENTS``)."""
        self._count[event] = self._count.get(event, 0) + 1
        if self._count[event] <= _NAMED_MAX:
            self._named.append((event, InvalidMatcherHook(_kept(str(written)), _shown(matcher))))

    def add_documents(
        self, dropped: list[tuple[int, object, dict]], position: int, running: int
    ) -> None:
        """Record the documents only their matcher dropped, up to document *position*.

        *dropped* is what ``normalize_spec_hooks`` reported, in order, each with the
        number of documents kept before it; the ones reported for *position* or
        earlier are taken off the list. *running* is how many hooks the conversion
        has built so far: a document met at the cap is not read, so it is not named,
        and a document the conversion would drop for another reason first (disabled,
        confirm-gated, an event no Crew hook runs, an unusable command) is not
        blamed on its matcher.
        """
        # circular import: agent imports hooks, which spec_hooks imports at load time.
        from kiro_crew.agent import _event_for_hook_trigger
        from kiro_crew.agent_sdk.spec_hooks import _MAX_SPEC_HOOKS, _OBJECT_EVENT_TO_HOOK_EVENT

        while dropped and dropped[0][0] <= position:
            _, written, doc = dropped.pop(0)
            action = doc.get("action")
            event = _OBJECT_EVENT_TO_HOOK_EVENT.get(
                _event_for_hook_trigger(doc.get("trigger")) or ""
            )
            if (
                running < _MAX_SPEC_HOOKS
                and event is not None
                and doc.get("enabled") is not False
                and doc.get("confirm") is not True
                and isinstance(action, dict)
                and action.get("type") == "command"
                and _command_ok(action.get("command"))
            ):
                self.add(written, doc["matcher"], event)

    def result(self, events: frozenset[str] | None = None) -> InvalidMatchers:
        """The dropped hooks as the notice names them.

        *events*, when given, are the hook events the session fires (an observer-only
        backend fires ``spec_hooks.OBSERVER_HOOK_EVENTS``): a hook on another event is
        not named, though the conversion counted it toward its cap. The notice never
        blames the matcher for a hook that a readable matcher would not make run.
        """
        # circular import: see add_documents.
        from kiro_crew.agent_sdk.spec_hooks import _TOOL_EVENTS

        fired = [event for event in self._count if events is None or event in events]
        hooks = [hook for event, hook in self._named if event in fired]
        return InvalidMatchers(
            hooks[:_NAMED_MAX],
            sum(self._count[event] for event in fired),
            any(event not in _TOOL_EVENTS for event in fired),
        )


def invalid_matcher_spec_hooks(
    agent_id: str,
    project_dir: str | None = None,
    *,
    session_key: str = "",
    kas_checkout: str | None = None,
    kas_folder: str | None = None,
    events: frozenset[str] | None = None,
) -> InvalidMatchers:
    """The active spec's hooks that do not run because Crew cannot read their matcher.

    For the session-start notice. Reads the spec
    :func:`~kiro_crew.agent_sdk.spec_hooks.overlong_spec_hook_commands` reads,
    *kas_checkout* and *kas_folder* included; raises when it cannot be read. Takes
    the drops from the conversion that loaded the spec's hooks
    (:func:`~kiro_crew.agent_sdk.spec_hooks._convert`), so it names what that
    conversion dropped. *events* limits the names to the hook events the session
    fires (:meth:`MatcherDrops.result`).
    """
    # circular import: see MatcherDrops.add_documents.
    from kiro_crew.agent_sdk.spec_hooks import _agent_spec, _convert_with_drops

    spec: dict[str, Any] = _agent_spec(
        agent_id, project_dir, session_key, kas_checkout=kas_checkout, kas_folder=kas_folder
    )
    return _convert_with_drops(agent_id, spec).matcher_drops.result(events)

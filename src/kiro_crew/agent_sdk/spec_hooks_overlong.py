"""Spec hooks that do not run because their command is too long.

The conversion (:mod:`kiro_crew.agent_sdk.spec_hooks`) drops an object-form hook whose
command is over the limit the shell gate scans, and the document validator drops a
hook document over its payload cap; :func:`overlong_spec_hook_commands` names them
for the session-start notice. Cut out of that module only to keep it under its line
cap, which re-exports these names. Their seams on it are imported at call time, so
this module has no import-time dependency on its parent.
"""

from __future__ import annotations

from typing import Any, NamedTuple


class OverlongHookCommand(NamedTuple):
    """A spec hook that does not run because its command is over a length limit.

    ``event`` is the event or trigger as the spec spells it, ``matcher`` its
    matcher ("" when none), ``length`` the command's length in characters and
    ``limit`` the bound it passed: :data:`_MAX_COMMAND_LEN` for the object form,
    the document validator's payload cap for a hook document. ``windows`` marks
    an object-form hook kept on Windows that is longer than cmd.exe runs
    (:func:`~kiro_crew.agent_sdk.spec_hooks._windows_command_limit`, both counted in UTF-16 units): it stays in
    the conversion, so what reads that sees it as before, but it never starts.
    """

    event: str
    matcher: str
    length: int
    limit: int
    windows: bool = False


def _overlong_reason(matcher: object, length: int, limit: int) -> str:
    """The log reason for a command over the limit, naming the fix."""
    from kiro_crew.agent_sdk.spec_hooks import _diagnostic  # circular import: see the module doc

    shown = _diagnostic(matcher) if isinstance(matcher, str) and matcher else "none"
    return (
        f"command is {length:,} characters (matcher {shown}), over the "
        f"{limit:,}-character limit; put the logic in a script file "
        "and call that script from the hook"
    )


def _overlong_commands(spec: dict[str, Any]) -> list[OverlongHookCommand]:
    """The spec's hooks that do not run only because their command is too long.

    Reads either shape (see :mod:`kiro_crew.agent_sdk.spec_hooks`). An entry with an unknown event
    or trigger is left out, since it is dropped for that reason first.
    """
    # circular import: agent imports hooks, which spec_hooks imports at load time.
    from kiro_crew.agent import (
        _KAS_TRIGGER_CANONICAL,
        _MAX_HOOK_PAYLOAD_LEN,
        _MAX_SPEC_HOOK_DOCUMENTS,
        _event_for_hook_trigger,
    )
    from kiro_crew.agent_sdk.spec_hooks import (
        _MAX_COMMAND_LEN,
        _OBJECT_EVENT_TO_HOOK_EVENT,
        _TOOL_EVENTS,
        _matcher_ok,
        _utf16_units,
        _windows_command_limit,
    )

    value = spec.get("hooks")
    found: list[OverlongHookCommand] = []
    windows_limit = _windows_command_limit()
    if isinstance(value, dict):
        for key, entries in value.items():
            event = _OBJECT_EVENT_TO_HOOK_EVENT.get(key) if isinstance(key, str) else None
            if event is None or not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                command = entry.get("command")
                if not isinstance(command, str):
                    continue
                matcher = entry.get("matcher") if event in _TOOL_EVENTS else None
                shown = matcher if isinstance(matcher, str) else ""
                if len(command) > _MAX_COMMAND_LEN:
                    found.append(OverlongHookCommand(key, shown, len(command), _MAX_COMMAND_LEN))
                elif (
                    windows_limit is not None
                    and command.strip()
                    and (matcher is None or _matcher_ok(matcher))
                    and _utf16_units(command) > windows_limit
                ):
                    # Only a hook :func:`_hook` keeps, so one it drops keeps its own reason.
                    found.append(
                        OverlongHookCommand(
                            key, shown, _utf16_units(command), windows_limit, windows=True
                        )
                    )
    elif isinstance(value, list):
        # The normalizer's own document slice and trigger aliases, so a hook it
        # would drop for another reason is not blamed on its length.
        for doc in value[:_MAX_SPEC_HOOK_DOCUMENTS]:
            if not isinstance(doc, dict):
                continue
            trigger = doc.get("trigger")
            canonical = (
                _KAS_TRIGGER_CANONICAL.get(trigger.lower()) if isinstance(trigger, str) else None
            )
            action = doc.get("action")
            if (
                not isinstance(action, dict)
                or action.get("type") != "command"
                or not _event_for_hook_trigger(canonical)
            ):
                continue
            command = action.get("command")
            # The normalizer drops a document over its payload cap before
            # :func:`_hook` sees it, so the document's own cap is the limit here.
            if isinstance(command, str) and len(command) > _MAX_HOOK_PAYLOAD_LEN:
                matcher = doc.get("matcher")
                found.append(
                    OverlongHookCommand(
                        str(trigger),
                        matcher if isinstance(matcher, str) else "",
                        len(command),
                        _MAX_HOOK_PAYLOAD_LEN,
                    )
                )
    return found


def overlong_spec_hook_commands(
    agent_id: str,
    project_dir: str | None = None,
    *,
    session_key: str = "",
    kas_checkout: str | None = None,
    kas_folder: str | None = None,
) -> list[OverlongHookCommand]:
    """The active spec's hooks that do not run because their command is too long.

    For the session-start notice. Reads the spec :func:`~kiro_crew.agent_sdk.spec_hooks.crew_fired_spec_hooks`
    reads, *kas_checkout* and *kas_folder* included (:func:`~kiro_crew.agent_sdk.spec_hooks._agent_spec`); raises
    when it cannot be read.
    """
    from kiro_crew.agent_sdk.spec_hooks import _agent_spec  # circular import: see the module doc

    spec = _agent_spec(
        agent_id, project_dir, session_key, kas_checkout=kas_checkout, kas_folder=kas_folder
    )
    return _overlong_commands(spec)

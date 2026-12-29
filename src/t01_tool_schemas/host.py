"""Host-side Tool Gatekeeper, Schema Validator, and Structured `is_error` Dispatcher.

Core security & reliability rule (T01):
- The LLM NEVER executes code directly; it only emits a proposed `{name, arguments}` call.
- `ToolHost` enforces three deterministic checks before returning a result:
  1. Allow-list check: rejects unknown/hallucinated tool names (`UNKNOWN_TOOL`).
  2. Strict schema check: validates `arguments` against the tool's Pydantic v2 contract
     (`extra="forbid"`, strict types, regex patterns, numeric bounds) BEFORE calling the handler.
  3. Domain execution wrapper: catches `ToolDomainError` (e.g., `ISSUE_NOT_FOUND`) and returns
     a structured `is_error=True` envelope with actionable `how_to_fix` guidance so the model
     can self-correct or report honestly without crashing the host process.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from src.t01_tool_schemas.tools import ISSUE_TRACKER_TOOLS, ToolDomainError, ToolSpec


@dataclass(frozen=True)
class ToolCallProposal:
    call_id: str
    name: str
    arguments: Any


@dataclass(frozen=True)
class ToolExecutionResult:
    call_id: str
    tool_name: str
    is_error: bool
    host_validation_passed: bool
    handler_executed: bool
    error_code: str | None = None
    message: str | None = None
    how_to_fix: str | None = None
    data: dict[str, Any] | None = None

    def to_model_payload(self) -> dict[str, Any]:
        """MCP-style structured tool response returned to the model."""
        if self.is_error:
            return {
                "is_error": True,
                "error_code": self.error_code,
                "message": self.message,
                "how_to_fix": self.how_to_fix,
            }
        return {
            "is_error": False,
            "data": self.data,
        }

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "tool_name": self.tool_name,
            "is_error": self.is_error,
            "host_validation_passed": self.host_validation_passed,
            "handler_executed": self.handler_executed,
            "error_code": self.error_code,
            "message": self.message,
            "how_to_fix": self.how_to_fix,
            "data": self.data,
        }


@dataclass
class ToolHost:
    """Host runtime managing tool registration, validation, and safe execution."""

    tools: tuple[ToolSpec, ...] = ISSUE_TRACKER_TOOLS
    audit_log: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._registry: dict[str, ToolSpec] = {t.name: t for t in self.tools}

    @property
    def registered_tool_names(self) -> list[str]:
        return sorted(self._registry.keys())

    def export_mcp_tools(self) -> list[dict[str, Any]]:
        return [t.to_mcp_tool_schema() for t in self.tools]

    def export_gemini_declarations(self) -> list[dict[str, Any]]:
        return [t.to_gemini_function_declaration() for t in self.tools]

    def execute_proposed_call(self, proposal: ToolCallProposal) -> ToolExecutionResult:
        """Validate and (if valid) execute a single model-proposed tool call."""
        spec = self._registry.get(proposal.name)

        # Gate 1: Allow-list check
        if spec is None:
            res = ToolExecutionResult(
                call_id=proposal.call_id,
                tool_name=proposal.name,
                is_error=True,
                host_validation_passed=False,
                handler_executed=False,
                error_code="UNKNOWN_TOOL",
                message=f"Tool '{proposal.name}' is not registered on this host.",
                how_to_fix=f"Choose one of the registered tools: {self.registered_tool_names}.",
            )
            self._record(proposal, res)
            return res

        # Gate 2: Must be a JSON object dictionary
        if not isinstance(proposal.arguments, dict):
            res = ToolExecutionResult(
                call_id=proposal.call_id,
                tool_name=proposal.name,
                is_error=True,
                host_validation_passed=False,
                handler_executed=False,
                error_code="SCHEMA_VALIDATION_ERROR",
                message=(
                    f"Invalid arguments type for '{proposal.name}': expected JSON object/dict, "
                    f"got {type(proposal.arguments).__name__}."
                ),
                how_to_fix=spec.remediation_hint,
            )
            self._record(proposal, res)
            return res

        # Gate 3: Strict Pydantic v2 schema validation BEFORE handler runs
        try:
            validated_input = spec.input_model.model_validate(proposal.arguments)
        except ValidationError as exc:
            compact_errors = "; ".join(
                f"field '{'.'.join(str(p) for p in err['loc'])}' (received {err.get('input')!r}): {err['msg']}"
                for err in exc.errors()
            )
            res = ToolExecutionResult(
                call_id=proposal.call_id,
                tool_name=proposal.name,
                is_error=True,
                host_validation_passed=False,
                handler_executed=False,
                error_code="SCHEMA_VALIDATION_ERROR",
                message=f"Schema validation failed for '{proposal.name}': {compact_errors}",
                how_to_fix=spec.remediation_hint,
            )
            self._record(proposal, res)
            return res

        # Gate 4: Execute handler and convert expected domain errors into structured `is_error=True`
        try:
            output_data = spec.handler(validated_input)
            res = ToolExecutionResult(
                call_id=proposal.call_id,
                tool_name=proposal.name,
                is_error=False,
                host_validation_passed=True,
                handler_executed=True,
                data=output_data,
            )
        except ToolDomainError as dom_exc:
            res = ToolExecutionResult(
                call_id=proposal.call_id,
                tool_name=proposal.name,
                is_error=True,
                host_validation_passed=True,
                handler_executed=True,
                error_code=dom_exc.error_code,
                message=dom_exc.message,
                how_to_fix=dom_exc.remediation,
            )

        self._record(proposal, res)
        return res

    def _record(self, proposal: ToolCallProposal, result: ToolExecutionResult) -> None:
        self.audit_log.append(
            {
                "proposed_call": {
                    "call_id": proposal.call_id,
                    "name": proposal.name,
                    "arguments": proposal.arguments,
                },
                "host_result": result.to_audit_dict(),
            }
        )

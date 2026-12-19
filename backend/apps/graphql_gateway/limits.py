"""
Request and response budgets for the GraphQL gateway.

Queries are checked before they are forwarded to any subgraph. Every limit is a
Django setting, and the error returned to the client names the limit without
echoing anything internal.
"""

import hashlib
import json
import logging
from typing import Any, Dict, Optional, Tuple

from django.conf import settings
from graphql.language.ast import (
    DocumentNode,
    FieldNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    IntValueNode,
    OperationDefinitionNode,
    VariableNode,
)

logger = logging.getLogger(__name__)

DEFAULT_LIMITS = {
    "GRAPHQL_MAX_QUERY_LENGTH": 10_000,
    "GRAPHQL_MAX_DEPTH": 10,
    "GRAPHQL_MAX_COMPLEXITY": 1_000,
    "GRAPHQL_MAX_INTROSPECTION_DEPTH": 20,
    "GRAPHQL_MAX_VARIABLES_BYTES": 16_384,
    "GRAPHQL_MAX_RESPONSE_BYTES": 1_048_576,
}

# Arguments that say how many items a field may return.
PAGE_ARGUMENTS = ("first", "last", "limit")

# Root fields of schema introspection. Everything under them is metadata, so it
# is bounded by its own depth limit and does not use up the complexity budget.
INTROSPECTION_FIELDS = ("__schema", "__type")


class GraphQLLimitError(Exception):
    """A request or response went over one of the gateway budgets."""

    def __init__(self, code: str, message: str, limit: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.limit = limit

    def as_response(self) -> Dict[str, Any]:
        extensions: Dict[str, Any] = {"code": self.code}
        if self.limit is not None:
            extensions["limit"] = self.limit
        return {"errors": [{"message": self.message, "extensions": extensions}]}


def log_rejected_query(query: str, error: GraphQLLimitError) -> None:
    """
    Record a rejected request so the limits can be tuned. The query text can
    carry user data, so only its length and a short hash are logged.
    """
    logger.warning(
        "GraphQL query rejected: code=%s limit=%s length=%d fingerprint=%s",
        error.code,
        error.limit,
        len(query),
        hashlib.sha256(query.encode("utf-8")).hexdigest()[:12],
    )


def get_limit(name: str) -> int:
    return getattr(settings, name, DEFAULT_LIMITS[name])


def _json_size(value: Any) -> int:
    return len(json.dumps(value).encode("utf-8"))


def check_query_length(query: str) -> None:
    """Runs before parsing, so an oversized document costs nothing."""
    limit = get_limit("GRAPHQL_MAX_QUERY_LENGTH")
    if len(query) > limit:
        raise GraphQLLimitError(
            "QUERY_TOO_LONG", f"Query length exceeds limit of {limit}", limit
        )


def check_variables(variables: Any) -> None:
    if variables is None:
        return
    if not isinstance(variables, dict):
        raise GraphQLLimitError("BAD_VARIABLES", "Variables must be a JSON object")
    limit = get_limit("GRAPHQL_MAX_VARIABLES_BYTES")
    if _json_size(variables) > limit:
        raise GraphQLLimitError(
            "VARIABLES_TOO_LARGE", f"Variables exceed limit of {limit} bytes", limit
        )


def check_response(result: Dict[str, Any]) -> None:
    limit = get_limit("GRAPHQL_MAX_RESPONSE_BYTES")
    if _json_size(result) > limit:
        raise GraphQLLimitError(
            "RESPONSE_TOO_LARGE", f"Response exceeds limit of {limit} bytes", limit
        )


class _Analyzer:
    """
    Walks one operation, following fragments. A field costs 1, and the cost of
    its children is multiplied by its page size argument. Introspection fields
    cost nothing and use ``GRAPHQL_MAX_INTROSPECTION_DEPTH`` instead of the
    normal depth limit. The walk stops at the first limit it crosses.
    """

    def __init__(self, fragments, variables: Dict[str, Any]):
        self.fragments = fragments
        self.variables = variables
        self.max_depth = get_limit("GRAPHQL_MAX_DEPTH")
        self.max_complexity = get_limit("GRAPHQL_MAX_COMPLEXITY")
        self.max_introspection_depth = get_limit("GRAPHQL_MAX_INTROSPECTION_DEPTH")
        # (Fragment name, inside introspection) -> (levels, cost). Without
        # this, fragments that spread each other several times take
        # exponential time.
        self.seen: Dict[Tuple[str, bool], Tuple[int, int]] = {}
        self.open_fragments: set = set()

    def depth_limit(self, introspection: bool) -> int:
        return self.max_introspection_depth if introspection else self.max_depth

    def too_deep(self, limit: int) -> GraphQLLimitError:
        return GraphQLLimitError(
            "QUERY_TOO_DEEP", f"Query depth exceeds limit of {limit}", limit
        )

    def check_cost(self, cost: int) -> int:
        if cost > self.max_complexity:
            raise GraphQLLimitError(
                "QUERY_TOO_COMPLEX",
                f"Query complexity exceeds limit of {self.max_complexity}",
                self.max_complexity,
            )
        return cost

    def page_size(self, field: FieldNode) -> int:
        size = 1
        for argument in field.arguments or ():
            if argument.name.value not in PAGE_ARGUMENTS:
                continue
            value: Any = None
            if isinstance(argument.value, IntValueNode):
                value = int(argument.value.value)
            elif isinstance(argument.value, VariableNode):
                value = self.variables.get(argument.value.name.value)
            if isinstance(value, int):
                size = max(size, value)
        return size

    def measure(
        self, selection_set, depth: int, introspection: bool = False
    ) -> Tuple[int, int]:
        """
        Returns (field levels, cost) of a selection set whose parent sits at
        ``depth``. The operation itself is depth 1. ``introspection`` is true
        below a ``__schema`` or ``__type`` field.
        """
        levels = 0
        cost = 0
        if selection_set is None:
            return levels, cost
        for selection in selection_set.selections:
            if isinstance(selection, FieldNode):
                inside = introspection or selection.name.value in INTROSPECTION_FIELDS
                if depth + 1 > self.depth_limit(inside):
                    raise self.too_deep(self.depth_limit(inside))
                below, child_cost = self.measure(
                    selection.selection_set, depth + 1, inside
                )
                levels = max(levels, below + 1)
                if not inside:
                    cost += 1 + self.page_size(selection) * child_cost
            else:
                if isinstance(selection, FragmentSpreadNode):
                    below, child_cost = self.fragment(
                        selection.name.value, depth, introspection
                    )
                else:  # inline fragment
                    below, child_cost = self.measure(
                        selection.selection_set, depth, introspection
                    )
                levels = max(levels, below)
                cost += child_cost
            self.check_cost(cost)
        return levels, cost

    def fragment(
        self, name: str, depth: int, introspection: bool = False
    ) -> Tuple[int, int]:
        key = (name, introspection)
        if key in self.seen:
            levels, cost = self.seen[key]
            if depth + levels > self.depth_limit(introspection):
                raise self.too_deep(self.depth_limit(introspection))
            return levels, cost
        if name in self.open_fragments:
            raise GraphQLLimitError("FRAGMENT_CYCLE", "Query fragments form a cycle")
        definition = self.fragments.get(name)
        if definition is None:
            return 0, 0  # Unknown fragment: the subgraph reports it.
        self.open_fragments.add(name)
        result = self.measure(definition.selection_set, depth, introspection)
        self.open_fragments.discard(name)
        self.seen[key] = result
        return result


def check_document(document: DocumentNode, variables: Optional[Dict] = None) -> None:
    """Reject a parsed document that is too deep or too expensive."""
    fragments = {
        definition.name.value: definition
        for definition in document.definitions
        if isinstance(definition, FragmentDefinitionNode)
    }
    total = 0
    for definition in document.definitions:
        if not isinstance(definition, OperationDefinitionNode):
            continue
        values = {
            item.variable.name.value: int(item.default_value.value)
            for item in definition.variable_definitions or ()
            if isinstance(item.default_value, IntValueNode)
        }
        values.update(variables or {})
        analyzer = _Analyzer(fragments, values)
        total += analyzer.measure(definition.selection_set, 1)[1]
        analyzer.check_cost(total)

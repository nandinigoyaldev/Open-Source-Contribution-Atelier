"""
Known-answer tests for the query depth and complexity analyzer.
"""

import logging

from django.test import SimpleTestCase, override_settings
from graphql import parse
from graphql.language.ast import FragmentDefinitionNode

from apps.graphql_gateway import limits
from apps.graphql_gateway.limits import GraphQLLimitError, check_document


def nested(levels: int) -> str:
    """A query whose deepest field sits ``levels`` fields below the operation."""
    names = [f"f{i}" for i in range(levels)]
    return "query { " + " { ".join(names) + " }" * (levels - 1) + " }"


def measure(query: str, variables=None):
    """Returns (field levels, cost) of the first operation."""
    document = parse(query)
    fragments = {
        definition.name.value: definition
        for definition in document.definitions
        if isinstance(definition, FragmentDefinitionNode)
    }
    analyzer = limits._Analyzer(fragments, variables or {})
    operation = document.definitions[0]
    return analyzer.measure(operation.selection_set, 1)  # type: ignore[attr-defined]


def rejection(query: str, variables=None) -> GraphQLLimitError:
    try:
        check_document(parse(query), variables)
    except GraphQLLimitError as error:
        return error
    raise AssertionError("query was accepted")


class CostTests(SimpleTestCase):
    def test_single_field_costs_one(self):
        self.assertEqual(measure("query { me }"), (1, 1))

    def test_siblings_add_up(self):
        self.assertEqual(measure("query { a b c }"), (1, 3))

    def test_plain_nesting_adds_one_per_level(self):
        self.assertEqual(measure("query { a { b { c } } }"), (3, 3))

    def test_page_size_multiplies_children_only(self):
        # 1 + 20 * (id + title)
        self.assertEqual(measure("query { modules(limit: 20) { id title } }"), (2, 41))

    def test_page_sizes_multiply_through_nesting(self):
        query = "query { a(first: 10) { b(last: 5) { c } } }"
        # c = 1, b = 1 + 5 * 1 = 6, a = 1 + 10 * 6 = 61
        self.assertEqual(measure(query), (3, 61))

    def test_page_size_from_variable_and_default(self):
        query = "query Q($n: Int) { modules(limit: $n) { id } }"
        self.assertEqual(measure(query, {"n": 7}), (2, 8))
        self.assertEqual(measure(query, {}), (2, 2))

    def test_inline_and_named_fragments_cost_like_their_fields(self):
        query = """
        query { a { ...F ... on T { y } } }
        fragment F on T { x }
        """
        self.assertEqual(measure(query), (2, 3))

    def test_unknown_fragment_is_free(self):
        self.assertEqual(measure("query { a { ...Missing } }"), (1, 1))


class DepthBoundaryTests(SimpleTestCase):
    def test_depth_limit_is_inclusive(self):
        # The operation is depth 1, so 9 field levels reach depth 10.
        check_document(parse(nested(9)))

    def test_one_level_over_the_limit_is_rejected(self):
        error = rejection(nested(10))
        self.assertEqual(error.code, "QUERY_TOO_DEEP")
        self.assertEqual(error.limit, 10)

    @override_settings(GRAPHQL_MAX_DEPTH=3)
    def test_limit_follows_settings(self):
        check_document(parse(nested(2)))
        self.assertEqual(rejection(nested(3)).code, "QUERY_TOO_DEEP")

    @override_settings(GRAPHQL_MAX_DEPTH=4)
    def test_depth_through_fragments_counts_from_the_spread(self):
        accepted = "query { a { ...F } } fragment F on T { b { c } }"  # a b c = 3 + op
        check_document(parse(accepted))
        rejected = "query { a { ...F } } fragment F on T { b { c { d } } }"
        self.assertEqual(rejection(rejected).code, "QUERY_TOO_DEEP")


class ComplexityBoundaryTests(SimpleTestCase):
    @override_settings(GRAPHQL_MAX_COMPLEXITY=41)
    def test_cost_at_the_limit_is_accepted(self):
        check_document(parse("query { modules(limit: 20) { id title } }"))

    @override_settings(GRAPHQL_MAX_COMPLEXITY=41)
    def test_cost_one_over_the_limit_is_rejected(self):
        error = rejection("query { modules(limit: 21) { id title } }")  # 1+21*2=43
        self.assertEqual(error.code, "QUERY_TOO_COMPLEX")
        self.assertEqual(error.limit, 41)

    @override_settings(GRAPHQL_MAX_COMPLEXITY=41)
    def test_exactly_limit_plus_one(self):
        # 1 + 20 * 2 + 1 sibling = 42
        error = rejection("query { modules(limit: 20) { id title } me }")
        self.assertEqual(error.code, "QUERY_TOO_COMPLEX")

    @override_settings(GRAPHQL_MAX_COMPLEXITY=10)
    def test_cost_is_summed_across_operations(self):
        query = "query A { a b c d e f } query B { a b c d e f }"
        self.assertEqual(rejection(query).code, "QUERY_TOO_COMPLEX")


class AliasTests(SimpleTestCase):
    def test_aliases_are_costed_like_separate_fields(self):
        aliases = " ".join(f"a{i}: modules(limit: 100) {{ id }}" for i in range(9))
        # each alias: 1 + 100 * 1 = 101
        self.assertEqual(measure(f"query {{ {aliases} }}"), (2, 9 * 101))

    def test_alias_flood_is_rejected(self):
        aliases = " ".join(f"a{i}: modules(limit: 100) {{ id }}" for i in range(11))
        # 11 * 101 = 1111 > 1000
        self.assertEqual(rejection(f"query {{ {aliases} }}").code, "QUERY_TOO_COMPLEX")

    @override_settings(GRAPHQL_MAX_COMPLEXITY=50)
    def test_many_cheap_aliases_trip_the_budget(self):
        aliases = " ".join(f"a{i}: me" for i in range(51))
        self.assertEqual(rejection(f"query {{ {aliases} }}").code, "QUERY_TOO_COMPLEX")


class FragmentTests(SimpleTestCase):
    def test_direct_self_cycle_is_rejected(self):
        query = "query { a { ...A } } fragment A on T { b { ...A } }"
        self.assertEqual(rejection(query).code, "FRAGMENT_CYCLE")

    def test_indirect_cycle_is_rejected(self):
        query = """
        query { a { ...A } }
        fragment A on T { ...B }
        fragment B on T { ...C }
        fragment C on T { ...A }
        """
        self.assertEqual(rejection(query).code, "FRAGMENT_CYCLE")

    def test_reusing_a_fragment_is_not_a_cycle(self):
        query = "query { a { ...F } b { ...F } } fragment F on T { x }"
        self.assertEqual(measure(query), (2, 4))


class IntrospectionTests(SimpleTestCase):
    TYPE_REF = """
    fragment TypeRef on __Type { kind name ofType { kind name ofType { kind name
      ofType { kind name ofType { kind name ofType { kind name ofType { kind name
      ofType { kind name } } } } } } } }
    """
    INTROSPECTION = """
    query IntrospectionQuery {
      __schema {
        queryType { name }
        types { ...FullType }
        directives { name args { ...InputValue } }
      }
    }
    fragment FullType on __Type {
      kind name
      fields(includeDeprecated: true) { name args { ...InputValue } type { ...TypeRef } }
      inputFields { ...InputValue }
      interfaces { ...TypeRef }
      enumValues(includeDeprecated: true) { name }
      possibleTypes { ...TypeRef }
    }
    fragment InputValue on __InputValue { name type { ...TypeRef } defaultValue }
    """ + TYPE_REF

    def test_standard_introspection_query_is_accepted(self):
        check_document(parse(self.INTROSPECTION))

    def test_introspection_costs_nothing(self):
        self.assertEqual(measure(self.INTROSPECTION)[1], 0)

    def test_introspection_does_not_hide_regular_fields_cost(self):
        query = "query { __schema { types { name } } modules(limit: 5) { id } }"
        self.assertEqual(measure(query)[1], 6)

    @override_settings(GRAPHQL_MAX_INTROSPECTION_DEPTH=3)
    def test_introspection_depth_limit_is_enforced_and_configurable(self):
        check_document(parse("query { __schema { types } }"))
        error = rejection("query { __schema { types { name } } }")
        self.assertEqual(error.code, "QUERY_TOO_DEEP")
        self.assertEqual(error.limit, 3)

    def test_introspection_limit_does_not_loosen_regular_depth(self):
        # Depth 3 is fine under __schema but regular fields keep the normal limit.
        check_document(
            parse("query { __schema { a { b { c { d { e { f { g { h } } } } } } } } }")
        )
        self.assertEqual(rejection(nested(10)).code, "QUERY_TOO_DEEP")

    def test_typename_is_an_ordinary_field(self):
        self.assertEqual(measure("query { __typename }"), (1, 1))


class LoggingTests(SimpleTestCase):
    def test_rejection_is_logged_without_the_query_text(self):
        error = GraphQLLimitError("QUERY_TOO_DEEP", "too deep", 10)
        with self.assertLogs(limits.logger, level=logging.WARNING) as captured:
            limits.log_rejected_query("query { secretField }", error)
        line = captured.output[0]
        self.assertIn("code=QUERY_TOO_DEEP", line)
        self.assertIn("limit=10", line)
        self.assertIn("length=21", line)
        self.assertNotIn("secretField", line)

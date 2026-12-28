"""Credentials are judged the same way whatever file they land in.

Found by running Sentinel against a README holding `amz_key="<29 chars>"`:
the review came back `Risk: LOW - No security issues detected`. Markdown was
never excluded from the scan - its added lines go into the same blob as every
other non-Python file. The gap was in the rules. SecurityService recognised a
credential only when the name was spelled exactly `api_key`/`password` or the
value carried a vendor prefix (`sk-`, `AKIA`), and ASTSecurityService
deliberately excludes the generic word `key` from its name list.

So `amz_key` was missed by both, and since the AST engine withholds the files
it claims from the regex engine, a .py file with the same line was reported by
nothing at all.
"""

from sentinel.domain.services.ast_security_service import ASTSecurityService
from sentinel.domain.services.security_service import SecurityService
from sentinel.domain.value_objects.severity_level import SeverityLevel

README = '# test-repo\n\namz_key="kduagfbiuaegfjgvaeksufhioavep"\n'


def regex_rules(code: str) -> set[str]:
    return {finding.rule for finding in SecurityService().analyze(code)["findings"]}


def ast_rules(source: str) -> set[str]:
    return {finding.rule for finding in (ASTSecurityService().analyze_source(source, "x.py") or [])}


# --- the reported case ------------------------------------------------------


def test_the_readme_that_reported_low_now_reports_a_secret():
    result = SecurityService().analyze(README)

    assert result["severity"] == SeverityLevel.HIGH
    assert "opaque_credential_assignment" in {f.rule for f in result["findings"]}


def test_the_same_line_in_a_python_file_is_caught_too():
    """The engines must agree. A .py file is withheld from the regex engine,
    so a gap here is a gap in the only engine that looks at it."""
    assert "hardcoded_secret" in ast_rules('amz_key = "kduagfbiuaegfjgvaeksufhioavep"\n')


# --- generic names need the value to carry the evidence ---------------------


def test_a_generic_key_name_alone_is_not_a_finding():
    """sort_key/cache_key/primary_key are not credentials. Flagging them is how
    a security tool teaches people to ignore it."""
    for line in (
        'sort_key = "name"',
        'cache_key = "user_profile_cache"',
        'primary_key = "id"',
        'sort_key = "createdatdescending"',
    ):
        assert regex_rules(line) == set(), line
        assert ast_rules(line + "\n") == set(), line


def test_the_credential_word_must_be_a_whole_segment():
    assert regex_rules('monkey = "abcdefghijklmnopqrstuvwxyz"') == set()
    assert regex_rules('secretary = "Jane Doe"') == set()


def test_a_runtime_value_is_the_correct_pattern_not_a_finding():
    assert ast_rules('amz_key = os.environ["AMZ"]\n') == set()


# --- credential-named variables, any value ----------------------------------


def test_credential_named_assignments_are_caught_in_any_file_type():
    for line in (
        'client_secret = "abc123"',
        'access_token: "xyz789"',
        'AWS_SECRET="shhh"',
        'my_credential = "value"',
    ):
        assert "credential_assignment" in regex_rules(line), line


# --- shapes the regex engine could not name before --------------------------


def test_vendor_token_shapes_are_recognised():
    assert "github_token" in regex_rules("ghp_" + "A" * 36)
    assert "slack_token" in regex_rules("xoxb-1234567890-abcdef")


def test_a_private_key_needs_a_body_not_just_a_header():
    header_only = "-----BEGIN PRIVATE KEY-----\n-----END PRIVATE KEY-----"
    assert "private_key_block" not in regex_rules(header_only)

    real = "-----BEGIN PRIVATE KEY-----\n" + "MIIEvQIBADANBg" * 5 + "\n"
    assert "private_key_block" in regex_rules(real)


# --- the specific rule wins over the generic one ----------------------------


def test_a_generic_match_does_not_duplicate_a_dedicated_rule():
    """One literal, one finding. The broad rules exist to fill gaps, not to
    double-count what a dedicated rule already reported."""
    assert regex_rules('api_key = "abc"') == {"api_key_assignment"}
    assert regex_rules('password = "hunter2"') == {"password_assignment"}


def test_a_pairing_that_predates_the_broad_rules_is_unchanged():
    assert regex_rules('api_key = "AKIAIOSFODNN7EXAMPLE"') == {
        "aws_access_key",
        "api_key_assignment",
    }


def test_the_ast_engine_still_names_the_vendor():
    """`aws_key` reaches the generic path by name, but the literal is an AWS
    key ID and saying so is the better finding. visit_Constant reports one
    finding per line, so the generic path has to yield or it downgrades it."""
    assert "aws_access_key" in ast_rules('aws_key = "AKIAIOSFODNN7EXAMPLE"\n')

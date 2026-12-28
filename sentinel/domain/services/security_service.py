import re
from dataclasses import dataclass

from sentinel.domain.entities.finding import Finding
from sentinel.domain.value_objects.severity_level import SeverityLevel


@dataclass(frozen=True)
class _RuleSpec:
    rule: str
    pattern: str
    severity: SeverityLevel
    vulnerability_type: str
    description: str
    recommendation: str | None = None


class SecurityService:
    VULNERABILITY_CLASSIFICATION: dict[str, tuple[str, str]] = {
        "sql_injection": ("Injection", "A03: Injection"),
        "command_injection": ("Injection", "A03: Injection"),
        "hardcoded_secret": (
            "Sensitive Data Exposure",
            "A02: Cryptographic Failures",
        ),
        "weak_hash": ("Cryptography", "A02: Cryptographic Failures"),
        "insecure_deserialization": (
            "Integrity Failure",
            "A08: Software and Data Integrity Failures",
        ),
        "dangerous_code_execution": ("Insecure Design", "A04: Insecure Design"),
        "security_misconfiguration": (
            "Security Misconfiguration",
            "A05: Security Misconfiguration",
        ),
    }

    SQL_INJECTION_SPEC = _RuleSpec(
        rule="sql_injection",
        pattern="",
        severity=SeverityLevel.CRITICAL,
        vulnerability_type="sql_injection",
        description="Dynamic SQL query interpolation detected.",
        recommendation="Use parameterized queries with bound parameters.",
    )
    NAIVE_SQL_CONCAT_SPEC = _RuleSpec(
        rule="naive_sql_concat",
        pattern="",
        severity=SeverityLevel.MEDIUM,
        vulnerability_type="sql_injection",
        description="SQL query built via string concatenation detected.",
        recommendation="Use parameterized statements instead of string concatenation.",
    )

    SQL_WORD_RE = re.compile(r"\b(select|insert|update|delete)\b", re.IGNORECASE)
    SQL_STRUCTURE_RE = re.compile(r"\b(from|where|into|set|values|union)\b", re.IGNORECASE)

    RULES: tuple[_RuleSpec, ...] = (
        _RuleSpec(
            rule="openai_key",
            pattern=r"sk-[A-Za-z0-9]{20,}",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Potential OpenAI API key hardcoded in source code.",
            recommendation="Move secrets to environment variables or a secrets manager.",
        ),
        _RuleSpec(
            rule="aws_access_key",
            pattern=r"AKIA[0-9A-Z]{16}",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Potential AWS access key hardcoded in source code.",
            recommendation="Rotate the key and load credentials from a secure runtime source.",
        ),
        _RuleSpec(
            rule="api_key_assignment",
            pattern=r"api_key\s*=\s*[\"'][^\"']+[\"']",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Possible API key assignment in application code.",
            recommendation="Use secure configuration providers instead of hardcoded values.",
        ),
        _RuleSpec(
            rule="password_assignment",
            pattern=r"password\s*=\s*[\"'][^\"']+[\"']",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Possible hardcoded password assignment detected.",
            recommendation="Store passwords outside source code and use secure secret injection.",
        ),
        # The four rules above cover a credential only when its NAME is spelled
        # exactly `api_key`/`password` or its VALUE carries a recognizable
        # vendor prefix. That left a gap worth naming: every file that is not a
        # parseable `.py` — markdown, JavaScript, YAML, .env samples — is seen
        # by this engine alone, so a secret those four miss is detected by
        # nothing at all. The two rules below close it, mirroring the name and
        # shape heuristics ASTSecurityService already applies to Python.
        _RuleSpec(
            rule="credential_assignment",
            pattern=r"(?i)(?:secret|token|credential|passwd|pwd|apikey)\s*[:=]\s*[\"'][^\"']+[\"']",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Credential-named variable assigned a literal value.",
            recommendation="Load the value from the environment or a secrets manager.",
        ),
        # `key` on its own is too generic a word to treat as a credential —
        # sort_key, cache_key and primary_key are not secrets — which is why
        # ASTSecurityService excludes it from its name list. So the value has to
        # carry the evidence instead: 20+ characters with no separator or space
        # is key material, not an identifier. The lookbehind keeps the word a
        # whole segment, so `amz_key` matches and `monkey` does not.
        _RuleSpec(
            rule="opaque_credential_assignment",
            pattern=r"(?i)(?<![A-Za-z])key\s*[:=]\s*[\"'][A-Za-z0-9+/=.]{20,}[\"']",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Key-named variable assigned a literal that looks like key material.",
            recommendation="Rotate the value and load it from a secure runtime source.",
        ),
        _RuleSpec(
            rule="github_token",
            pattern=r"gh[pousr]_[A-Za-z0-9]{20,}",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Potential GitHub token hardcoded in source.",
            recommendation="Revoke the token and load it from a secure runtime source.",
        ),
        _RuleSpec(
            rule="slack_token",
            pattern=r"xox[baprs]-[A-Za-z0-9-]{10,}",
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Potential Slack token hardcoded in source.",
            recommendation="Revoke the token and load it from a secure runtime source.",
        ),
        # A bare BEGIN line is not a leak. Fixtures and docs are full of them
        # with nothing underneath, and reporting those teaches people to ignore
        # the rule, so this requires the base64 body that makes it a real key.
        _RuleSpec(
            rule="private_key_block",
            pattern=(
                r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"
                r"[A-Za-z0-9+/=\s]{40,}"
            ),
            severity=SeverityLevel.HIGH,
            vulnerability_type="hardcoded_secret",
            description="Private key block embedded in source.",
            recommendation="Remove the key, rotate it, and load it from a secret store.",
        ),
        _RuleSpec(
            rule="command_injection",
            pattern=r"(?:os\.system\(\s*[A-Za-z_][A-Za-z0-9_]*\s*\)|subprocess\.[A-Za-z_]+\(\s*[A-Za-z_][A-Za-z0-9_]*\s*,\s*shell\s*=\s*True\s*\))",
            severity=SeverityLevel.CRITICAL,
            vulnerability_type="command_injection",
            description="User-controlled command execution pattern detected.",
            recommendation="Avoid shell execution and validate/allowlist command inputs.",
        ),
        _RuleSpec(
            rule="eval_call",
            pattern=r"eval\(",
            severity=SeverityLevel.MEDIUM,
            vulnerability_type="dangerous_code_execution",
            description="Use of eval can execute untrusted input.",
            recommendation="Replace eval with safe parsers or strict expression evaluators.",
        ),
        _RuleSpec(
            rule="exec_call",
            pattern=r"exec\(",
            severity=SeverityLevel.MEDIUM,
            vulnerability_type="dangerous_code_execution",
            description="Use of exec may execute arbitrary code.",
            recommendation="Avoid dynamic execution of code strings.",
        ),
        _RuleSpec(
            rule="os_system_call",
            pattern=r"os\.system\(",
            severity=SeverityLevel.MEDIUM,
            vulnerability_type="security_misconfiguration",
            description="Command execution via os.system can be unsafe.",
            recommendation="Prefer subprocess with argument lists and shell=False.",
        ),
        _RuleSpec(
            rule="subprocess_shell_true",
            pattern=r"subprocess\.[A-Za-z_]+\([^)\n]*[\"'][^\"']+[\"'][^)\n]*shell\s*=\s*True\s*\)",
            severity=SeverityLevel.MEDIUM,
            vulnerability_type="security_misconfiguration",
            description="subprocess usage with shell=True increases injection risk.",
            recommendation="Set shell=False and pass command arguments as a list.",
        ),
    )
    # The two name-based credential rules are deliberately broad, so a literal
    # a dedicated rule already caught would otherwise be reported twice. The
    # specific rule wins: a generic match overlapping another hardcoded_secret
    # match is dropped. Only these two are ever suppressed, so every pairing
    # that predates them is unchanged.
    GENERIC_CREDENTIAL_RULES: frozenset[str] = frozenset(
        {"credential_assignment", "opaque_credential_assignment"}
    )

    COMPILED_RULES: tuple[tuple[_RuleSpec, re.Pattern[str]], ...] = tuple(
        (spec, re.compile(spec.pattern)) for spec in RULES
    )
    RULE_TRIGGERS: dict[str, tuple[str, ...]] = {
        "openai_key": ("sk-",),
        "aws_access_key": ("AKIA",),
        "api_key_assignment": ("api_key",),
        "password_assignment": ("password",),
        "github_token": ("ghp_", "gho_", "ghu_", "ghs_", "ghr_"),
        "slack_token": ("xox",),
        "private_key_block": ("PRIVATE KEY",),
        "command_injection": ("os.system(", "subprocess."),
        "eval_call": ("eval(",),
        "exec_call": ("exec(",),
        "os_system_call": ("os.system(",),
        "subprocess_shell_true": ("subprocess.", "shell=True"),
    }

    def _build_finding(self, spec: _RuleSpec, match_text: str, line_number: int) -> Finding:
        category, owasp_category = self._classify(spec.vulnerability_type)
        return Finding(
            rule=spec.rule,
            match=match_text,
            severity=spec.severity,
            category=category,
            owasp_category=owasp_category,
            description=spec.description,
            line=line_number,
            recommendation=spec.recommendation,
        )

    def _analyze_sql_patterns(self, code: str) -> list[Finding]:
        code_lower = code.lower()
        if not any(keyword in code_lower for keyword in ("select", "insert", "update", "delete")):
            return []

        findings: list[Finding] = []
        for line_number, line in enumerate(code.splitlines(), start=1):
            line_lower = line.lower()

            if not any(keyword in line_lower for keyword in ("select", "insert", "update", "delete")):
                continue

            if self.SQL_WORD_RE.search(line) is None or self.SQL_STRUCTURE_RE.search(line) is None:
                continue

            select_start = line_lower.find("select")
            concat_index = line.find("+", max(select_start, 0))
            has_concat = concat_index != -1

            if has_concat:
                match_start = select_start if select_start != -1 else 0
                match_text = line[match_start : concat_index + 1]
                findings.append(
                    self._build_finding(self.NAIVE_SQL_CONCAT_SPEC, match_text, line_number)
                )

            has_fstring = "f\"" in line_lower or "f'" in line_lower
            if has_fstring and "{" in line and "}" in line:
                findings.append(
                    self._build_finding(self.SQL_INJECTION_SPEC, line.strip(), line_number)
                )

        return findings

    def _classify(self, vulnerability_type: str) -> tuple[str, str]:
        return self.VULNERABILITY_CLASSIFICATION.get(
            vulnerability_type,
            ("Unknown", "Unknown"),
        )

    @staticmethod
    def _overlaps(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
        start, end = span
        return any(start < other_end and other_start < end for other_start, other_end in spans)

    @staticmethod
    def _line_number(code: str, start_index: int) -> int:
        return code.count("\n", 0, start_index) + 1

    @staticmethod
    def _overall_severity(findings: list[Finding]) -> SeverityLevel:
        if any(finding.severity == SeverityLevel.CRITICAL for finding in findings):
            return SeverityLevel.CRITICAL
        if any(finding.severity == SeverityLevel.HIGH for finding in findings):
            return SeverityLevel.HIGH
        if any(finding.severity == SeverityLevel.MEDIUM for finding in findings):
            return SeverityLevel.MEDIUM
        return SeverityLevel.LOW

    def analyze(self, code: str) -> dict:
        if not isinstance(code, str):
            raise TypeError("SecurityService.analyze expects code as a string")

        if not code:
            return {
                "findings": [],
                "severity": SeverityLevel.LOW,
            }

        matched: list[tuple[_RuleSpec, tuple[int, int], str]] = []
        for spec, compiled_pattern in self.COMPILED_RULES:
            triggers = self.RULE_TRIGGERS.get(spec.rule, ())
            if triggers and not any(trigger in code for trigger in triggers):
                continue
            matched.extend(
                (spec, match.span(), match.group(0)) for match in compiled_pattern.finditer(code)
            )

        specific_secret_spans = [
            span
            for spec, span, _ in matched
            if spec.vulnerability_type == "hardcoded_secret"
            and spec.rule not in self.GENERIC_CREDENTIAL_RULES
        ]

        findings: list[Finding] = []
        for spec, span, match_text in matched:
            if spec.rule in self.GENERIC_CREDENTIAL_RULES and self._overlaps(
                span, specific_secret_spans
            ):
                continue

            category, owasp_category = self._classify(spec.vulnerability_type)
            findings.append(
                Finding(
                    rule=spec.rule,
                    match=match_text,
                    severity=spec.severity,
                    category=category,
                    owasp_category=owasp_category,
                    description=spec.description,
                    line=self._line_number(code, span[0]),
                    recommendation=spec.recommendation,
                )
            )

        findings.extend(self._analyze_sql_patterns(code))

        return {
            "findings": findings,
            "severity": self._overall_severity(findings),
        }

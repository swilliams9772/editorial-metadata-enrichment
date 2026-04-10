"""Policy engine — evaluates metadata proposals against editorial policy rules.

Rules are composable and region-aware.  The engine collects all violations
and computes an escalation decision: pass, warn, or block.  Blocking
proposals cannot be auto-approved regardless of confidence.
"""

from __future__ import annotations

import structlog

from src.models.domain import (
    MetadataProposal,
    PolicyFlag,
    PolicySeverity,
)
from src.policy.regional_rules import RegionalRuleSet, get_default_regional_rules

logger = structlog.get_logger()


class PolicyRule:
    """A single policy rule that evaluates a proposal."""

    def __init__(
        self,
        rule_id: str,
        description: str,
        severity: PolicySeverity = PolicySeverity.WARNING,
    ) -> None:
        self.rule_id = rule_id
        self.description = description
        self.severity = severity

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        raise NotImplementedError


class MissingSensitivityRule(PolicyRule):
    """Flags proposals that lack sensitivity ratings for required dimensions."""

    REQUIRED_DIMENSIONS = {"sens_violence", "sens_language", "sens_sexual_content"}

    def __init__(self) -> None:
        super().__init__(
            rule_id="missing_sensitivity",
            description="Required sensitivity dimensions must be present",
            severity=PolicySeverity.CRITICAL,
        )

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        present = {s.dimension for s in proposal.sensitivity_ratings}
        missing = self.REQUIRED_DIMENSIONS - present
        if missing:
            return [
                PolicyFlag(
                    rule_id=self.rule_id,
                    severity=self.severity,
                    message=f"Missing required sensitivity dimensions: {', '.join(sorted(missing))}",
                    affected_fields=[f"sensitivity_{d}" for d in missing],
                )
            ]
        return []


class MaturityConsistencyRule(PolicyRule):
    """Checks that maturity rating is consistent with sensitivity ratings."""

    def __init__(self) -> None:
        super().__init__(
            rule_id="maturity_consistency",
            description="Maturity rating must align with sensitivity levels",
            severity=PolicySeverity.WARNING,
        )

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        flags: list[PolicyFlag] = []
        maturity_field = next(
            (f for f in proposal.fields if f.field_name == "maturity_rating"), None
        )
        if not maturity_field:
            return flags

        maturity_id = maturity_field.proposed_value
        high_levels = {"strong", "extreme", "explicit", "detailed", "high"}

        has_high_sensitivity = any(
            s.level in high_levels for s in proposal.sensitivity_ratings
        )

        lenient_ratings = {"maturity_g", "maturity_pg"}
        if has_high_sensitivity and maturity_id in lenient_ratings:
            flags.append(
                PolicyFlag(
                    rule_id=self.rule_id,
                    severity=PolicySeverity.CRITICAL,
                    message=(
                        f"Maturity rating '{maturity_id}' is too lenient given "
                        f"high sensitivity levels detected"
                    ),
                    affected_fields=["maturity_rating"],
                )
            )

        return flags


class MinimumMetadataRule(PolicyRule):
    """Ensures proposals meet minimum completeness requirements."""

    def __init__(self) -> None:
        super().__init__(
            rule_id="minimum_metadata",
            description="Proposals must include minimum required fields",
            severity=PolicySeverity.WARNING,
        )

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        flags: list[PolicyFlag] = []
        field_names = {f.field_name for f in proposal.fields}

        required = {"genres", "maturity_rating"}
        missing = required - field_names
        if missing:
            flags.append(
                PolicyFlag(
                    rule_id=self.rule_id,
                    severity=self.severity,
                    message=f"Missing required metadata fields: {', '.join(sorted(missing))}",
                    affected_fields=list(missing),
                )
            )

        if not proposal.entities:
            flags.append(
                PolicyFlag(
                    rule_id="no_entities",
                    severity=PolicySeverity.INFO,
                    message="No entities were extracted — manual review recommended",
                    affected_fields=["entities"],
                )
            )

        return flags


class PolicyEngine:
    """Evaluates a proposal against all registered policy rules."""

    def __init__(self, regional_rules: RegionalRuleSet | None = None) -> None:
        self._rules: list[PolicyRule] = [
            MissingSensitivityRule(),
            MaturityConsistencyRule(),
            MinimumMetadataRule(),
        ]
        self._regional = regional_rules or get_default_regional_rules()

    def add_rule(self, rule: PolicyRule) -> None:
        self._rules.append(rule)

    def evaluate(
        self,
        proposal: MetadataProposal,
        region_codes: list[str] | None = None,
    ) -> list[PolicyFlag]:
        all_flags: list[PolicyFlag] = []

        for rule in self._rules:
            try:
                flags = rule.evaluate(proposal)
                all_flags.extend(flags)
            except Exception as exc:
                logger.error("policy_rule_error", rule=rule.rule_id, error=str(exc))
                all_flags.append(
                    PolicyFlag(
                        rule_id=rule.rule_id,
                        severity=PolicySeverity.WARNING,
                        message=f"Rule evaluation failed: {exc}",
                    )
                )

        if region_codes:
            regional_flags = self._regional.evaluate(proposal, region_codes)
            all_flags.extend(regional_flags)

        logger.info(
            "policy_evaluation_complete",
            title_id=proposal.title_id,
            total_flags=len(all_flags),
            blocking=sum(1 for f in all_flags if f.severity == PolicySeverity.BLOCK),
            critical=sum(1 for f in all_flags if f.severity == PolicySeverity.CRITICAL),
        )

        return all_flags

    def must_block(self, flags: list[PolicyFlag]) -> bool:
        return any(f.severity == PolicySeverity.BLOCK for f in flags)

    def must_escalate(self, flags: list[PolicyFlag]) -> bool:
        return any(f.severity in (PolicySeverity.BLOCK, PolicySeverity.CRITICAL) for f in flags)

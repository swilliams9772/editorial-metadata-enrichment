"""Region-specific policy rules.

Different markets have different regulations around content classification,
sensitivity labeling, and what metadata can appear on public-facing surfaces.
This module encodes those per-region requirements.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from src.models.domain import MetadataProposal, PolicyFlag, PolicySeverity

logger = structlog.get_logger()


@dataclass
class RegionalRule:
    rule_id: str
    region_codes: list[str]
    description: str
    severity: PolicySeverity = PolicySeverity.WARNING

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        raise NotImplementedError


@dataclass
class StricterMaturityRule(RegionalRule):
    """Some regions require stricter maturity ratings for the same content."""

    max_lenient_rating: str = "maturity_pg"

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        maturity_field = next(
            (f for f in proposal.fields if f.field_name == "maturity_rating"), None
        )
        if not maturity_field:
            return []

        high_sensitivity = any(
            s.level in {"moderate", "strong", "extreme", "explicit"}
            for s in proposal.sensitivity_ratings
        )

        if high_sensitivity and maturity_field.proposed_value in {"maturity_g", "maturity_pg"}:
            return [
                PolicyFlag(
                    rule_id=self.rule_id,
                    severity=self.severity,
                    message=(
                        f"Region(s) {', '.join(self.region_codes)} require stricter maturity "
                        f"rating given detected sensitivity levels"
                    ),
                    affected_fields=["maturity_rating"],
                    region_codes=self.region_codes,
                )
            ]
        return []


@dataclass
class SensitivityDisclosureRule(RegionalRule):
    """Regions that mandate explicit sensitivity disclosures."""

    required_dimensions: list[str] = field(default_factory=list)

    def evaluate(self, proposal: MetadataProposal) -> list[PolicyFlag]:
        present = {s.dimension for s in proposal.sensitivity_ratings}
        missing = set(self.required_dimensions) - present
        if missing:
            return [
                PolicyFlag(
                    rule_id=self.rule_id,
                    severity=self.severity,
                    message=(
                        f"Region(s) {', '.join(self.region_codes)} require disclosure "
                        f"for: {', '.join(sorted(missing))}"
                    ),
                    affected_fields=[f"sensitivity_{d}" for d in missing],
                    region_codes=self.region_codes,
                )
            ]
        return []


class RegionalRuleSet:
    def __init__(self, rules: list[RegionalRule] | None = None) -> None:
        self._rules = rules or []

    def add_rule(self, rule: RegionalRule) -> None:
        self._rules.append(rule)

    def evaluate(
        self, proposal: MetadataProposal, region_codes: list[str]
    ) -> list[PolicyFlag]:
        flags: list[PolicyFlag] = []
        for rule in self._rules:
            applicable = any(rc in rule.region_codes for rc in region_codes)
            if not applicable:
                continue
            try:
                flags.extend(rule.evaluate(proposal))
            except Exception as exc:
                logger.error(
                    "regional_rule_error", rule=rule.rule_id, error=str(exc)
                )
        return flags


def get_default_regional_rules() -> RegionalRuleSet:
    return RegionalRuleSet(
        rules=[
            StricterMaturityRule(
                rule_id="de_stricter_maturity",
                region_codes=["DE", "AT"],
                description="Germany/Austria require stricter youth protection ratings",
                severity=PolicySeverity.CRITICAL,
            ),
            StricterMaturityRule(
                rule_id="au_stricter_maturity",
                region_codes=["AU"],
                description="Australia classification requirements",
                severity=PolicySeverity.WARNING,
            ),
            SensitivityDisclosureRule(
                rule_id="uk_sensitivity_disclosure",
                region_codes=["GB"],
                description="UK BBFC-style content advice requirements",
                severity=PolicySeverity.WARNING,
                required_dimensions=[
                    "sens_violence",
                    "sens_language",
                    "sens_sexual_content",
                    "sens_substance_use",
                    "sens_self_harm",
                    "sens_discrimination",
                ],
            ),
            SensitivityDisclosureRule(
                rule_id="kr_sensitivity_disclosure",
                region_codes=["KR"],
                description="South Korea KMRB content disclosure",
                severity=PolicySeverity.WARNING,
                required_dimensions=[
                    "sens_violence",
                    "sens_sexual_content",
                    "sens_language",
                    "sens_substance_use",
                ],
            ),
        ]
    )

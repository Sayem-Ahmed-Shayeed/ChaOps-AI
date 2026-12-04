"""The plan target Claude writes is mapped onto the blast-radius entry it clearly means, and nothing else."""

from cha_bagan.core.agent import canonical_target

BLAST = {"DestinationRule/ledger-service", "Deployment/payments-api"}


def test_exact_target_is_kept():
    assert canonical_target("DestinationRule/ledger-service", BLAST) == "DestinationRule/ledger-service"


def test_lower_case_kind_is_forgiven():
    assert canonical_target("destinationrule/ledger-service", BLAST) == "DestinationRule/ledger-service"


def test_file_path_in_brackets_is_dropped():
    raw = "destinationrule/ledger-service (infra/mesh, destinationrules/ledger-service.yaml)"
    assert canonical_target(raw, BLAST) == "DestinationRule/ledger-service"


def test_bare_name_with_one_match():
    assert canonical_target("ledger-service", BLAST) == "DestinationRule/ledger-service"


def test_bare_name_with_two_matches_is_left_for_the_guardrail():
    two = BLAST | {"Service/ledger-service"}
    assert canonical_target("ledger-service", two) == "ledger-service"


def test_object_outside_the_blast_radius_is_not_widened():
    assert canonical_target("DestinationRule/fx-service", BLAST) == "DestinationRule/fx-service"
    assert canonical_target("every DestinationRule", BLAST) == "every DestinationRule"


def test_non_text_is_returned_unchanged():
    assert canonical_target(None, BLAST) is None

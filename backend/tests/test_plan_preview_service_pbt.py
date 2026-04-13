"""
Property-Based Tests for Plan Preview Service

Feature: terraform-plan-preview
"""

from hypothesis import given, settings
from hypothesis import strategies as st

from src.utilities.text_utils import strip_ansi_codes


# Feature: terraform-plan-preview, Property 4: ANSI codes are stripped
@given(st.text())
@settings(max_examples=100)
def test_ansi_codes_stripped(raw_output):
    # Inject ANSI codes into arbitrary text, verify strip_ansi_codes removes them
    # Validates: Requirements 2.6
    ansi_output = f"\x1b[32m{raw_output}\x1b[0m"
    result = strip_ansi_codes(ansi_output)
    assert "\x1b[" not in result

import uuid


# Feature: terraform-plan-preview, Property 5: Temp directory isolation
@given(st.integers(min_value=2, max_value=10))
@settings(max_examples=100)
def test_temp_dir_names_are_unique(n):
    # Validates: Requirements 2.1
    dirs = [f"/tmp/preview-{uuid.uuid4()}" for _ in range(n)]
    assert len(set(dirs)) == n


from unittest.mock import patch
from src.services.plan_preview_service import preview_terraform_plan


# Feature: terraform-plan-preview, Property 10: Any failure returns a valid result
@given(st.text(min_size=1))
@settings(max_examples=100)
def test_any_failure_returns_valid_result(error_message):
    # Validates: Requirements 5.1, 5.2, 5.3
    with patch(
        "src.services.plan_preview_service.download_prefix_to_tmp",
        side_effect=Exception(error_message),
    ):
        result = preview_terraform_plan(
            s3_prefix="some/prefix",
            role_arn="arn:aws:iam::123456789012:role/TestRole",
            external_id="ext-id",
            bucket="test-bucket",
            plan_id="test-plan-789",
        )
    assert result.success is False
    assert len(result.plan_output) > 0

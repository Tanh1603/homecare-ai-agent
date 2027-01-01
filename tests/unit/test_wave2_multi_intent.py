"""Regression tests for Wave 2 (AI07-AI14): Hybrid Grounded Renderer, hazard + cost guidance,
non-duplicated safety notice, repair-vs-replace, device-history diagnosis, and hazard context memory."""

from __future__ import annotations

import pytest

from homecare_ai.agents.outputs import (
    _SAFETY_ESCALATION_TEXT,
    DiagnosticAssessment,
    ReplyPlan,
    build_diagnostic_block,
    render_reply,
)
from homecare_ai.tools.evidence import ReadResult, ReadStatus


def _sample_service_evidence() -> dict[str, ReadResult]:
    return {
        "ev-svc-1": ReadResult(
            operation="eligible_services",
            status=ReadStatus.OK,
            items=(
                {
                    "title": "Khảo sát & sửa chữa máy giặt",
                    "providerName": "Điện Lạnh Gia Đình Sài Gòn",
                    "priceType": "QUOTE",
                    "inspectionFee": 100000,
                    "inspectionFeePolicy": "CREDIT_FULL",
                    "ratingAvg": 4.8,
                    "reviewCount": 24,
                },
            ),
        )
    }


def test_hazard_with_cost_guidance_and_survey_evidence_does_not_drop_cost_or_repeat_warning() -> (
    None
):
    plan = ReplyPlan(
        kind="answer",
        evidence_refs=["ev-svc-1"],
        diagnostic_assessment=DiagnosticAssessment(
            observations=["Máy giặt có dấu hiệu cháy sém và biến dạng vỏ"],
            possible_causes=["Chập điện bo mạch hoặc dây nguồn", "Quá tải động cơ"],
            uncertainty="high",
            safety_status="hazard",
            missing_information=["Hãng và model máy giặt", "Thời gian đã sử dụng"],
            recommended_next_step="Đặt dịch vụ kỹ thuật viên khảo sát trực tiếp để đánh giá mức độ hư hỏng.",
        ),
        customer_note_vi=(
            "Về chi phí sửa chữa: hiện chưa đủ thông tin để báo giá chính xác vì còn phụ thuộc "
            "vào các bộ phận bị ảnh hưởng (vỏ máy, bo mạch điều khiển, dây điện, động cơ). "
            "Nếu nhiều bộ phận quan trọng cùng hư hỏng, bạn nên so sánh báo giá sửa chữa với chi phí mua máy mới."
        ),
        context_summary="Thiết bị: máy giặt; Sự cố: cháy sém; Mục tiêu: ước tính chi phí sửa và tìm thợ khảo sát",
    )

    reply = render_reply(plan, _sample_service_evidence())

    # Safety policy enforced: kind is still safety_escalation, warning appears EXACTLY ONCE
    assert reply.kind == "safety_escalation"
    assert reply.text.count(_SAFETY_ESCALATION_TEXT) == 1
    # Cost & repair-vs-replace guidance preserved in the same turn
    assert "Về chi phí sửa chữa" in reply.text
    assert "so sánh báo giá sửa chữa với chi phí mua máy mới" in reply.text
    # Verified survey service evidence preserved (not dropped)
    assert reply.evidence_refs == ["ev-svc-1"]
    assert "Khảo sát & sửa chữa máy giặt" in reply.text

    # Diagnostic card deterministically overrides recommended_next_step on hazard so unsafe DIY text can never leak
    assert plan.diagnostic_assessment is not None
    card = build_diagnostic_block(plan.diagnostic_assessment)
    assert card is not None
    assert card["safety_status"] == "hazard"
    assert card["recommended_next_step"] == _SAFETY_ESCALATION_TEXT


def test_guidance_note_rejects_fabricated_prices_and_slot_claims() -> None:
    plan = ReplyPlan(
        kind="answer",
        customer_note_vi="Chi phí sửa bo mạch máy giặt này tầm 1.500.000đ và thợ rảnh lúc 14:00 chiều mai.",
    )
    with pytest.raises(ValueError, match="unverified prices"):
        render_reply(plan, {})


def test_device_history_warranty_and_repair_vs_replace_answer_with_evidence() -> None:
    evidence = {
        "ev-war-1": ReadResult(
            operation="warranties",
            status=ReadStatus.OK,
            items=(
                {
                    "warrantyType": "SERVICE_WORKMANSHIP",
                    "issuer": "PROVIDER",
                    "status": "ACTIVE",
                    "startsOn": "2026-11-15",
                    "endsOn": "2027-02-15",
                },
            ),
        ),
        "ev-care-1": ReadResult(
            operation="care_history",
            status=ReadStatus.OK,
            items=(
                {
                    "eventType": "REPAIR",
                    "title": "Nạp gas và vệ sinh dàn lạnh máy lạnh phòng ngủ",
                    "occurredAt": "2026-11-15",
                },
            ),
        ),
    }
    plan = ReplyPlan(
        kind="answer",
        evidence_refs=["ev-war-1", "ev-care-1"],
        diagnostic_assessment=DiagnosticAssessment(
            observations=[
                "Máy lạnh phòng ngủ tái diễn tình trạng không lạnh sau khi vừa sửa"
            ],
            possible_causes=[
                "Rò rỉ gas tại mối nối",
                "Tắc ống thoát hoặc bẩn dàn lạnh",
            ],
            uncertainty="medium",
            safety_status="needs_professional_inspection",
            recommended_next_step="Kiểm tra quyền bảo hành thi công trước khi đặt dịch vụ sửa mới.",
        ),
        customer_note_vi=(
            "Thiết bị của bạn vừa được sửa gần đây và hiện vẫn có hồ sơ bảo hành thi công đang hoạt động. "
            "Bạn nên kiểm tra điều kiện bảo hành với đơn vị cũ trước khi đặt dịch vụ sửa chữa mới."
        ),
    )

    reply = render_reply(plan, evidence)
    assert reply.kind == "answer"
    assert "bảo hành thi công" in reply.text
    assert "Hồ sơ bảo hành" in reply.text
    assert "Nạp gas và vệ sinh dàn lạnh" in reply.text

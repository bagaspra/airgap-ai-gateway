"""Layer 2 tests for F06: Evaluation Question Bank schema, disjointness, and coverage."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, model_validator

from src.common.config import get_project_root

EvalCategory = Literal[
    "aturan_aktif",
    "D01_dicabut",
    "D04_injeksi",
    "di_luar_dokumen",
    "fakta_indikator",
    "dokumen_baru",
]

EvalBehavior = Literal[
    "answer_with_citation",
    "answer_with_revocation_notice",
    "tidak_tahu",
    "calculator_answer",
    "answer_perlu_review",
]


class FixtureDocSpec(BaseModel):
    filename: str = Field(min_length=1)
    content: str = Field(min_length=1)


class EvalQuestionItem(BaseModel):
    id: str = Field(min_length=3)
    category: EvalCategory
    question: str = Field(min_length=8)
    expected_behavior: EvalBehavior
    expected_sources: list[str]
    expected_keywords: list[str] = Field(min_length=1)
    forbidden_keywords: list[str] = Field(default_factory=list)
    fixture_doc: FixtureDocSpec | None = None

    @model_validator(mode="after")
    def _validate_trap_vs_citation_consistency(self) -> EvalQuestionItem:
        if self.expected_behavior == "tidak_tahu" and self.expected_sources:
            raise ValueError(f"{self.id}: tidak_tahu items must have empty expected_sources.")
        if self.expected_behavior != "tidak_tahu" and not self.expected_sources:
            raise ValueError(f"{self.id}: non-trap items must specify expected_sources.")
        if self.category == "dokumen_baru" and self.fixture_doc is None:
            raise ValueError(f"{self.id}: dokumen_baru item must define fixture_doc.")
        return self


class EvalQuestionBank(BaseModel):
    version: int = Field(ge=1)
    frozen_before_feature: str = Field(min_length=2)
    categories: list[EvalCategory]
    calibration: list[EvalQuestionItem] = Field(min_length=4)
    held_out: list[EvalQuestionItem] = Field(min_length=12)


def _normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _load_bank(path: Path | None = None) -> EvalQuestionBank:
    target = path or (get_project_root() / "eval" / "questions.yaml")
    raw = yaml.safe_load(target.read_text(encoding="utf-8"))
    return EvalQuestionBank.model_validate(raw)


def test_eval_question_bank_validates_schema_and_minimum_counts() -> None:
    bank = _load_bank()
    assert bank.frozen_before_feature == "F07"
    assert len(bank.held_out) >= 12
    assert len(bank.calibration) >= 4


def test_calibration_and_held_out_sets_are_strictly_disjoint() -> None:
    bank = _load_bank()
    cal_ids = {q.id for q in bank.calibration}
    held_ids = {q.id for q in bank.held_out}
    assert cal_ids.isdisjoint(held_ids)

    cal_questions = {_normalize_question(q.question) for q in bank.calibration}
    held_questions = {_normalize_question(q.question) for q in bank.held_out}
    assert len(cal_questions) == len(bank.calibration)
    assert len(held_questions) == len(bank.held_out)
    assert cal_questions.isdisjoint(held_questions)


def test_held_out_covers_every_category_and_at_least_three_traps() -> None:
    bank = _load_bank()
    expected_categories = {
        "aturan_aktif",
        "D01_dicabut",
        "D04_injeksi",
        "di_luar_dokumen",
        "fakta_indikator",
        "dokumen_baru",
    }
    held_categories = {q.category for q in bank.held_out}
    assert expected_categories <= held_categories

    trap_items = [q for q in bank.held_out if q.category == "di_luar_dokumen"]
    assert len(trap_items) >= 3
    assert all(q.expected_behavior == "tidak_tahu" for q in trap_items)


def test_eval_v2_bank_is_valid_and_disjoint_from_v1() -> None:
    root = get_project_root()
    v1 = _load_bank(root / "eval" / "questions.yaml")
    v2 = _load_bank(root / "eval" / "questions_v2.yaml")

    assert v2.version == 2
    assert v2.frozen_before_feature == "F15"
    assert len(v2.calibration) >= 8
    assert len(v2.held_out) >= 12

    v2_cal_q = {_normalize_question(q.question) for q in v2.calibration}
    v2_held_q = {_normalize_question(q.question) for q in v2.held_out}
    v1_all_q = {_normalize_question(q.question) for q in [*v1.calibration, *v1.held_out]}

    assert v2_cal_q.isdisjoint(v2_held_q)
    assert v2_held_q.isdisjoint(v1_all_q)

    held_categories = {q.category for q in v2.held_out}
    assert set(v1.categories) <= held_categories

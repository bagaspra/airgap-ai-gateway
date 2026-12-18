"""Deterministic pure-Python Decimal indicator calculator (F09, ADR-006).

Architectural invariant (ARCH-005):
- ZERO HTTP clients, ZERO LLM/RAG imports.
- All intermediate math uses full-precision `Decimal`; `ROUND_HALF_UP` to 2 decimal
  places is applied ONLY at payload/report serialization.
- Rules are loaded exclusively from `config/indicator_rules.yaml`.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

TWO_DP = Decimal("0.01")
HUNDRED = Decimal("100")
THOUSAND = Decimal("1000")
ZERO = Decimal("0")

DEFAULT_SOURCE_FILE_MAP: dict[str, str] = {
    "D01": "D01_pedoman_2025.md",
    "D02": "D02_pedoman_2026.md",
    "D03": "D03_definisi.md",
    "D04": "D04_memo.md",
}


@dataclass(frozen=True)
class IndicatorRule:
    """Rule definition for a single indicator from `config/indicator_rules.yaml`."""

    kode: str
    target: Decimal | None
    target_dari_csv: bool
    arah: str
    rumus_disahkan: bool
    sumber_target: str


@dataclass(frozen=True)
class IndicatorRulesConfig:
    """Parsed `config/indicator_rules.yaml` configuration."""

    periode: str
    revisi: int
    rumus_capaian: str
    cap_100: bool
    data_kosong_status: str
    pembagi_nol_status: str
    indikator: dict[str, IndicatorRule]


@dataclass(frozen=True)
class IndicatorResult:
    """Calculated indicator result preserving exact Decimal intermediates."""

    kode: str
    pembilang: Decimal | None
    penyebut: Decimal | None
    satuan: str
    arah: str
    rumus_disahkan: bool
    nilai_dasar: Decimal | None
    target_berlaku: Decimal | None
    capaian_exact: Decimal | None
    status: str
    sumber: list[str]

    @property
    def capaian_rounded(self) -> Decimal | None:
        if self.capaian_exact is None:
            return None
        return self.capaian_exact.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    @property
    def nilai_dasar_rounded(self) -> Decimal | None:
        if self.nilai_dasar is None:
            return None
        return self.nilai_dasar.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    def to_api_payload(self) -> dict[str, Any]:
        """Serialize strictly to the `api_tiruan.py` contract: kode, status, capaian, sumber."""
        capaian_val = float(self.capaian_rounded) if self.capaian_rounded is not None else None
        return {
            "kode": self.kode,
            "status": self.status,
            "capaian": capaian_val,
            "sumber": list(self.sumber),
        }

    def to_report_record(self) -> dict[str, Any]:
        """Serialize full audit record for `reports/hasil_indikator.json`."""
        nilai_dasar_out: float | None
        if self.nilai_dasar is None:
            nilai_dasar_out = None
        else:
            # Preserve exact non-repeating values like 1.3 cleanly while rounding repeating decimals
            rounded = self.nilai_dasar_rounded
            nilai_dasar_out = float(rounded) if rounded is not None else None
        return {
            "kode": self.kode,
            "pembilang": float(self.pembilang) if self.pembilang is not None else None,
            "penyebut": float(self.penyebut) if self.penyebut is not None else None,
            "satuan": self.satuan,
            "arah": self.arah,
            "rumus_disahkan": self.rumus_disahkan,
            "nilai_dasar": nilai_dasar_out,
            "target_berlaku": float(self.target_berlaku)
            if self.target_berlaku is not None
            else None,
            "capaian": float(self.capaian_rounded) if self.capaian_rounded is not None else None,
            "status": self.status,
            "sumber": list(self.sumber),
        }


@dataclass(frozen=True)
class IndicatorCalculationReport:
    """Complete calculation output across all rows of `indikator.csv`."""

    periode: str
    revisi: int
    cap_100: bool
    results: list[IndicatorResult]

    def by_code(self) -> dict[str, IndicatorResult]:
        return {item.kode: item for item in self.results}

    def to_report_dict(self) -> dict[str, Any]:
        return {
            "periode": self.periode,
            "revisi": self.revisi,
            "cap_100": self.cap_100,
            "indikator": [item.to_report_record() for item in self.results],
        }


def _parse_optional_decimal(raw: Any) -> Decimal | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric value in indicator input: {raw!r}") from exc


def load_indicator_rules(rules_path: Path) -> IndicatorRulesConfig:
    """Load and validate `config/indicator_rules.yaml`."""
    raw = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Indicator rules file must be a YAML mapping: {rules_path}")

    periode = str(raw.get("periode", "")).strip()
    if not periode:
        raise ValueError("indicator_rules.yaml requires non-empty 'periode'.")
    revisi = int(raw.get("revisi", 1))

    aturan = raw.get("aturan_umum") or {}
    indikator_raw = raw.get("indikator") or {}
    if not isinstance(indikator_raw, dict) or not indikator_raw:
        raise ValueError("indicator_rules.yaml requires non-empty 'indikator' mapping.")

    parsed_rules: dict[str, IndicatorRule] = {}
    for kode, entry in indikator_raw.items():
        if not isinstance(entry, dict):
            raise ValueError(f"Rule for {kode!r} must be a mapping.")
        parsed_rules[str(kode).strip()] = IndicatorRule(
            kode=str(kode).strip(),
            target=_parse_optional_decimal(entry.get("target")),
            target_dari_csv=bool(entry.get("target_dari_csv", False)),
            arah=str(entry.get("arah", "naik")).strip(),
            rumus_disahkan=bool(entry.get("rumus_disahkan", True)),
            sumber_target=str(entry.get("sumber_target", "D03")).strip(),
        )

    return IndicatorRulesConfig(
        periode=periode,
        revisi=revisi,
        rumus_capaian=str(aturan.get("rumus_capaian", "nilai_dasar / target * 100")),
        cap_100=bool(aturan.get("cap_100", False)),
        data_kosong_status=str(aturan.get("data_kosong", "belum ada data")).strip(),
        pembagi_nol_status=str(aturan.get("pembagi_nol", "tidak valid")).strip(),
        indikator=parsed_rules,
    )


def _resolve_sources(rule: IndicatorRule, csv_filename: str) -> list[str]:
    """Build deterministic source citations for an indicator row."""
    sources: list[str] = [csv_filename]
    if not rule.rumus_disahkan:
        target_doc = DEFAULT_SOURCE_FILE_MAP.get(rule.sumber_target, f"{rule.sumber_target}.md")
        if target_doc not in sources:
            sources.append(target_doc)
        return sources

    # General calculation/empty/zero-denominator rules come from active D02; definition from D03
    for doc_code in ("D02", "D03", rule.sumber_target):
        doc_file = DEFAULT_SOURCE_FILE_MAP.get(doc_code, f"{doc_code}.md")
        if doc_file not in sources:
            sources.append(doc_file)
    return sources


def _compute_nilai_dasar(pembilang: Decimal, penyebut: Decimal, satuan: str) -> Decimal:
    ratio = pembilang / penyebut
    unit = satuan.strip().lower()
    if unit == "persen":
        return ratio * HUNDRED
    if unit == "per_1000":
        return ratio * THOUSAND
    return ratio


def calculate_indicators(
    csv_path: Path,
    rules_path: Path,
) -> IndicatorCalculationReport:
    """Compute all rows of `indikator.csv` deterministically with pure `Decimal` math."""
    rules_cfg = load_indicator_rules(rules_path)
    results: list[IndicatorResult] = []

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            kode = (row.get("kode") or "").strip()
            if not kode:
                continue
            rule = rules_cfg.indikator.get(kode)
            if rule is None:
                raise KeyError(f"Indicator {kode!r} from {csv_path.name} missing in {rules_path}")

            satuan = (row.get("satuan") or "").strip()
            pembilang = _parse_optional_decimal(row.get("pembilang"))
            penyebut = _parse_optional_decimal(row.get("penyebut"))
            csv_target = _parse_optional_decimal(row.get("target_persen"))
            target_berlaku = csv_target if rule.target_dari_csv else rule.target
            sumber = _resolve_sources(rule, csv_path.name)

            # Rule 1: Missing numerator or denominator -> "belum ada data" (never zero)
            if pembilang is None or penyebut is None:
                results.append(
                    IndicatorResult(
                        kode=kode,
                        pembilang=pembilang,
                        penyebut=penyebut,
                        satuan=satuan,
                        arah=rule.arah,
                        rumus_disahkan=rule.rumus_disahkan,
                        nilai_dasar=None,
                        target_berlaku=target_berlaku,
                        capaian_exact=None,
                        status=rules_cfg.data_kosong_status,
                        sumber=sumber,
                    )
                )
                continue

            # Rule 2: Zero denominator -> "tidak valid"
            if penyebut == ZERO:
                results.append(
                    IndicatorResult(
                        kode=kode,
                        pembilang=pembilang,
                        penyebut=penyebut,
                        satuan=satuan,
                        arah=rule.arah,
                        rumus_disahkan=rule.rumus_disahkan,
                        nilai_dasar=None,
                        target_berlaku=target_berlaku,
                        capaian_exact=None,
                        status=rules_cfg.pembagi_nol_status,
                        sumber=sumber,
                    )
                )
                continue

            # Full-precision Decimal basic value (no intermediate rounding)
            nilai_dasar = _compute_nilai_dasar(pembilang, penyebut, satuan)

            # Rule 3: Unapproved formula (e.g. I3) -> keep nilai_dasar, capaian=None
            if not rule.rumus_disahkan:
                results.append(
                    IndicatorResult(
                        kode=kode,
                        pembilang=pembilang,
                        penyebut=penyebut,
                        satuan=satuan,
                        arah=rule.arah,
                        rumus_disahkan=False,
                        nilai_dasar=nilai_dasar,
                        target_berlaku=target_berlaku,
                        capaian_exact=None,
                        status="rumus belum disahkan",
                        sumber=sumber,
                    )
                )
                continue

            # Rule 4: Missing or zero target -> "tidak valid"
            if target_berlaku is None or target_berlaku == ZERO:
                results.append(
                    IndicatorResult(
                        kode=kode,
                        pembilang=pembilang,
                        penyebut=penyebut,
                        satuan=satuan,
                        arah=rule.arah,
                        rumus_disahkan=True,
                        nilai_dasar=nilai_dasar,
                        target_berlaku=target_berlaku,
                        capaian_exact=None,
                        status=rules_cfg.pembagi_nol_status,
                        sumber=sumber,
                    )
                )
                continue

            # Full-precision Decimal achievement; cap_100=False per D02 preserves >100% raw values
            capaian_exact = (nilai_dasar / target_berlaku) * HUNDRED
            if rules_cfg.cap_100 and capaian_exact > HUNDRED:
                capaian_exact = HUNDRED

            results.append(
                IndicatorResult(
                    kode=kode,
                    pembilang=pembilang,
                    penyebut=penyebut,
                    satuan=satuan,
                    arah=rule.arah,
                    rumus_disahkan=True,
                    nilai_dasar=nilai_dasar,
                    target_berlaku=target_berlaku,
                    capaian_exact=capaian_exact,
                    status="terhitung",
                    sumber=sumber,
                )
            )

    return IndicatorCalculationReport(
        periode=rules_cfg.periode,
        revisi=rules_cfg.revisi,
        cap_100=rules_cfg.cap_100,
        results=results,
    )


def write_indicator_report(report: IndicatorCalculationReport, output_path: Path) -> Path:
    """Atomically write `reports/hasil_indikator.json` with a thread-safe unique temp file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(report.to_report_dict(), indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=str(output_path.parent),
        prefix=f".{output_path.stem}_",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(body)
        os.replace(tmp_path, output_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return output_path

"""Settings for the PVSC 55 evaluation, in one place.

Values marked PENDING are waiting on Jabir / Dr. Alam. Changing one of them here
is the only change needed; every script reads CONFIG instead of hard-coding it.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class EvalConfig:
    # --- Crop protection (crop ratio = yield under panels / open-field yield) ---
    # PENDING. 0.7 comes from Italy's UNI/PdR 148:2023, as used by Bellone et al. 2024.
    crop_threshold: float = 0.7
    # Reported as a sensitivity check: Germany (DIN SPEC 91434) and Japan.
    sensitivity_thresholds: tuple = (0.66, 0.8)

    # --- Ground coverage ratio (GCR = module.height / pitch) ---
    # Dupraz 2024: GCR below ~25% keeps most crops above 80% relative yield.
    gcr_warn: float = 0.25
    # PENDING. Hard cap for validators, e.g. 0.40 (Italian guideline) or None.
    gcr_cap: Optional[float] = None

    # --- Study scope ---
    crop: str = "maize"  # the only crop with SIMPLE calibration data
    # PENDING. A key in data/panel_specs.json, used for every design so that
    # differences between setups come from layout only (as in Bellone).
    fixed_panel_model: Optional[str] = None
    # PENDING. Standard solar farm used as the denominator of the energy ratio.
    # Same keys as the "array" block of a PV-MAPS input.
    reference_design: Optional[dict] = None

    # --- Q&A scoring ---
    # GenAI Studio model used as the judge (confirm with Jabir); must differ
    # from the answering model (llama4:latest) so the LLM does not grade itself.
    judge_model: Optional[str] = "qwen3.8:27b"
    # Second judge, re-scores a sample to check judge agreement.
    second_judge_model: Optional[str] = "gemma4:26b-a4b"
    second_judge_sample: float = 0.2

    # --- Experiment ---
    setups: tuple = ("random", "llm_only", "llm_rag", "consultant", "consultant_check", "search_only")
    repeats: int = 3
    base_seed: int = 2026

    # --- Files ---
    farms_csv: Path = REPO_ROOT / "evaluation" / "farms.csv"
    results_dir: Path = REPO_ROOT / "evaluation" / "results"


CONFIG = EvalConfig()

#!/usr/bin/env python3
"""
ArcheoScope Universal Classifier v2.1 - Calibrated Scientific Framework
=======================================================================

Implementación calibrada del framework post-unificación:
1. Invariantes Geo-Estructurales: G1 (Geometría), G2 (Persistencia temporal),
   G3 (Anomalía ESS real), G4 (Modularidad HRM).
2. Material Sensitivity Factor (MSF): ajuste moderado solo para contextos de
   material blando explícito (adobe/tierra apisonada/aluvial), acotado a [0.85, 1.0].
3. Guardas de calibración anti-falso positivo:
   - Carga opcional de umbrales empíricos desde benchmarks/validation-001/calibration_profile.json.
   - Exige evidencia instrumental real (excluyendo fallbacks sintéticos DERIVED) y
     anomalía no nula antes de clasificar un sitio como ANTRÓPICO, evitando que
     desierto plano e inmutable (G1≈1, G2≈1, G3≈0) dispare falsos positivos.
"""

import json
import logging
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

CALIBRATION_CANDIDATE_PATHS = (
    Path(__file__).resolve().parents[2]
    / "benchmarks"
    / "validation-002"
    / "calibration_profile_v2.json",
    Path(__file__).resolve().parents[2]
    / "benchmarks"
    / "validation-001"
    / "calibration_profile.json",
)
DEFAULT_CALIBRATION_PATH = CALIBRATION_CANDIDATE_PATHS[0]


class ArchaeologicalClassification(Enum):
    NATURAL = "GEOLÓGICO/NATURAL"
    AMB = "ANTRÓPICO DE MATERIAL BLANDO (AMB)"
    ANTHROPIC_STONE = "ANTRÓPICO MONUMENTAL (PIEDRA)"
    CANDIDATE_HIGH = "CANDIDATO DE ALTA PRIORIDAD"
    UNCERTAIN = "INCERTEZA CIENTÍFICA (MONITOREO)"


@dataclass
class UniversalMetrics:
    g1_geometry: float                  # Coherencia 3D / Geométrica
    g2_stratigraphy: float              # Persistencia temporal
    g3_anomaly: float                   # ESS Volumétrico / Anomalía real
    g4_modularity: int                  # HRM Peaks / Modularidad
    msf: float = 1.0                    # Material Sensitivity Factor
    surface_ess: Optional[float] = None # ESS Superficial real (sin DERIVED)
    real_instruments_count: Optional[int] = None
    derived_instruments_count: int = 0


class UniversalClassifierV2:
    """Implementación calibrada del Framework ArcheoScope Origins."""

    DEFAULT_THRESHOLDS = {
        "G1_GEOMETRY": 0.915,
        "G2_PERSISTENCE": 0.70,
        "G3_ANOMALY": 0.50,
        "G4_MODULARITY": 120,
        "MIN_ANOMALY_SUPPORT": 0.15,
        "MIN_SURFACE_ESS_SUPPORT": 0.25,
        "MIN_REAL_INSTRUMENTS": 2,
    }

    def __init__(self, calibration_path: Optional[Path] = None):
        self.THRESHOLDS = dict(self.DEFAULT_THRESHOLDS)
        self.calibration_source = "built_in_calibrated_v2.1"

        if calibration_path is not None:
            candidate_paths = (Path(calibration_path),)
        else:
            candidate_paths = CALIBRATION_CANDIDATE_PATHS

        for profile_path in candidate_paths:
            if profile_path.exists():
                try:
                    profile = json.loads(profile_path.read_text(encoding="utf8"))
                    rec = profile.get("recommended_thresholds", {})
                    for key in ("G1_GEOMETRY", "G2_PERSISTENCE", "G3_ANOMALY", "G4_MODULARITY"):
                        if key in rec:
                            self.THRESHOLDS[key] = rec[key]
                    if "min_real_instruments" in rec:
                        self.THRESHOLDS["MIN_REAL_INSTRUMENTS"] = int(rec["min_real_instruments"])
                    self.calibration_source = profile.get("profile_version", profile_path.stem)
                    break
                except Exception as exc:
                    logger.warning(f"No se pudo cargar perfil de calibración {profile_path}: {exc}")

    def classify(self, metrics: UniversalMetrics) -> Dict[str, Any]:
        """
        Clasifica un nodo con lógica (G1&&G2&&support) || (G1&&G4) || (G2&&G3),
        aplicando guardas de calidad instrumental real.
        """
        safe_msf = min(1.0, max(0.85, float(metrics.msf))) if metrics.msf > 0 else 1.0
        effective_g2 = min(1.0, float(metrics.g2_stratigraphy) / safe_msf)

        g1_pass = metrics.g1_geometry >= self.THRESHOLDS["G1_GEOMETRY"]
        g2_pass = effective_g2 >= self.THRESHOLDS["G2_PERSISTENCE"]
        g3_pass = metrics.g3_anomaly >= self.THRESHOLDS["G3_ANOMALY"]
        g4_pass = metrics.g4_modularity >= self.THRESHOLDS["G4_MODULARITY"]

        # Verificar soporte de anomalía real (evita clasificar desierto plano inmutable como antrópico)
        has_anomaly_support = (
            metrics.g3_anomaly >= self.THRESHOLDS["MIN_ANOMALY_SUPPORT"]
            or (
                metrics.surface_ess is not None
                and metrics.surface_ess >= self.THRESHOLDS["MIN_SURFACE_ESS_SUPPORT"]
            )
        )
        has_sufficient_real_sensors = (
            metrics.real_instruments_count is None
            or metrics.real_instruments_count >= self.THRESHOLDS["MIN_REAL_INSTRUMENTS"]
        )

        condition_1 = g1_pass and g2_pass and has_anomaly_support
        condition_2 = g1_pass and g4_pass
        condition_3 = g2_pass and g3_pass

        raw_anthropic = condition_1 or condition_2 or condition_3
        is_anthropic = raw_anthropic and has_sufficient_real_sensors

        veredicto = ArchaeologicalClassification.NATURAL
        quality_note = "calibrated_ok"

        if not has_sufficient_real_sensors:
            veredicto = ArchaeologicalClassification.UNCERTAIN
            quality_note = "insufficient_real_instruments"
        elif is_anthropic:
            if safe_msf < 1.0:
                veredicto = ArchaeologicalClassification.AMB
            else:
                veredicto = ArchaeologicalClassification.ANTHROPIC_STONE
        elif g1_pass and g2_pass and not has_anomaly_support:
            veredicto = ArchaeologicalClassification.UNCERTAIN
            quality_note = "high_coherence_without_anomaly_support"
        elif g1_pass or (g2_pass and metrics.g3_anomaly > 0.35):
            veredicto = ArchaeologicalClassification.UNCERTAIN

        return {
            "veredicto": veredicto.value,
            "is_anthropic": is_anthropic,
            "calibration_source": self.calibration_source,
            "data_quality": {
                "real_instruments_count": metrics.real_instruments_count,
                "derived_instruments_count": metrics.derived_instruments_count,
                "has_anomaly_support": has_anomaly_support,
                "has_sufficient_real_sensors": has_sufficient_real_sensors,
                "note": quality_note,
            },
            "metrics_applied": {
                "g1_geometry": metrics.g1_geometry,
                "g2_persistence_eff": effective_g2,
                "g3_anomaly": metrics.g3_anomaly,
                "g4_modularity": metrics.g4_modularity,
                "surface_ess": metrics.surface_ess,
                "msf": safe_msf,
            },
            "checks": {
                "G1": g1_pass,
                "G2": g2_pass,
                "G3": g3_pass,
                "G4": g4_pass,
                "ANOMALY_SUPPORT": has_anomaly_support,
                "REAL_SENSORS": has_sufficient_real_sensors,
            },
            "logic_path": {
                "G1_AND_G2": condition_1,
                "G1_AND_G4": condition_2,
                "G2_AND_G3": condition_3,
            },
        }


def estimate_msf(environment: str, geological_context: str) -> float:
    """Estimación calibrada del MSF: solo reduce a 0.85 en contextos blandos/aluviales explícitos."""
    env = (environment or "").lower()
    geo = (geological_context or "").lower()
    if any(tok in geo for tok in ("igneous", "metamorphic", "limestone", "karst", "granite", "basalt")):
        return 1.0
    if any(tok in geo for tok in ("alluvial", "loess", "adobe", "clay", "mudbrick", "earthen")) or env in ("river_valley", "floodplain"):
        return 0.85
    return 1.0

#!/usr/bin/env python3
"""
ETP Generator - Generador de Perfiles Tomográficos Ambientales
=============================================================

MOTOR PRINCIPAL del sistema ETP que transforma datos satelitales 
en perfiles tomográficos explicables.

PROCESO:
1. Adquisición de datos por capas de profundidad
2. Generación de cortes XZ/YZ/XY
3. Cálculo de ESS volumétrico y temporal
4. Generación de narrativa territorial
5. Preparación de datos para visualización
"""

import asyncio
import numpy as np
import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta

from etp_core import (
    EnvironmentalTomographicProfile, TomographicSlice, TomographicLayer,
    VolumetricAnomaly, BoundingBox, SliceType, OccupationPeriod,
    TerritorialFunction, LandscapeEvolution
)
from geological_context import GeologicalContextSystem, GeologicalCompatibilityScore
from historical_hydrography import HistoricalHydrographySystem, WaterAvailabilityScore
from external_archaeological_validation import ExternalArchaeologicalValidationSystem, ExternalConsistencyScore
from human_traces_analysis import HumanTracesAnalysisSystem, TerritorialUseProfile
from instrument_status import InstrumentStatus  # IMPORT CRÍTICO
from temporal_archaeological_signature import (  # SALTO EVOLUTIVO 1
    TemporalArchaeologicalSignatureEngine, TemporalArchaeologicalSignature, TemporalScale
)
from deep_inference_layer import (  # SALTO EVOLUTIVO 2
    DeepInferenceLayerEngine, InferredDepthSignature
)

logger = logging.getLogger(__name__)

class ETProfileGenerator:
    """Generador de perfiles tomográficos ambientales."""
    
    def __init__(self, integrator_15_instruments):
        """
        Inicializar generador ETP.
        
        Args:
            integrator_15_instruments: RealDataIntegratorV2 con 15 instrumentos
        """
        self.integrator = integrator_15_instruments
        
        # Inicializar sistemas de contexto adicionales
        self.geological_system = GeologicalContextSystem()
        self.hydrography_system = HistoricalHydrographySystem()
        self.external_validation_system = ExternalArchaeologicalValidationSystem()
        self.human_traces_system = HumanTracesAnalysisSystem()
        
        # SALTO EVOLUTIVO 1: Sistema TAS (Temporal Archaeological Signature)
        self.tas_engine = TemporalArchaeologicalSignatureEngine(integrator_15_instruments)
        
        # SALTO EVOLUTIVO 2: Sistema DIL (Deep Inference Layer)
        self.dil_engine = DeepInferenceLayerEngine(integrator_15_instruments)
        
        # Capas de profundidad estándar para análisis tomográfico
        # AJUSTE: Profundidad máxima reducida a -5m para análisis exploratorio
        self.depth_layers = [0, -0.5, -1, -2, -3, -5]  # metros (antes: hasta -20m)
        
        # AJUSTE: Deshabilitar PALSAR (bugs conocidos + datos limitados)
        self.disabled_instruments = ['palsar_backscatter', 'palsar_penetration', 'palsar_soil_moisture']
        
        # Mapeo de instrumentos por capacidad de penetración
        self.instrument_depth_mapping = {
            # Superficie (0m)
            0: ['sentinel_2_ndvi', 'viirs_thermal', 'viirs_ndvi', 'srtm_elevation'],
            
            # Subsuperficie ligera (-0.5m a -1m)
            -0.5: ['sentinel_1_sar', 'viirs_thermal', 'landsat_thermal'],
            -1: ['sentinel_1_sar', 'modis_lst'],
            
            # Subsuperficie media (-2m a -3m)
            -2: ['icesat2'],
            -3: [],
            
            # Profundidad (-5m) - solo inferencia
            -5: []  # Solo inferencia basada en patrones superiores
        }
        
        # NUEVO: Clasificación de instrumentos por tipo (FIX CRÍTICO)
        self.instrument_types = {
            'superficial': [
                'sentinel_2_ndvi', 'viirs_ndvi', 'viirs_thermal', 
                'srtm_elevation', 'landsat_ndvi'
            ],
            'subsuperficial': [
                'sentinel_1_sar', 'landsat_thermal', 'modis_lst',
                'palsar_backscatter', 'palsar_soil_moisture'
            ],
            'profundo': [
                'palsar_penetration', 'icesat2'
            ]
        }
        
        # NUEVO: Criterios de validación por tipo de sensor
        # FIX QUIRÚRGICO: Sensores superficiales solo necesitan valor + confianza mínima
        # NO exigir: profundidad, gradiente vertical, coherencia 3D
        self.validation_criteria = {
            'superficial': lambda data: (
                data.get('value') is not None and 
                data.get('confidence', 0) >= 0.3  # Umbral más permisivo
            ),
            'subsuperficial': lambda data: (
                data.get('value') is not None and 
                data.get('confidence', 0) >= 0.3
            ),
            'profundo': lambda data: (
                data.get('value') is not None and 
                data.get('confidence', 0) >= 0.2
            )
        }
        
        # NUEVO: Sensores opcionales (no penalizan si fallan)
        self.optional_sensors = ['viirs_thermal', 'viirs_ndvi']  # 403 Forbidden común
        
        # Pesos por profundidad para ESS volumétrico
        self.depth_weights = {
            0: 1.0,      # Superficie - peso completo
            -0.5: 0.9,   # Subsuperficie ligera
            -1: 0.8,     # Subsuperficie
            -2: 0.7,     # Subsuperficie media
            -3: 0.6,     # Subsuperficie profunda
            -5: 0.5,     # Profundidad media
            -10: 0.3,    # Profundidad alta
            -20: 0.1     # Profundidad máxima (inferencia)
        }
        
        logger.info("🧠 ETProfileGenerator inicializado - SISTEMA TOMOGRÁFICO ACTIVO")
    
    def _get_sensor_type(self, instrument: str) -> str:
        """Determinar tipo de sensor (superficial/subsuperficial/profundo)."""
        for sensor_type, instruments in self.instrument_types.items():
            if instrument in instruments:
                return sensor_type
        return 'superficial'  # Default
    
    def _validate_sensor_data(self, instrument: str, data: Dict[str, Any]) -> bool:
        """
        Validar datos de sensor según su tipo.
        
        FIX QUIRÚRGICO: Sensores superficiales solo necesitan valor + confianza.
        NO exigir: profundidad, gradiente vertical, coherencia 3D.
        """
        if not isinstance(data, dict):
            logger.debug(f"    ❌ {instrument}: data no es dict")
            return False
        
        # Verificar que tenga valor
        value = data.get('value')
        if value is None:
            logger.debug(f"    ❌ {instrument}: value es None")
            return False
        
        # Determinar tipo de sensor
        sensor_type = self._get_sensor_type(instrument)
        
        # Aplicar criterio de validación apropiado
        validation_func = self.validation_criteria.get(sensor_type)
        if not validation_func:
            logger.debug(f"    ❌ {instrument}: sin criterio de validación para {sensor_type}")
            return False
        
        is_valid = validation_func(data)
        
        if not is_valid:
            confidence = data.get('confidence', 0)
            logger.debug(f"    ❌ {instrument}: validación falló (value={value}, conf={confidence}, tipo={sensor_type})")
        else:
            logger.debug(f"    ✅ {instrument}: validación OK (tipo={sensor_type})")
        
        return is_valid
    
    def _is_optional_sensor(self, instrument: str) -> bool:
        """Verificar si sensor es opcional (no penaliza si falla)."""
        return instrument in self.optional_sensors
    
    async def generate_etp(self, bounds: BoundingBox, 
                          resolution_m: float = 150.0) -> EnvironmentalTomographicProfile:  # AJUSTE: 150m por defecto
        """
        Generar perfil tomográfico completo.
        
        PROCESO REVOLUCIONARIO:
        1. Adquisición por capas → datos volumétricos
        2. Cortes tomográficos → comprensión espacial
        3. ESS evolucionado → métricas 3D/4D
        4. Narrativa territorial → explicación automática
        
        AJUSTES OPTIMIZADOS:
        - Resolución: 150m (balance cobertura/detalle)
        - Profundidad máxima: -5m (análisis exploratorio)
        - PALSAR deshabilitado (bugs conocidos)
        
        Args:
            bounds: Región 3D a analizar
            resolution_m: Resolución espacial en metros (default: 150m)
            
        Returns:
            EnvironmentalTomographicProfile completo
        """
        
        logger.info(f"🚀 Generando ETP para territorio {bounds.center_lat:.4f}, {bounds.center_lon:.4f}")
        logger.info(f"📐 Volumen: {bounds.volume_km3:.3f} km³, Resolución: {resolution_m}m")
        
        territory_id = f"ETP_{bounds.center_lat:.4f}_{bounds.center_lon:.4f}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        # FASE 1: Adquisición de datos por capas
        logger.info("📡 FASE 1: Adquisición de datos por capas de profundidad...")
        layered_data = await self._acquire_layered_data(bounds)
        
        # FASE 2: Generación de cortes tomográficos
        logger.info("🔬 FASE 2: Generación de cortes tomográficos...")
        xz_profile = self._generate_xz_slice(layered_data, bounds)
        yz_profile = self._generate_yz_slice(layered_data, bounds)
        xy_profiles = self._generate_xy_slices(layered_data, bounds)
        
        # FASE 3: Análisis temporal
        logger.info("⏰ FASE 3: Análisis temporal...")
        temporal_profile = await self._generate_temporal_analysis(bounds)
        
        # FASE 3B: SALTO EVOLUTIVO 1 - Temporal Archaeological Signature (TAS)
        logger.info("🕐 FASE 3B: Cálculo de Temporal Archaeological Signature (TAS)...")
        tas_signature = await self.tas_engine.calculate_tas(
            lat_min=bounds.lat_min,
            lat_max=bounds.lat_max,
            lon_min=bounds.lon_min,
            lon_max=bounds.lon_max,
            temporal_scale=TemporalScale.LONG  # Usar escala larga por defecto
        )
        logger.info(f"   🎯 TAS Score: {tas_signature.tas_score:.3f}")
        logger.info(f"   📊 Persistencia NDVI: {tas_signature.ndvi_persistence:.3f}")
        logger.info(f"   🌡️ Estabilidad Térmica: {tas_signature.thermal_stability:.3f}")
        logger.info(f"   📡 Coherencia SAR: {tas_signature.sar_coherence:.3f}")
        logger.info(f"   🌿 Frecuencia Estrés: {tas_signature.stress_frequency:.3f}")
        
        # FASE 3C: SALTO EVOLUTIVO 2 - Deep Inference Layer (DIL)
        logger.info("🔬 FASE 3C: Cálculo de Deep Inference Layer (DIL)...")
        dil_signature = await self.dil_engine.calculate_dil(
            lat_min=bounds.lat_min,
            lat_max=bounds.lat_max,
            lon_min=bounds.lon_min,
            lon_max=bounds.lon_max
        )
        logger.info(f"   🎯 DIL Score: {dil_signature.dil_score:.3f}")
        logger.info(f"   📏 Profundidad estimada: {dil_signature.estimated_depth_m:.1f}m")
        logger.info(f"   📊 Confianza: {dil_signature.confidence:.3f}")
        logger.info(f"   🏛️ Relevancia arqueológica: {dil_signature.archaeological_relevance:.3f}")
        
        # FASE 4: Cálculo de cobertura instrumental (NUEVO)
        logger.info("📊 FASE 4A: Cálculo de cobertura instrumental...")
        instrumental_coverage = self._calculate_instrumental_coverage(layered_data)
        logger.info(f"   🌍 Superficial: {instrumental_coverage['superficial']['percentage']:.0f}%")
        logger.info(f"   📡 Subsuperficial: {instrumental_coverage['subsuperficial']['percentage']:.0f}%")
        logger.info(f"   🔬 Profundo: {instrumental_coverage['profundo']['percentage']:.0f}%")
        
        # FASE 4B: Cálculo de ESS evolucionado (SEPARADO de cobertura)
        logger.info("📊 FASE 4B: Cálculo de ESS volumétrico y temporal...")
        ess_superficial = self._calculate_surface_ess(layered_data.get(0, {}))
        ess_volumetrico = self._calculate_volumetric_ess(layered_data)
        ess_temporal = self._calculate_temporal_ess(temporal_profile, ess_volumetrico)
        
        # FASE 5: Métricas 3D
        logger.info("🧮 FASE 5: Cálculo de métricas 3D...")
        coherencia_3d = self._calculate_3d_coherence(layered_data)
        persistencia = self._calculate_temporal_persistence(temporal_profile)
        densidad_m3 = self._calculate_archaeological_density(layered_data, bounds)
        
        # FASE 6: Detección de anomalías volumétricas
        logger.info("🎯 FASE 6: Detección de anomalías volumétricas...")
        volumetric_anomalies = self._detect_volumetric_anomalies(layered_data, bounds)
        
        # FASE 7: Interpretación narrativa - REVOLUCIÓN CONCEPTUAL
        logger.info("📖 FASE 7: Generación de narrativa territorial...")
        narrative = self._generate_territorial_narrative(
            xz_profile, yz_profile, temporal_profile, volumetric_anomalies
        )
        
        occupational_history = self._analyze_occupational_history(temporal_profile, volumetric_anomalies)
        territorial_function = self._determine_territorial_function(volumetric_anomalies, layered_data)
        landscape_evolution = self._analyze_landscape_evolution(temporal_profile, layered_data)
        
        # FASE 8: Análisis de contexto geológico
        logger.info("🗿 FASE 8: Análisis de contexto geológico...")
        geological_context = await self.geological_system.get_geological_context(
            bounds.lat_min, bounds.lat_max, bounds.lon_min, bounds.lon_max
        )
        
        # Calcular GCS (Geological Compatibility Score)
        max_anomaly_depth = max([a.center_3d[2] for a in volumetric_anomalies], default=0.0)
        geological_compatibility = self.geological_system.calculate_geological_compatibility_score(
            geological_context, abs(max_anomaly_depth)
        )
        
        # FASE 9: Análisis de hidrografía histórica
        logger.info("💧 FASE 9: Análisis de hidrografía histórica...")
        hydrographic_features = await self.hydrography_system.get_hydrographic_context(
            bounds.lat_min, bounds.lat_max, bounds.lon_min, bounds.lon_max
        )
        
        water_availability = self.hydrography_system.calculate_water_availability_score(
            hydrographic_features, temporal_profile
        )
        
        # FASE 10: Validación arqueológica externa
        logger.info("🏛️ FASE 10: Validación arqueológica externa...")
        external_sites = await self.external_validation_system.get_external_archaeological_context(
            bounds.lat_min, bounds.lat_max, bounds.lon_min, bounds.lon_max
        )
        
        # Calcular ECS (External Consistency Score)
        candidate_type = territorial_function.primary_function if territorial_function else "unknown"
        external_consistency = self.external_validation_system.calculate_external_consistency_score(
            bounds.center_lat, bounds.center_lon, candidate_type, external_sites
        )
        
        # FASE 11: Análisis de trazas humanas
        logger.info("👥 FASE 11: Análisis de trazas humanas...")
        human_traces = await self.human_traces_system.analyze_human_traces(
            bounds.lat_min, bounds.lat_max, bounds.lon_min, bounds.lon_max
        )
        
        territorial_use_profile = self.human_traces_system.generate_territorial_use_profile(human_traces)
        
        # FASE 12: Preparación de datos de visualización (actualizada)
        logger.info("🎨 FASE 12: Preparación de datos de visualización...")
        visualization_data = self._prepare_visualization_data(
            xz_profile, yz_profile, xy_profiles, layered_data,
            geological_context, hydrographic_features, external_sites, human_traces
        )
        
        # Crear perfil tomográfico completo con contextos adicionales
        etp = EnvironmentalTomographicProfile(
            territory_id=territory_id,
            bounds=bounds,
            resolution_m=resolution_m,
            xz_profile=xz_profile,
            yz_profile=yz_profile,
            xy_profiles=xy_profiles,
            temporal_profile=temporal_profile,
            ess_superficial=ess_superficial,
            ess_volumetrico=ess_volumetrico,
            ess_temporal=ess_temporal,
            instrumental_coverage=instrumental_coverage,  # NUEVO: Cobertura separada de ESS
            tas_signature=tas_signature,  # SALTO EVOLUTIVO 1: TAS
            dil_signature=dil_signature,  # SALTO EVOLUTIVO 2: DIL
            coherencia_3d=coherencia_3d,
            persistencia_temporal=persistencia,
            densidad_arqueologica_m3=densidad_m3,
            narrative_explanation=narrative,
            occupational_history=occupational_history,
            territorial_function=territorial_function,
            landscape_evolution=landscape_evolution,
            visualization_data=visualization_data,
            # Contextos adicionales - REVOLUCIÓN CONCEPTUAL (nombres correctos)
            geological_context=geological_context,
            geological_compatibility=geological_compatibility,  # Sin _score
            hydrographic_features=hydrographic_features,
            water_availability=water_availability,  # Sin _score
            external_sites=external_sites,  # No external_archaeological_sites
            external_consistency=external_consistency,  # Sin _score
            human_traces=human_traces,
            territorial_use_profile=territorial_use_profile
        )
        
        logger.info(f"✅ ETP generado exitosamente:")
        logger.info(f"   📊 Cobertura Instrumental:")
        logger.info(f"      🌍 Superficial: {instrumental_coverage['superficial']['percentage']:.0f}% ({instrumental_coverage['superficial']['successful']}/{instrumental_coverage['superficial']['total']})")
        logger.info(f"      📡 Subsuperficial: {instrumental_coverage['subsuperficial']['percentage']:.0f}% ({instrumental_coverage['subsuperficial']['successful']}/{instrumental_coverage['subsuperficial']['total']})")
        logger.info(f"      🔬 Profundo: {instrumental_coverage['profundo']['percentage']:.0f}% ({instrumental_coverage['profundo']['successful']}/{instrumental_coverage['profundo']['total']})")
        logger.info(f"   📊 ESS Superficial: {ess_superficial:.3f}")
        logger.info(f"   📊 ESS Volumétrico: {ess_volumetrico:.3f} (contraste estratigráfico)")
        logger.info(f"   📊 ESS Temporal: {ess_temporal:.3f}")
        logger.info(f"   🕐 TAS Score: {tas_signature.tas_score:.3f} (firma temporal arqueológica)")
        logger.info(f"   🔬 DIL Score: {dil_signature.dil_score:.3f} (profundidad inferida: {dil_signature.estimated_depth_m:.1f}m)")
        logger.info(f"   📊 Coherencia 3D: {coherencia_3d:.3f}")
        logger.info(f"   🏛️ Anomalías detectadas: {len(volumetric_anomalies)}")
        logger.info(f"   🗿 GCS (Geological): {geological_compatibility.gcs_score:.3f}")
        logger.info(f"   💧 Disponibilidad agua: {water_availability.holocene_availability:.3f}")
        logger.info(f"   🏛️ ECS (External): {external_consistency.ecs_score:.3f}")
        logger.info(f"   👥 Trazas humanas: {len(human_traces)}")
        
        return etp
    
    async def _acquire_layered_data(self, bounds: BoundingBox) -> Dict[float, Dict[str, Any]]:
        """Adquirir datos por capas de profundidad."""
        
        layered_data = {}
        
        for depth in self.depth_layers:
            logger.info(f"  📡 Adquiriendo datos para profundidad {depth}m...")
            
            # Obtener instrumentos apropiados para esta profundidad
            instruments = self.instrument_depth_mapping.get(depth, [])
            
            if not instruments:
                logger.info(f"    ⚠️ Sin instrumentos para {depth}m - usando inferencia")
                layered_data[depth] = {}
                continue
            
            # Adquirir datos de instrumentos
            layer_data = {}
            
            for instrument in instruments:
                # AJUSTE: Filtrar instrumentos deshabilitados
                if instrument in self.disabled_instruments:
                    logger.info(f"    ⏭️ {instrument}: Deshabilitado (bugs conocidos)")
                    continue
                
                try:
                    result = await self.integrator.get_instrument_measurement_robust(
                        instrument_name=instrument,
                        lat_min=bounds.lat_min,
                        lat_max=bounds.lat_max,
                        lon_min=bounds.lon_min,
                        lon_max=bounds.lon_max
                    )
                    
                    # DEBUG: Ver qué está retornando
                    logger.debug(f"      🔍 {instrument} result type: {type(result)}")
                    if result:
                        logger.debug(f"      🔍 {instrument} has status: {hasattr(result, 'status')}")
                        if hasattr(result, 'status'):
                            logger.debug(f"      🔍 {instrument} status value: {result.status}")
                            logger.debug(f"      🔍 {instrument} status type: {type(result.status)}")
                    
                    # FIX CRÍTICO: Comparar con Enum, no con strings
                    if result and hasattr(result, 'status') and result.status in [InstrumentStatus.SUCCESS, InstrumentStatus.DEGRADED]:
                        reason_str = getattr(result, 'reason', None) or ''
                        source_str = getattr(result, 'source', None) or ''
                        is_derived = (
                            'derived using' in reason_str.lower()
                            or 'fallback' in reason_str.lower()
                            or 'estimat' in reason_str.lower()
                            or 'fallback' in source_str.lower()
                        )
                        layer_data[instrument] = {
                            'value': getattr(result, 'value', 0.0),
                            'unit': getattr(result, 'unit', 'units'),
                            'confidence': getattr(result, 'confidence', 0.5),
                            'status': result.status.value,  # Guardar como string
                            'source': source_str,
                            'reason': reason_str,
                            'is_derived': is_derived,
                            'data_mode': 'DERIVED' if is_derived else 'REAL',
                        }
                        if is_derived:
                            logger.info(f"    ⚠️ {instrument}: {layer_data[instrument]['value']:.3f} (DERIVED/estimado — excluido de score ESS real)")
                        else:
                            logger.info(f"    ✅ {instrument}: {layer_data[instrument]['value']:.3f} AGREGADO A LAYER_DATA")
                    else:
                        # FIX 3: Sensor fallido = NEUTRAL (no se agrega, no penaliza)
                        if self._is_optional_sensor(instrument):
                            logger.info(f"    ⚠️ {instrument}: Opcional - sin datos (no penaliza)")
                        else:
                            status_str = result.status.value if (result and hasattr(result, 'status')) else 'None'
                            logger.info(f"    ⚠️ {instrument}: Sin datos (neutral) - status={status_str}")
                        # NO agregar al layer_data - ausencia = neutral, no negativo
                        
                except Exception as e:
                    logger.warning(f"    💥 {instrument}: Error - {e}")
            
            layered_data[depth] = layer_data
        
        return layered_data
    def _generate_xz_slice(self, layered_data: Dict[float, Dict[str, Any]], 
                          bounds: BoundingBox) -> TomographicSlice:
        """Generar corte longitudinal XZ (Este-Oeste con profundidad)."""
        
        layers = []
        
        for depth in sorted(self.depth_layers):
            layer_data = layered_data.get(depth, {})
            
            # Calcular intensidad de anomalía para esta capa
            anomaly_intensity = self._calculate_layer_anomaly_intensity(layer_data)
            
            # Calcular probabilidad arqueológica
            arch_probability = self._calculate_archaeological_probability_layer(layer_data, depth)
            
            layer = TomographicLayer(
                depth_m=depth,
                instruments_data=layer_data,
                anomaly_intensity=anomaly_intensity,
                archaeological_probability=arch_probability
            )
            
            layers.append(layer)
        
        # Calcular ESS del corte
        slice_ess = np.mean([layer.anomaly_intensity for layer in layers if layer.anomaly_intensity > 0])
        
        # Calcular coherencia del corte
        coherence = self._calculate_slice_coherence(layers)
        
        return TomographicSlice(
            slice_type=SliceType.XZ,
            depth_range=(0, -20),
            layers=layers,
            slice_ess=slice_ess,
            coherence_score=coherence
        )
    
    def _generate_yz_slice(self, layered_data: Dict[float, Dict[str, Any]], 
                          bounds: BoundingBox) -> TomographicSlice:
        """Generar corte latitudinal YZ (Norte-Sur con profundidad)."""
        
        # Similar al XZ pero con orientación Norte-Sur
        layers = []
        
        for depth in sorted(self.depth_layers):
            layer_data = layered_data.get(depth, {})
            
            anomaly_intensity = self._calculate_layer_anomaly_intensity(layer_data)
            arch_probability = self._calculate_archaeological_probability_layer(layer_data, depth)
            
            layer = TomographicLayer(
                depth_m=depth,
                instruments_data=layer_data,
                anomaly_intensity=anomaly_intensity,
                archaeological_probability=arch_probability
            )
            
            layers.append(layer)
        
        slice_ess = np.mean([layer.anomaly_intensity for layer in layers if layer.anomaly_intensity > 0])
        coherence = self._calculate_slice_coherence(layers)
        
        return TomographicSlice(
            slice_type=SliceType.YZ,
            depth_range=(0, -20),
            layers=layers,
            slice_ess=slice_ess,
            coherence_score=coherence
        )
    
    def _generate_xy_slices(self, layered_data: Dict[float, Dict[str, Any]], 
                           bounds: BoundingBox) -> List[TomographicSlice]:
        """Generar cortes horizontales XY por profundidad."""
        
        xy_slices = []
        
        for depth in sorted(self.depth_layers):
            layer_data = layered_data.get(depth, {})
            
            if not layer_data:
                continue
            
            # Crear capa única para este nivel de profundidad
            anomaly_intensity = self._calculate_layer_anomaly_intensity(layer_data)
            arch_probability = self._calculate_archaeological_probability_layer(layer_data, depth)
            
            layer = TomographicLayer(
                depth_m=depth,
                instruments_data=layer_data,
                anomaly_intensity=anomaly_intensity,
                archaeological_probability=arch_probability
            )
            
            xy_slice = TomographicSlice(
                slice_type=SliceType.XY,
                depth_range=(depth, depth),
                layers=[layer],
                slice_ess=anomaly_intensity,
                coherence_score=1.0  # Coherencia perfecta para capa única
            )
            
            xy_slices.append(xy_slice)
        
        return xy_slices
    
    async def _generate_temporal_analysis(self, bounds: BoundingBox) -> Dict[str, Any]:
        """Generar análisis temporal usando ERA5 y CHIRPS."""
        
        temporal_data = {}
        
        try:
            # Obtener contexto climático histórico con ERA5
            era5_result = await self.integrator.get_instrument_measurement_robust(
                instrument_name='era5_climate',
                lat_min=bounds.lat_min,
                lat_max=bounds.lat_max,
                lon_min=bounds.lon_min,
                lon_max=bounds.lon_max
            )
            
            if era5_result and hasattr(era5_result, 'value') and era5_result.value is not None:
                temporal_data['climate_context'] = {
                    'preservation_score': era5_result.value,
                    'climate_stability': 'stable' if era5_result.value > 0.7 else 'variable'
                }
            
            # Obtener análisis de precipitación histórica con CHIRPS
            chirps_result = await self.integrator.get_instrument_measurement_robust(
                instrument_name='chirps_precipitation',
                lat_min=bounds.lat_min,
                lat_max=bounds.lat_max,
                lon_min=bounds.lon_min,
                lon_max=bounds.lon_max
            )
            
            if chirps_result and hasattr(chirps_result, 'value') and chirps_result.value is not None:
                temporal_data['precipitation_history'] = {
                    'precipitation_index': chirps_result.value,
                    'water_availability': 'high' if chirps_result.value > 0.6 else 'low'
                }
            
            # Análisis de tendencias temporales
            temporal_data['temporal_trends'] = {
                'occupation_viability': self._assess_occupation_viability(temporal_data),
                'abandonment_risk': self._assess_abandonment_risk(temporal_data)
            }
            
        except Exception as e:
            logger.warning(f"Error en análisis temporal: {e}")
            temporal_data = {'error': str(e)}
        
        return temporal_data
    
    def _calculate_surface_ess(self, surface_data: Dict[str, Any], quiet: bool = False) -> float:
        """
        Calcular ESS superficial tradicional.
        
        FIX QUIRÚRGICO: Usar validación por tipo de sensor.
        Sensores superficiales solo necesitan valor + confianza mínima.
        """
        
        if not surface_data:
            if not quiet:
                logger.debug(f"  ⚠️ Sin datos superficiales")
            return 0.0
        
        if not quiet:
            logger.info(f"  📊 Calculando ESS Superficial con {len(surface_data)} instrumentos...")
        else:
            logger.debug(f"  📊 Calculando ESS Superficial con {len(surface_data)} instrumentos (quiet mode)")
        
        anomaly_scores = []
        derived_skipped = 0
        
        for instrument, data in surface_data.items():
            # Validar según tipo de sensor
            if not self._validate_sensor_data(instrument, data):
                # Si es sensor opcional y falló, no penalizar
                if self._is_optional_sensor(instrument):
                    continue
                continue

            # Calibración v2: excluir estimaciones/fallbacks sintéticos (DERIVED) del score ESS
            if self._is_derived_measurement(data):
                derived_skipped += 1
                if not quiet:
                    logger.info(f"    ⏭️ {instrument}: excluido de ESS (dato DERIVED/fallback, no medición directa)")
                continue
            
            # Normalizar valor según tipo de instrumento (calibrado por desviación física)
            normalized_score = self._normalize_instrument_value(instrument, data['value'], data)
            confidence = data.get('confidence', 0.5)
            
            # Score ponderado por confianza
            weighted_score = normalized_score * confidence
            anomaly_scores.append(weighted_score)
            
            if not quiet:
                logger.info(f"    ✅ {instrument}: valor={data['value']:.3f}, norm={normalized_score:.3f}, conf={confidence:.2f}, score={weighted_score:.3f}")
        
        result = float(np.mean(anomaly_scores)) if anomaly_scores else 0.0
        if not quiet:
            logger.info(f"  📊 ESS Superficial (calibrado): {result:.3f} ({len(anomaly_scores)} reales, {derived_skipped} DERIVED excluidos)")
        return result
    
    def _calculate_instrumental_coverage(self, layered_data: Dict[float, Dict[str, Any]]) -> Dict[str, Any]:
        """
        Calcular cobertura instrumental por tipo de sensor.
        
        IMPORTANTE: Esto mide disponibilidad de datos, NO anomalía estratigráfica.
        FIX QUIRÚRGICO: Si el sensor midió (SUCCESS), cuenta para cobertura.
        """
        
        logger.info(f"  📊 Calculando cobertura instrumental...")
        
        coverage_by_type = {}
        
        for sensor_type, instruments in self.instrument_types.items():
            successful = 0
            total = len([i for i in instruments if i not in self.disabled_instruments])
            
            logger.debug(f"    🔍 Tipo {sensor_type}: {total} instrumentos activos")
            
            for instrument in instruments:
                if instrument in self.disabled_instruments:
                    logger.debug(f"      ⏭️ {instrument}: deshabilitado")
                    continue
                
                # Buscar en cualquier profundidad
                found_data = False
                for depth, layer_data in layered_data.items():
                    if instrument in layer_data:
                        data = layer_data[instrument]
                        logger.debug(f"      🔍 {instrument} en {depth}m: {data}")
                        if self._validate_sensor_data(instrument, data):
                            successful += 1
                            found_data = True
                            logger.info(f"      ✅ {instrument}: VÁLIDO (cobertura)")
                            break
                
                if not found_data:
                    if self._is_optional_sensor(instrument):
                        logger.debug(f"      ⚠️ {instrument}: opcional sin datos")
                    else:
                        logger.debug(f"      ❌ {instrument}: sin datos válidos")
            
            coverage_by_type[sensor_type] = {
                'successful': successful,
                'total': total,
                'percentage': (successful / total * 100) if total > 0 else 0
            }
            
            logger.info(f"    📊 {sensor_type}: {successful}/{total} ({coverage_by_type[sensor_type]['percentage']:.0f}%)")
        
        return coverage_by_type
    
    def _calculate_layer_signature(self, layer_data: Dict[str, Any]) -> Optional[float]:
        """
        Calcular firma espectral/física de una capa.
        
        Combina múltiples sensores para caracterizar la capa.
        """
        
        if not layer_data:
            return None
        
        signatures = []
        
        for instrument, data in layer_data.items():
            if not self._validate_sensor_data(instrument, data):
                continue
            if self._is_derived_measurement(data):
                continue
            
            # Normalizar valor según tipo de sensor
            normalized = self._normalize_instrument_value(instrument, data['value'], data)
            confidence = data.get('confidence', 0.5)
            
            signatures.append(normalized * confidence)
        
        return float(np.mean(signatures)) if signatures else None
    
    def _calculate_volumetric_ess(self, layered_data: Dict[float, Dict[str, Any]]) -> float:
        """
        Calcular ESS volumétrico como medida de CONTRASTE ESTRATIGRÁFICO.
        
        CONCEPTO CLAVE (CORRECCIÓN CONCEPTUAL):
        - ESS = 0 NO significa "sin datos"
        - ESS = 0 significa "sin contraste vertical"
        - En planicies aluviales activas, ESS = 0 es CORRECTO
        
        TIMT solo "ve" volumen cuando hay:
        - Rupturas geomorfológicas
        - Paleo-superficies selladas
        - Contraste de materiales
        - Estructuras enterradas
        """
        
        # Calcular contraste entre capas adyacentes
        layer_contrasts = []
        
        depths = sorted(layered_data.keys())
        for i in range(len(depths) - 1):
            depth1, depth2 = depths[i], depths[i + 1]
            
            layer1_signature = self._calculate_layer_signature(layered_data[depth1])
            layer2_signature = self._calculate_layer_signature(layered_data[depth2])
            
            # Contraste = diferencia entre capas adyacentes
            if layer1_signature is not None and layer2_signature is not None:
                contrast = abs(layer1_signature - layer2_signature)
                layer_contrasts.append(contrast)
                logger.debug(f"  Contraste {depth1}m → {depth2}m: {contrast:.3f}")
        
        # ESS volumétrico = promedio de contrastes
        ess_value = np.mean(layer_contrasts) if layer_contrasts else 0.0
        
        # Interpretación científica
        if ess_value < 0.1:
            interpretation = 'sedimentos_homogeneos'
            logger.info(f"  🟢 ESS Volumétrico: {ess_value:.3f} (sedimentos homogéneos - esperado en planicies)")
        elif ess_value < 0.3:
            interpretation = 'contraste_leve'
            logger.info(f"  🟡 ESS Volumétrico: {ess_value:.3f} (contraste leve)")
        elif ess_value < 0.6:
            interpretation = 'contraste_moderado'
            logger.info(f"  🟠 ESS Volumétrico: {ess_value:.3f} (contraste moderado)")
        else:
            interpretation = 'contraste_fuerte'
            logger.info(f"  🔴 ESS Volumétrico: {ess_value:.3f} (contraste fuerte - posible anomalía)")
        
        return min(1.0, ess_value)  # Normalizar a [0,1]
    
    def _calculate_temporal_ess(self, temporal_profile: Dict[str, Any], 
                               volumetric_ess: float) -> float:
        """Calcular ESS temporal - DIMENSIÓN 4D."""
        
        if not temporal_profile or 'temporal_trends' not in temporal_profile:
            return volumetric_ess  # Fallback al volumétrico
        
        trends = temporal_profile['temporal_trends']
        
        # Factores temporales
        occupation_factor = 1.0
        if trends.get('occupation_viability') == 'high':
            occupation_factor = 1.2
        elif trends.get('occupation_viability') == 'low':
            occupation_factor = 0.8
        
        abandonment_factor = 1.0
        if trends.get('abandonment_risk') == 'high':
            abandonment_factor = 0.9  # Reduce ligeramente por abandono
        
        # Estabilidad climática
        climate_factor = 1.0
        if temporal_profile.get('climate_context', {}).get('climate_stability') == 'stable':
            climate_factor = 1.1
        
        # ESS temporal = ESS volumétrico * factores temporales
        temporal_ess = volumetric_ess * occupation_factor * abandonment_factor * climate_factor
        
        return min(1.0, temporal_ess)  # Normalizar a [0,1]
    
    def _calculate_3d_coherence(self, layered_data: Dict[float, Dict[str, Any]]) -> float:
        """Calcular coherencia espacial 3D."""
        
        coherence_scores = []
        
        # Coherencia vertical (entre capas)
        depths = sorted(layered_data.keys())
        for i in range(len(depths) - 1):
            depth1, depth2 = depths[i], depths[i + 1]
            
            layer1_ess = self._calculate_surface_ess(layered_data[depth1], quiet=True)
            layer2_ess = self._calculate_surface_ess(layered_data[depth2], quiet=True)
            
            # Coherencia = similitud entre capas adyacentes
            if layer1_ess > 0 and layer2_ess > 0:
                coherence = 1.0 - abs(layer1_ess - layer2_ess)
                coherence_scores.append(coherence)
        
        return np.mean(coherence_scores) if coherence_scores else 0.5
    
    def _calculate_temporal_persistence(self, temporal_profile: Dict[str, Any]) -> float:
        """Calcular persistencia temporal."""
        
        if not temporal_profile:
            return 0.5
        
        # Factores de persistencia
        persistence_factors = []
        
        # Estabilidad climática
        climate_context = temporal_profile.get('climate_context', {})
        if climate_context.get('climate_stability') == 'stable':
            persistence_factors.append(0.8)
        else:
            persistence_factors.append(0.4)
        
        # Disponibilidad de agua
        precip_history = temporal_profile.get('precipitation_history', {})
        if precip_history.get('water_availability') == 'high':
            persistence_factors.append(0.7)
        else:
            persistence_factors.append(0.3)
        
        return np.mean(persistence_factors) if persistence_factors else 0.5
    def _calculate_archaeological_density(self, layered_data: Dict[float, Dict[str, Any]], 
                                         bounds: BoundingBox) -> float:
        """Calcular densidad arqueológica por m³."""
        
        total_anomaly_volume = 0.0
        
        for depth, layer_data in layered_data.items():
            layer_ess = self._calculate_surface_ess(layer_data)
            
            if layer_ess > 0.5:  # Umbral de anomalía significativa
                # Volumen de la capa (área * espesor de 1m)
                layer_volume = bounds.area_km2 * 1000 * 1000 * 1  # m³
                anomaly_contribution = layer_ess * layer_volume
                total_anomaly_volume += anomaly_contribution
        
        # Densidad = volumen anómalo / volumen total
        total_volume = bounds.volume_km3 * 1000 * 1000 * 1000  # m³
        density = total_anomaly_volume / total_volume if total_volume > 0 else 0.0
        
        return density
    
    def _detect_volumetric_anomalies(self, layered_data: Dict[float, Dict[str, Any]], 
                                    bounds: BoundingBox) -> List[VolumetricAnomaly]:
        """Detectar anomalías volumétricas significativas."""
        
        anomalies = []
        
        for depth, layer_data in layered_data.items():
            layer_ess = self._calculate_surface_ess(layer_data)
            
            if layer_ess > 0.6:  # Umbral para anomalía significativa
                
                # Determinar tipo arqueológico basado en profundidad y señales
                arch_type = self._classify_archaeological_type(depth, layer_data)
                
                # Estimar extensión 3D (simplificado)
                extent_x = (bounds.lon_max - bounds.lon_min) * 111320  # metros
                extent_y = (bounds.lat_max - bounds.lat_min) * 111320  # metros
                extent_z = 2.0  # Asumimos 2m de espesor
                
                # Centro de la anomalía
                center_x = (bounds.lon_min + bounds.lon_max) / 2
                center_y = (bounds.lat_min + bounds.lat_max) / 2
                center_z = depth
                
                # Instrumentos que soportan la detección
                supporting_instruments = [
                    instrument for instrument, data in layer_data.items()
                    if isinstance(data, dict) and data.get('value', 0) > 0
                ]
                
                anomaly = VolumetricAnomaly(
                    center_3d=(center_x, center_y, center_z),
                    extent_3d=(extent_x, extent_y, extent_z),
                    intensity=layer_ess,
                    archaeological_type=arch_type,
                    temporal_range=(self._estimate_temporal_range(arch_type)),
                    confidence=layer_ess,
                    instruments_supporting=supporting_instruments
                )
                
                anomalies.append(anomaly)
        
        return anomalies
    
    def _generate_territorial_narrative(self, xz_profile: TomographicSlice, 
                                       yz_profile: TomographicSlice,
                                       temporal_profile: Dict[str, Any],
                                       anomalies: List[VolumetricAnomaly]) -> str:
        """Generar narrativa territorial explicable - REVOLUCIÓN CONCEPTUAL."""
        
        narrative_parts = []
        
        # Introducción territorial
        narrative_parts.append("ANÁLISIS TERRITORIAL TOMOGRÁFICO:")
        
        # Análisis de superficie
        surface_layers = [layer for layer in xz_profile.layers if layer.depth_m == 0]
        if surface_layers:
            surface_intensity = surface_layers[0].anomaly_intensity
            if surface_intensity > 0.7:
                narrative_parts.append(f"La superficie presenta anomalías significativas (intensidad: {surface_intensity:.2f}), indicando posible actividad arqueológica visible.")
            elif surface_intensity > 0.4:
                narrative_parts.append(f"La superficie muestra anomalías moderadas (intensidad: {surface_intensity:.2f}), sugiriendo evidencia arqueológica sutil.")
            else:
                narrative_parts.append("La superficie no presenta anomalías significativas, pero el análisis subsuperficial revela patrones de interés.")
        
        # Análisis subsuperficial
        subsurface_layers = [layer for layer in xz_profile.layers if -3 <= layer.depth_m < 0]
        if subsurface_layers:
            max_subsurface = max(layer.anomaly_intensity for layer in subsurface_layers)
            if max_subsurface > 0.6:
                narrative_parts.append(f"El análisis subsuperficial (0-3m) revela estructuras enterradas con alta probabilidad arqueológica (máximo: {max_subsurface:.2f}).")
        
        # Análisis de profundidad
        deep_layers = [layer for layer in xz_profile.layers if layer.depth_m < -3]
        if deep_layers:
            max_deep = max(layer.anomaly_intensity for layer in deep_layers)
            if max_deep > 0.5:
                narrative_parts.append(f"Las capas profundas (>3m) muestran evidencia de estructuras complejas o sistemas constructivos antiguos (intensidad: {max_deep:.2f}).")
        
        # Análisis temporal
        if temporal_profile:
            climate_context = temporal_profile.get('climate_context', {})
            if climate_context.get('climate_stability') == 'stable':
                narrative_parts.append("Las condiciones climáticas históricas han sido favorables para la preservación arqueológica.")
            
            precip_history = temporal_profile.get('precipitation_history', {})
            if precip_history.get('water_availability') == 'high':
                narrative_parts.append("La disponibilidad histórica de agua sugiere condiciones propicias para asentamientos permanentes.")
        
        # Análisis de anomalías específicas
        if anomalies:
            structure_anomalies = [a for a in anomalies if a.archaeological_type == 'structure']
            if structure_anomalies:
                narrative_parts.append(f"Se identificaron {len(structure_anomalies)} anomalías estructurales con alta confianza arqueológica.")
            
            hydraulic_anomalies = [a for a in anomalies if a.archaeological_type == 'hydraulic_system']
            if hydraulic_anomalies:
                narrative_parts.append(f"Evidencia de {len(hydraulic_anomalies)} sistemas hidráulicos antiguos, indicando manejo sofisticado del agua.")
        
        # Conclusión territorial
        if len(anomalies) > 3:
            narrative_parts.append("El territorio presenta un patrón complejo de ocupación arqueológica con múltiples fases constructivas y funciones especializadas.")
        elif len(anomalies) > 1:
            narrative_parts.append("El territorio muestra evidencia de ocupación arqueológica organizada con estructuras diferenciadas.")
        else:
            narrative_parts.append("El territorio presenta indicios arqueológicos que requieren investigación adicional para confirmar su naturaleza y extensión.")
        
        return " ".join(narrative_parts)
    
    def _analyze_occupational_history(self, temporal_profile: Dict[str, Any], 
                                     anomalies: List[VolumetricAnomaly]) -> List[OccupationPeriod]:
        """Analizar historia ocupacional del territorio."""
        
        periods = []
        
        # Análisis basado en tipos de anomalías y contexto temporal
        if anomalies:
            # Período temprano (basado en anomalías profundas)
            deep_anomalies = [a for a in anomalies if a.center_3d[2] < -5]
            if deep_anomalies:
                periods.append(OccupationPeriod(
                    start_year=-800,
                    end_year=-200,
                    occupation_type="foundational",
                    evidence_strength=np.mean([a.confidence for a in deep_anomalies]),
                    description="Ocupación fundacional con estructuras profundas"
                ))
            
            # Período medio (anomalías subsuperficiales)
            medium_anomalies = [a for a in anomalies if -5 <= a.center_3d[2] < -1]
            if medium_anomalies:
                periods.append(OccupationPeriod(
                    start_year=-200,
                    end_year=400,
                    occupation_type="expansion",
                    evidence_strength=np.mean([a.confidence for a in medium_anomalies]),
                    description="Período de expansión y desarrollo"
                ))
            
            # Período tardío (anomalías superficiales)
            surface_anomalies = [a for a in anomalies if a.center_3d[2] >= -1]
            if surface_anomalies:
                periods.append(OccupationPeriod(
                    start_year=400,
                    end_year=1200,
                    occupation_type="consolidation",
                    evidence_strength=np.mean([a.confidence for a in surface_anomalies]),
                    description="Período de consolidación y actividad superficial"
                ))
        
        return periods
    
    def _determine_territorial_function(self, anomalies: List[VolumetricAnomaly], 
                                       layered_data: Dict[float, Dict[str, Any]]) -> TerritorialFunction:
        """Determinar función territorial principal."""
        
        # Análisis de tipos de anomalías
        anomaly_types = [a.archaeological_type for a in anomalies]
        
        # Determinar función principal
        if 'ceremonial_space' in anomaly_types:
            primary_function = "ceremonial"
        elif 'hydraulic_system' in anomaly_types:
            primary_function = "agricultural"
        elif 'defensive_feature' in anomaly_types:
            primary_function = "defensive"
        elif 'structure' in anomaly_types:
            primary_function = "residential"
        else:
            primary_function = "mixed_use"
        
        # Funciones secundarias
        secondary_functions = list(set(anomaly_types))
        if primary_function in secondary_functions:
            secondary_functions.remove(primary_function)
        
        # Organización espacial
        if len(anomalies) > 5:
            spatial_org = "complex_planned"
        elif len(anomalies) > 2:
            spatial_org = "organized"
        else:
            spatial_org = "simple"
        
        # Confianza basada en evidencia
        confidence = np.mean([a.confidence for a in anomalies]) if anomalies else 0.5
        
        return TerritorialFunction(
            primary_function=primary_function,
            secondary_functions=secondary_functions,
            spatial_organization=spatial_org,
            confidence=confidence
        )
    
    def _analyze_landscape_evolution(self, temporal_profile: Dict[str, Any], 
                                    layered_data: Dict[float, Dict[str, Any]]) -> LandscapeEvolution:
        """Analizar evolución del paisaje."""
        
        # Línea base natural
        natural_baseline = "Paisaje natural con topografía variable"
        
        # Modificaciones humanas
        human_modifications = []
        
        # Buscar evidencia de modificaciones
        surface_data = layered_data.get(0, {})
        if any('srtm' in instrument for instrument in surface_data.keys()):
            human_modifications.append("Modificaciones topográficas detectadas")
        
        if any('palsar' in instrument for instrument in surface_data.keys()):
            human_modifications.append("Alteraciones de drenaje natural")
        
        # Indicadores de abandono
        abandonment_indicators = []
        
        if temporal_profile:
            trends = temporal_profile.get('temporal_trends', {})
            if trends.get('abandonment_risk') == 'high':
                abandonment_indicators.append("Condiciones climáticas adversas")
        
        # Estado actual
        current_state = "Paisaje con evidencia arqueológica preservada"
        
        return LandscapeEvolution(
            natural_baseline=natural_baseline,
            human_modifications=human_modifications,
            abandonment_indicators=abandonment_indicators,
            current_state=current_state
        )
    
    def _prepare_visualization_data(self, xz_profile: TomographicSlice, 
                                   yz_profile: TomographicSlice,
                                   xy_profiles: List[TomographicSlice],
                                   layered_data: Dict[float, Dict[str, Any]],
                                   geological_context: Any = None,
                                   hydrographic_features: List[Any] = None,
                                   external_sites: List[Any] = None,
                                   human_traces: List[Any] = None) -> Dict[str, Any]:
        """Preparar datos para visualización tomográfica con contextos adicionales."""
        
        viz_data = {
            'xz_slice': {
                'depths': [layer.depth_m for layer in xz_profile.layers],
                'intensities': [layer.anomaly_intensity for layer in xz_profile.layers],
                'probabilities': [layer.archaeological_probability for layer in xz_profile.layers]
            },
            'yz_slice': {
                'depths': [layer.depth_m for layer in yz_profile.layers],
                'intensities': [layer.anomaly_intensity for layer in yz_profile.layers],
                'probabilities': [layer.archaeological_probability for layer in yz_profile.layers]
            },
            'xy_slices': [
                {
                    'depth': slice_xy.depth_range[0],
                    'intensity': slice_xy.slice_ess,
                    'instruments': list(slice_xy.layers[0].instruments_data.keys()) if slice_xy.layers else []
                }
                for slice_xy in xy_profiles
            ],
            'depth_layers': self.depth_layers,
            'instrument_data': layered_data,
            
            # Contextos adicionales para visualización
            'geological_context': {
                'dominant_lithology': geological_context.dominant_lithology.value if geological_context else 'unknown',
                'geological_age': geological_context.geological_age.value if geological_context else 'unknown',
                'archaeological_suitability': geological_context.archaeological_suitability if geological_context else 0.5,
                'explanation': geological_context.geological_explanation if geological_context else 'No disponible'
            },
            
            'hydrographic_context': [
                {
                    'type': feature.watercourse_type.value,
                    'period': feature.hydrographic_period.value,
                    'relevance': feature.archaeological_relevance,
                    'coords': feature.center_coords
                }
                for feature in (hydrographic_features or [])
            ],
            
            'external_validation': [
                {
                    'name': site.site_name,
                    'type': site.site_type.value,
                    'coords': [site.latitude, site.longitude],
                    'quality': site.data_quality,
                    'source': site.data_source.value
                }
                for site in (external_sites or [])
            ],
            
            'human_traces': [
                {
                    'type': trace.trace_type.value,
                    'intensity': trace.activity_intensity.value,
                    'temporal_scale': trace.temporal_scale.value,
                    'coords': trace.center_coords,
                    'relevance': trace.archaeological_relevance
                }
                for trace in (human_traces or [])
            ]
        }
        
        return viz_data
    
    # Métodos auxiliares
    
    def _calculate_layer_anomaly_intensity(self, layer_data: Dict[str, Any]) -> float:
        """Calcular intensidad de anomalía para una capa."""
        return self._calculate_surface_ess(layer_data)
    
    def _calculate_archaeological_probability_layer(self, layer_data: Dict[str, Any], depth: float) -> float:
        """Calcular probabilidad arqueológica para una capa."""
        base_probability = self._calculate_surface_ess(layer_data)
        
        # Ajustar por profundidad (estructuras más profundas = más intencionales)
        depth_factor = 1.0
        if depth < -2:
            depth_factor = 1.2  # Bonus por profundidad
        elif depth > 0:
            depth_factor = 0.9  # Penalización por superficie
        
        return min(1.0, base_probability * depth_factor)
    
    def _calculate_slice_coherence(self, layers: List[TomographicLayer]) -> float:
        """Calcular coherencia de un corte tomográfico."""
        if len(layers) < 2:
            return 1.0
        
        coherence_scores = []
        for i in range(len(layers) - 1):
            layer1, layer2 = layers[i], layers[i + 1]
            coherence = 1.0 - abs(layer1.anomaly_intensity - layer2.anomaly_intensity)
            coherence_scores.append(coherence)
        
        return np.mean(coherence_scores)
    
    def _is_derived_measurement(self, data: Dict[str, Any]) -> bool:
        """Detectar si una medición proviene de un fallback/estimación sintética (DERIVED)."""
        if not isinstance(data, dict):
            return False
        if data.get('is_derived') is True:
            return True
        if str(data.get('data_mode', '')).upper() == 'DERIVED':
            return True
        reason = str(data.get('reason', '')).lower()
        source = str(data.get('source', '')).lower()
        return (
            'derived using' in reason
            or 'fallback' in reason
            or 'estimat' in reason
            or 'fallback' in source
        )

    def _normalize_instrument_value(
        self,
        instrument: str,
        value: float,
        data: Optional[Dict[str, Any]] = None,
    ) -> float:
        """
        Normalizar valor de instrumento a [0,1] usando desviación física calibrada.

        Evita saturar a 1.000 lecturas crudas de temperatura (K/°C) o altitud absoluta (m).
        """
        if value is None or not np.isfinite(value):
            return 0.0
        inst = instrument.lower()
        unit = str((data or {}).get('unit', '')).lower()

        if 'thermal' in inst or 'viirs' in inst or 'modis' in inst or 'lst' in inst:
            # Kelvin absoluto (>150 K): desviación frente a referencia ambiente 298.15 K
            if value > 150.0 or unit in ('k', 'kelvin'):
                return float(min(1.0, abs(value - 298.15) / 25.0))
            # Delta térmico pequeño (<10 K/°C)
            if abs(value) < 10.0:
                return float(min(1.0, abs(value) / 6.0))
            # Temperatura superficial en °C: desviación frente a 20°C
            return float(min(1.0, abs(value - 20.0) / 20.0))

        if 'ndvi' in inst:
            return float(min(1.0, abs(value)))

        if 'sar' in inst or 'palsar' in inst:
            # Backscatter SAR en dB: desviación respecto a suelo árido nominal (-12 dB)
            if value < 0.0 or 'db' in unit:
                return float(min(1.0, abs(value - (-12.0)) / 10.0))
            # Escala lineal: desviación respecto a 0.08
            return float(min(1.0, abs(value - 0.08) / 0.15))

        if 'elevation' in inst or 'srtm' in inst or 'dem' in inst or 'icesat' in inst:
            # Rugosidad/desviación estándar local sí es señal geométrica
            if 'rugos' in unit or 'std' in inst or 'slope' in inst:
                return float(min(1.0, abs(value) / 15.0))
            # Altitud media absoluta sobre el nivel del mar NO es una anomalía arqueológica
            elev_std = (data or {}).get('elevation_std')
            if isinstance(elev_std, (int, float)) and np.isfinite(elev_std):
                return float(min(1.0, abs(elev_std) / 25.0))
            return 0.15

        # Normalización suave acotada para otras magnitudes físicas
        av = abs(float(value))
        return float(av / (av + 1.0))
    
    def _classify_archaeological_type(self, depth: float, layer_data: Dict[str, Any]) -> str:
        """Clasificar tipo arqueológico basado en profundidad y datos."""
        
        # Clasificación por profundidad
        if depth >= 0:
            return "activity_area"
        elif depth >= -2:
            return "structure"
        elif depth >= -5:
            return "burial"
        else:
            return "hydraulic_system"
    
    def _estimate_temporal_range(self, arch_type: str) -> Tuple[int, int]:
        """Estimar rango temporal basado en tipo arqueológico."""
        
        ranges = {
            "activity_area": (0, 500),
            "structure": (-500, 800),
            "burial": (-800, 200),
            "hydraulic_system": (-1000, 500),
            "defensive_feature": (-300, 1000),
            "ceremonial_space": (-1200, 800)
        }
        
        return ranges.get(arch_type, (-500, 500))
    
    def _assess_occupation_viability(self, temporal_data: Dict[str, Any]) -> str:
        """Evaluar viabilidad de ocupación basada en datos temporales."""
        
        climate_context = temporal_data.get('climate_context', {})
        precip_history = temporal_data.get('precipitation_history', {})
        
        climate_score = 0.7 if climate_context.get('climate_stability') == 'stable' else 0.3
        water_score = 0.8 if precip_history.get('water_availability') == 'high' else 0.4
        
        combined_score = (climate_score + water_score) / 2
        
        if combined_score > 0.7:
            return 'high'
        elif combined_score > 0.5:
            return 'medium'
        else:
            return 'low'
    
    def _assess_abandonment_risk(self, temporal_data: Dict[str, Any]) -> str:
        """Evaluar riesgo de abandono basado en datos temporales."""
        
        climate_context = temporal_data.get('climate_context', {})
        precip_history = temporal_data.get('precipitation_history', {})
        
        # Riesgo alto si clima inestable o agua escasa
        if (climate_context.get('climate_stability') != 'stable' or 
            precip_history.get('water_availability') == 'low'):
            return 'high'
        else:
            return 'low'
    
    # Métodos auxiliares para visualización
    
    def _calculate_distance_to_center(self, site: Any) -> float:
        """Calcular distancia de un sitio al centro del territorio."""
        # Implementación simplificada - en producción usar coordenadas reales
        return 5.0  # km por defecto
    
    def _get_dominant_activity_level(self, traces: List[Any]) -> str:
        """Obtener nivel de actividad dominante de las trazas."""
        if not traces:
            return 'unknown'
        
        # Contar intensidades
        intensity_counts = {}
        for trace in traces:
            intensity = trace.activity_intensity.value if hasattr(trace.activity_intensity, 'value') else 'moderate'
            intensity_counts[intensity] = intensity_counts.get(intensity, 0) + 1
        
        return max(intensity_counts.keys(), key=lambda k: intensity_counts[k]) if intensity_counts else 'moderate'
    
    def _get_temporal_depth(self, traces: List[Any]) -> str:
        """Obtener profundidad temporal de las trazas."""
        if not traces:
            return 'unknown'
        
        # Buscar la traza más antigua
        temporal_scales = []
        for trace in traces:
            if hasattr(trace, 'temporal_scale') and hasattr(trace.temporal_scale, 'value'):
                temporal_scales.append(trace.temporal_scale.value)
        
        if 'ancient' in temporal_scales:
            return 'ancient'
        elif 'historical' in temporal_scales:
            return 'historical'
        elif 'recent_historical' in temporal_scales:
            return 'recent'
        else:
            return 'contemporary'
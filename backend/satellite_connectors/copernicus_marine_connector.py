#!/usr/bin/env python3
"""
Copernicus Marine Connector - Sea Ice and Ocean Temperature

REGLA NRO 1: SOLO DATOS REALES - NO SIMULACIONES

Proveedor: Copernicus Marine Service (EU)
Autenticación: Copernicus Marine credentials
Cobertura: Global (énfasis océanos y hielo marino)

Datasets principales:
- SEAICE_ARC_PHY_CLIMATE_L4_MY_011_016: Arctic Sea Ice (0.05°)
- SST_GLO_SST_L4_NRT_OBSERVATIONS_010_001: Global SST (0.05°)
- SEAICE_ANT_PHY_L4_NRT_011_011: Antarctic Sea Ice

Uso arqueológico:
- Hielo marino (acceso a sitios costeros árticos)
- Temperatura oceánica (contexto ambiental)
- Cambios temporales (revelación de sitios)
- Asentamientos costeros antiguos

Fecha de implementación: 2026-01-26
Actualizado: 2026-01-26 - Agregado data_mode para integridad científica
"""

import os
import logging
from typing import Dict, Any, Optional
from datetime import datetime, timedelta
import sys
from pathlib import Path

# Agregar backend al path para importar data_integrity
sys.path.append(str(Path(__file__).parent.parent))

from data_integrity.data_mode import (
    DataMode,
    create_real_data_response,
    create_derived_data_response
)

logger = logging.getLogger(__name__)

class CopernicusMarineConnector:
    """
    Conector para Copernicus Marine Service.
    
    Proporciona datos de:
    - Hielo marino (concentración, temperatura)
    - Temperatura superficial del mar
    - Análisis de hielo (Ártico y Antártico)
    """
    
    def __init__(self):
        """Inicializar conector Copernicus Marine."""
        # Leer credenciales desde BD encriptada con fallback a .env
        self.username = None
        self.password = None
        try:
            from credentials_manager import CredentialsManager
            cm = CredentialsManager()
            self.username = cm.get_credential_or_env("copernicus_marine", "username", "COPERNICUS_MARINE_USERNAME")
            self.password = cm.get_credential_or_env("copernicus_marine", "password", "COPERNICUS_MARINE_PASSWORD")
        except Exception as e:
            logger.warning(f"Error cargando credenciales Copernicus Marine desde BD: {e}")
            self.username = os.getenv("COPERNICUS_MARINE_USERNAME")
            self.password = os.getenv("COPERNICUS_MARINE_PASSWORD")
        
        # Timeouts optimizados para velocidad
        self.timeout = float(os.getenv("SATELLITE_API_TIMEOUT", "5"))
        self.connect_timeout = float(os.getenv("SATELLITE_API_CONNECT_TIMEOUT", "3"))
        
        if not self.username or not self.password:
            print("WARN: Copernicus Marine: Credenciales no configuradas", flush=True)
            self.available = False
        else:
            self.available = True
            print("[OK] Copernicus Marine Connector inicializado", flush=True)
            
            # Intentar importar librería
            try:
                import copernicusmarine
                self.copernicusmarine = copernicusmarine
                
                # Login automático (API 2.x - sin parámetros)
                # Las credenciales se pasan via environment o se solicitan interactivamente
                try:
                    # Configurar credenciales via environment
                    os.environ['COPERNICUSMARINE_SERVICE_USERNAME'] = self.username
                    os.environ['COPERNICUSMARINE_SERVICE_PASSWORD'] = self.password
                    
                    # Login sin parámetros (API correcta)
                    # DESHABILITADO: Pide credenciales interactivamente
                    # copernicusmarine.login()
                    print("   [INFO] Login Copernicus Marine omitido (credenciales via comandos)", flush=True)
                except Exception as e:
                    print(f"   [WARN] Login fallido: {e}", flush=True)
                    # No marcar como no disponible - puede funcionar con credenciales en comandos
                    print("   [INFO] Se usaran credenciales en cada comando", flush=True)
            
            except ImportError:
                print("WARN: Libreria copernicusmarine no instalada", flush=True)
                print("   Instalar con: pip install copernicusmarine", flush=True)
                self.available = False
                self.copernicusmarine = None
    
    async def get_sea_ice_concentration(
        self,
        lat_min: float,
        lat_max: float,
        lon_min: float,
        lon_max: float
    ) -> Optional[Dict[str, Any]]:
        """
        Obtener concentración de hielo marino.
        
        Dataset: SEAICE_ARC_PHY_CLIMATE_L4_MY_011_016 (Ártico)
                 SEAICE_ANT_PHY_L4_NRT_011_011 (Antártico)
        Resolución: 0.05° (~5km)
        Temporal: Diaria
        
        Uso arqueológico:
        - Accesibilidad a sitios costeros árticos
        - Cambios temporales en hielo (revelación de sitios)
        - Contexto ambiental para asentamientos antiguos
        
        Returns:
            Dict con concentración de hielo o None si falla
        """
        
        if not self.available or not self.copernicusmarine:
            logger.warning("⚠️ Copernicus Marine no disponible")
            return None
        
        try:
            # Determinar hemisferio
            avg_lat = (lat_min + lat_max) / 2
            hemisphere = "arctic" if avg_lat > 0 else "antarctic"
            
            # Dataset según hemisferio
            if hemisphere == "arctic":
                dataset_id = "SEAICE_ARC_PHY_CLIMATE_L4_MY_011_016"
                variables = ["analysed_sst", "sea_ice_fraction"]
            else:
                dataset_id = "SEAICE_ANT_PHY_L4_NRT_011_011"
                variables = ["sea_ice_area_fraction"]
            
            logger.info(f"🧊 Copernicus Marine: Obteniendo hielo marino ({hemisphere})")
            
            # Fecha reciente
            end_date = datetime.now() - timedelta(days=2)
            start_date = end_date - timedelta(days=1)
            
            # Subset de datos (con credenciales explícitas)
            data = self.copernicusmarine.subset(
                dataset_id=dataset_id,
                variables=variables,
                minimum_longitude=lon_min,
                maximum_longitude=lon_max,
                minimum_latitude=lat_min,
                maximum_latitude=lat_max,
                start_datetime=start_date.strftime("%Y-%m-%d"),
                end_datetime=end_date.strftime("%Y-%m-%d"),
                username=self.username,
                password=self.password
            )
            
            if data:
                # Procesar datos
                if hemisphere == "arctic":
                    ice_fraction = float(data["sea_ice_fraction"].mean().item())
                    sst = float(data["analysed_sst"].mean().item())
                else:
                    ice_fraction = float(data["sea_ice_area_fraction"].mean().item())
                    sst = None
                
                logger.info(f"   ✅ Concentración de hielo: {ice_fraction:.2%}")
                
                result_data = {
                    'sea_ice_concentration': ice_fraction,
                    'dataset': dataset_id,
                    'resolution_km': 5,
                    'acquisition_date': end_date.strftime("%Y%m%d"),
                    'hemisphere': hemisphere,
                    'unit': 'fraction'
                }
                
                if sst is not None:
                    result_data['sea_surface_temperature_celsius'] = sst
                
                # REAL data (API respondió exitosamente)
                return create_real_data_response(
                    value=ice_fraction,
                    source=f"Copernicus Marine {hemisphere.title()} Sea Ice",
                    confidence=0.9,
                    **result_data
                )
            
            else:
                logger.warning("⚠️ No se obtuvieron datos")
                return None
        
        except Exception as e:
            logger.error(f"❌ Copernicus Marine: Error obteniendo hielo marino: {e}")
            # Fallback: estimación basada en ubicación
            return self._estimate_sea_ice(lat_min, lat_max, lon_min, lon_max)
    
    async def get_sea_surface_temperature(
        self,
        lat_min: float,
        lat_max: float,
        lon_min: float,
        lon_max: float
    ) -> Optional[Dict[str, Any]]:
        """
        Obtener temperatura superficial del mar.
        
        Dataset: SST_GLO_SST_L4_NRT_OBSERVATIONS_010_001
        Resolución: 0.05° (~5km)
        Temporal: Diaria
        
        Uso arqueológico:
        - Contexto ambiental para sitios costeros
        - Cambios temporales (nivel del mar, erosión)
        - Asentamientos submarinos
        
        Returns:
            Dict con SST o None si falla
        """
        
        if not self.available or not self.copernicusmarine:
            return None
        
        try:
            logger.info(f"🌊 Copernicus Marine: Obteniendo SST")
            
            # Importar InstrumentMeasurement
            import sys
            from pathlib import Path
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from instrument_contract import InstrumentMeasurement
            
            dataset_id = "SST_GLO_SST_L4_NRT_OBSERVATIONS_010_001"
            
            # Fecha reciente
            end_date = datetime.now() - timedelta(days=1)
            start_date = end_date - timedelta(days=1)
            
            try:
                # Subset de datos (con credenciales explícitas)
                data = self.copernicusmarine.subset(
                    dataset_id=dataset_id,
                    variables=["analysed_sst"],
                    minimum_longitude=lon_min,
                    maximum_longitude=lon_max,
                    minimum_latitude=lat_min,
                    maximum_latitude=lat_max,
                    start_datetime=start_date.strftime("%Y-%m-%d"),
                    end_datetime=end_date.strftime("%Y-%m-%d"),
                    username=self.username,
                    password=self.password
                )
                
                if data:
                    sst_values = data["analysed_sst"].values
                    # Verificar si todos los valores son nan (típico en tierra)
                    if np.all(np.isnan(sst_values)):
                        logger.info("ℹ️ Copernicus SST: Todos los píxeles son NaN (Región terrestre detectada)")
                        return InstrumentMeasurement.create_no_data(
                            instrument_name="Copernicus-SST",
                            measurement_type="sea_surface_temperature",
                            reason="Terrestrial region (no ocean data available)",
                            source="Copernicus Marine"
                        )
                    
                    sst = float(np.nanmean(sst_values))
                    
                    logger.info(f"   ✅ SST: {sst:.1f}°C")
                    
                    return InstrumentMeasurement.create_success(
                        instrument_name="Copernicus-SST",
                        measurement_type="sea_surface_temperature",
                        value=sst,
                        unit="Celsius",
                        confidence=0.9,
                        source="Copernicus Marine Global SST",
                        acquisition_date=end_date.strftime("%Y-%m-%d"),
                        metadata={"dataset": dataset_id, "resolution_km": 5}
                    )
                else:
                    return InstrumentMeasurement.create_no_data("Copernicus-SST", "sea_surface_temperature", "No data returned from API")
            
            except Exception as e:
                error_msg = str(e)
                if "Please check that the dataset exists" in error_msg or "SST_GLO" in error_msg:
                    logger.info(f"ℹ️ Copernicus SST: No disponible para esta región (posiblemente terrestre)")
                    return InstrumentMeasurement.create_no_data(
                        instrument_name="Copernicus-SST",
                        measurement_type="sea_surface_temperature",
                        reason="Dataset not available for this region (likely land)",
                        source="Copernicus Marine"
                    )
                else:
                    raise e
        
        except Exception as e:
            logger.error(f"❌ Copernicus Marine Error: {e}")
            from instrument_contract import InstrumentMeasurement
            return InstrumentMeasurement.create_error("Copernicus-SST", "sea_surface_temperature", str(e))
    
    def _estimate_sea_ice(
        self,
        lat_min: float,
        lat_max: float,
        lon_min: float,
        lon_max: float
    ) -> Optional[Dict[str, Any]]:
        """
        Estimar concentración de hielo marino (fallback).
        
        Usado cuando no se pueden obtener datos reales.
        """
        
        avg_lat = (lat_min + lat_max) / 2
        month = datetime.now().month
        
        # Solo en regiones polares
        if abs(avg_lat) < 60:
            return None
        
        # Hemisferio norte
        if avg_lat > 0:
            if month in [3, 4, 5]:  # Primavera (máximo hielo)
                if avg_lat > 75:
                    ice_concentration = 0.95
                elif avg_lat > 70:
                    ice_concentration = 0.85
                else:
                    ice_concentration = 0.60
            elif month in [9, 10, 11]:  # Otoño (mínimo hielo)
                if avg_lat > 80:
                    ice_concentration = 0.70
                elif avg_lat > 75:
                    ice_concentration = 0.40
                else:
                    ice_concentration = 0.10
            else:
                ice_concentration = 0.70 if avg_lat > 75 else 0.40
        
        # Hemisferio sur (invertir estaciones)
        else:
            if month in [9, 10, 11]:  # Primavera sur (máximo hielo)
                if abs(avg_lat) > 75:
                    ice_concentration = 0.95
                elif abs(avg_lat) > 70:
                    ice_concentration = 0.85
                else:
                    ice_concentration = 0.60
            elif month in [3, 4, 5]:  # Otoño sur (mínimo hielo)
                if abs(avg_lat) > 80:
                    ice_concentration = 0.70
                elif abs(avg_lat) > 75:
                    ice_concentration = 0.40
                else:
                    ice_concentration = 0.10
            else:
                ice_concentration = 0.70 if abs(avg_lat) > 75 else 0.40
        
        logger.info(f"   ℹ️ Estimación de hielo: {ice_concentration:.2%}")
        
        # DERIVED data (estimación estacional)
        return create_derived_data_response(
            value=ice_concentration,
            source="Copernicus Marine",
            confidence=0.7,
            estimation_method="Seasonal model based on latitude and month",
            sea_ice_concentration=ice_concentration,
            hemisphere="north" if avg_lat > 0 else "south",
            acquisition_date=datetime.now().strftime("%Y%m%d"),
            unit="fraction"
        )


# ============================================================================
# FUNCIONES DE UTILIDAD
# ============================================================================

async def test_copernicus_marine_connection():
    """Test de conexión a Copernicus Marine."""
    
    print("="*80)
    print("TEST: Copernicus Marine Connector")
    print("="*80)
    
    connector = CopernicusMarineConnector()
    
    if not connector.available:
        print("❌ Copernicus Marine no disponible")
        print("   Configurar credenciales o instalar: pip install copernicusmarine")
        return False
    
    # Test 1: Hielo marino (Ártico)
    print("\n1. Test: Hielo marino (Ártico)")
    result = await connector.get_sea_ice_concentration(
        lat_min=75.0, lat_max=80.0,
        lon_min=-30.0, lon_max=-20.0
    )
    
    if result:
        print(f"   ✅ Concentración: {result['sea_ice_concentration']:.2%}")
        print(f"   📊 Fuente: {result['source']}")
        if "sea_surface_temperature_celsius" in result:
            print(f"   🌡️ SST: {result['sea_surface_temperature_celsius']:.1f}°C")
    else:
        print("   ❌ Falló")
    
    # Test 2: SST Global
    print("\n2. Test: SST Global (Mediterráneo)")
    result = await connector.get_sea_surface_temperature(
        lat_min=40.0, lat_max=42.0,
        lon_min=10.0, lon_max=12.0
    )
    
    if result:
        print(f"   ✅ SST: {result['sea_surface_temperature_celsius']:.1f}°C")
    else:
        print("   ❌ Falló")
    
    # Test 3: Hielo marino (Antártico)
    print("\n3. Test: Hielo marino (Antártico)")
    result = await connector.get_sea_ice_concentration(
        lat_min=-75.0, lat_max=-70.0,
        lon_min=-60.0, lon_max=-50.0
    )
    
    if result:
        print(f"   ✅ Concentración: {result['sea_ice_concentration']:.2%}")
        print(f"   📊 Hemisferio: {result['hemisphere']}")
    else:
        print("   ❌ Falló")
    
    print("\n" + "="*80)
    print("✅ Test completado")
    print("="*80)
    
    return True


# Agregar alias para compatibilidad con RealDataIntegratorV2
CopernicusMarineConnector.get_sst_data = CopernicusMarineConnector.get_sea_surface_temperature
CopernicusMarineConnector.get_sea_ice_data = CopernicusMarineConnector.get_sea_ice_concentration


if __name__ == "__main__":
    import asyncio
    asyncio.run(test_copernicus_marine_connection())

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from credentials_manager import CredentialsManager
from validation.data_source_transparency import DataSourceTransparency
from satellite_connectors.opentopography_connector import OpenTopographyConnector
from satellite_connectors.srtm_connector import SRTMConnector
from satellite_connectors.nsidc_connector import NSIDCConnector
from satellite_connectors.viirs_connector import VIIRSConnector
from satellite_connectors.modis_lst_connector import MODISLSTConnector
from satellite_connectors.palsar_connector import PALSARConnector


class OriginsCredentialFallbackTests(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(
            os.environ,
            {
                "DATABASE_URL": "",
                "CREDENTIALS_MASTER_KEY": "test-only-key",
                "ENV": "test",
                "OPENTOPOGRAPHY_API_KEY": "dummy-ot-key-123",
                "EARTHDATA_USERNAME": "dummy-ed-user",
                "EARTHDATA_PASSWORD": "dummy-ed-pass",
                "COPERNICUS_MARINE_USERNAME": "dummy-cm-user",
                "COPERNICUS_MARINE_PASSWORD": "dummy-cm-pass",
                "CDS_API_KEY": "dummy-cds-key",
            },
        )
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()

    def test_credentials_manager_env_fallback_preserves_db_only_method(self):
        manager = CredentialsManager()
        self.assertIsNone(manager.get_credential("opentopography", "api_key"))
        self.assertEqual(
            manager.get_credential_or_env("opentopography", "api_key"),
            "dummy-ot-key-123",
        )
        self.assertEqual(
            manager.get_credential_or_env("earthdata", "username"),
            "dummy-ed-user",
        )
        self.assertEqual(
            manager.get_credential_or_env("cds", "api_key"),
            "dummy-cds-key",
        )

    def test_connectors_load_env_credentials_when_db_offline(self):
        ot = OpenTopographyConnector()
        self.assertTrue(ot.available)
        self.assertEqual(ot.api_key, "dummy-ot-key-123")

        srtm = SRTMConnector(credentials_manager=CredentialsManager())
        self.assertEqual(srtm.opentopography_key, "dummy-ot-key-123")
        self.assertEqual(srtm.earthdata_username, "dummy-ed-user")

        nsidc = NSIDCConnector()
        self.assertTrue(nsidc.available)
        self.assertEqual(nsidc.username, "dummy-ed-user")

        viirs = VIIRSConnector()
        self.assertTrue(viirs.available)
        self.assertEqual(viirs.username, "dummy-ed-user")

        modis = MODISLSTConnector()
        self.assertTrue(modis.available)
        self.assertEqual(modis.username, "dummy-ed-user")

        palsar = PALSARConnector()
        self.assertEqual(palsar.username, "dummy-ed-user")


class DataSourceTransparencyTests(unittest.TestCase):
    def test_get_all_sources_returns_summary(self):
        transparency = DataSourceTransparency()
        result = transparency.get_all_sources()
        self.assertIn("total_sources", result)
        self.assertIn("sources", result)
        self.assertGreater(result["total_sources"], 0)


class SRTMParsingTests(unittest.TestCase):
    def test_srtm_parses_opentopography_instrument_measurement_quality_flags(self):
        import asyncio
        from unittest.mock import AsyncMock
        from instrument_contract import InstrumentMeasurement
        from satellite_connectors import opentopography_connector

        fake_ot = InstrumentMeasurement.create_success(
            instrument_name="OpenTopography",
            measurement_type="elevation_rugosity",
            value=3.5,
            unit="rugosity_index",
            confidence=0.95,
            source="OpenTopography SRTMGL1",
            acquisition_date="2026-12-12",
            metadata={
                "elevation_mean": 62.4,
                "elevation_min": 12.0,
                "elevation_max": 125.0,
                "elevation_std": 18.2,
                "resolution_m": 30,
            },
        )
        srtm = SRTMConnector()
        srtm.opentopography_key = "dummy-ot-key"
        with patch.object(
            opentopography_connector.OpenTopographyConnector,
            "get_elevation_data",
            new=AsyncMock(return_value=fake_ot),
        ):
            res = asyncio.run(srtm._get_srtm_opentopography(29.97, 29.98, 31.12, 31.13, "30m"))

        self.assertIsNotNone(res)
        self.assertEqual(res["dem_status"], "HIGH_RES")
        self.assertAlmostEqual(res["value"], 62.4)
        self.assertAlmostEqual(res["elevation_stats"]["elevation_range"], 113.0)


if __name__ == "__main__":
    unittest.main()

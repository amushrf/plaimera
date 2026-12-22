"""Domain acronyms must contribute lexical evidence to both retrieval arms."""
import unittest
from plaimera.stages.retrieve.a03_retriever import Bm25, tokenize


class IdentifierTokensTest(unittest.TestCase):
    def test_acronyms_snake_case_and_camel_case_are_preserved(self):
        for text, expected in [('GATT IPCC BLE', ['gatt', 'ipcc', 'ble']),
                               ('aci_gatt_add_char', ['aci', 'gatt', 'add', 'char']),
                               ('HAL_SPI_Transmit', ['hal', 'spi', 'transmit']),
                               ('IPCCChannel BLEInit', ['ipcc', 'channel', 'ble', 'init'])]:
            with self.subTest(text=text):
                self.assertEqual(tokenize(text), expected)

    def test_bm25_finds_target_transport_and_gatt_evidence(self):
        search = Bm25({'transport': 'IPCC mailbox', 'attribute': 'GATT service', 'other': 'temperature sensor'})
        self.assertEqual(set(search.score(tokenize('IPCC'))), {'transport'})
        self.assertEqual(set(search.score(tokenize('GATT'))), {'attribute'})

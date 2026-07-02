from __future__ import annotations

import unittest

from src.media import hash_bytes


class MediaTest(unittest.TestCase):
    def test_hash_bytes_is_sha256_hex(self) -> None:
        self.assertEqual(
            hash_bytes(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import os
from pathlib import Path
import unittest


class PackageGateContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = Path(
            os.environ.get("CPK_PACKAGE_ROOT", Path(__file__).resolve().parents[2])
        )
        cls.gate = cls.root / "test.sh"
        cls.source = cls.gate.read_text(encoding="utf-8")

    def test_gate_is_executable_and_anchors_itself_to_repository_root(self) -> None:
        self.assertTrue(os.access(self.gate, os.X_OK))
        self.assertIn('ROOT="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"', self.source)
        self.assertIn('cd "$ROOT"', self.source)

    def test_generated_coordinates_are_checked_before_build(self) -> None:
        coordinate_check = self.source.index("scripts/apply_coordinates.py --check")
        image_build = self.source.index("docker build -f Dockerfile.test")
        self.assertLess(coordinate_check, image_build)

    def test_integrity_scan_covers_root_and_product_source_and_tests(self) -> None:
        for expected in (
            "--source-root src",
            "--source-root products",
            "--test-root tests",
            "--test-root products",
        ):
            self.assertIn(expected, self.source)

    def test_image_smoke_cannot_inherit_a_build_disabling_option(self) -> None:
        self.assertIn(
            "CPK_SERVER_BUILD_IMAGE=1 sh scripts/cpk_server_image_smoke.sh",
            self.source,
        )

    def test_whole_gate_and_nested_smokes_compare_the_initial_inventory(self) -> None:
        first_run = self.source.index("docker run --rm")
        for action in ("GATE_RESIDUE_BASELINE=$(mktemp)", "scripts/docker_residue_audit.sh --capture",
                       "trap finish_gate 0"):
            self.assertLess(self.source.index(action), first_run)
        self.assertIn('scripts/docker_residue_audit.sh --compare "$GATE_RESIDUE_BASELINE"', self.source)
        smoke_calls = [line for line in self.source.splitlines() if "sh scripts/cpk_server_" in line
                       and "image_smoke.sh" in line]
        self.assertTrue(smoke_calls)
        self.assertTrue(all('--residue-baseline "$GATE_RESIDUE_BASELINE"' in line for line in smoke_calls))
        published = (self.root / "scripts/cpk_server_published_image_smoke.sh").read_text()
        self.assertIn('sh scripts/cpk_server_image_smoke.sh "$@"', published)


if __name__ == "__main__":
    unittest.main()

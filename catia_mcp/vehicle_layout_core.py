"""Vehicle layout / AABB clearance core (stdlib only).

This is a geometry/packaging prototype, not a B-rep/CAE/regulation engine.
Coordinates/units are caller-defined; this module assumes mm and kg.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal


@dataclass(frozen=True)
class AABB:
    """Axis-aligned bounding box: (xmin, ymin, zmin, xmax, ymax, zmax)."""

    xmin: float
    ymin: float
    zmin: float
    xmax: float
    ymax: float
    zmax: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in self._values):
            raise ValueError("AABB coordinates must be finite")
        if not (self.xmin <= self.xmax and self.ymin <= self.ymax and self.zmin <= self.zmax):
            raise ValueError("AABB min must be <= max on every axis")

    @classmethod
    def from_min_max(cls, values: Iterable[float]) -> "AABB":
        vals = tuple(float(v) for v in values)
        if len(vals) != 6:
            raise ValueError("AABB needs 6 values: xmin,ymin,zmin,xmax,ymax,zmax")
        return cls(*vals)

    @classmethod
    def from_center_size(
        cls, center: Iterable[float], size: Iterable[float]
    ) -> "AABB":
        c = tuple(float(v) for v in center)
        s = tuple(float(v) for v in size)
        if len(c) != 3 or len(s) != 3:
            raise ValueError("center/size need 3 values each")
        if any(v < 0 for v in s):
            raise ValueError("AABB size must be non-negative")
        return cls(
            c[0] - s[0] / 2, c[1] - s[1] / 2, c[2] - s[2] / 2,
            c[0] + s[0] / 2, c[1] + s[1] / 2, c[2] + s[2] / 2,
        )

    @property
    def _values(self) -> tuple[float, float, float, float, float, float]:
        return (self.xmin, self.ymin, self.zmin, self.xmax, self.ymax, self.zmax)

    @property
    def center(self) -> tuple[float, float, float]:
        return (
            (self.xmin + self.xmax) / 2,
            (self.ymin + self.ymax) / 2,
            (self.zmin + self.zmax) / 2,
        )

    @property
    def size(self) -> tuple[float, float, float]:
        return (
            self.xmax - self.xmin,
            self.ymax - self.ymin,
            self.zmax - self.zmin,
        )

    def separation(self, other: "AABB") -> tuple[float, float, float]:
        """Positive separation along each axis; 0 where boxes touch/overlap."""
        dx = max(self.xmin - other.xmax, other.xmin - self.xmax, 0.0)
        dy = max(self.ymin - other.ymax, other.ymin - self.ymax, 0.0)
        dz = max(self.zmin - other.zmax, other.zmin - self.zmax, 0.0)
        return dx, dy, dz

    def distance(self, other: "AABB") -> float:
        """Euclidean distance between AABBs; 0 if touching or overlapping."""
        dx, dy, dz = self.separation(other)
        return math.sqrt(dx * dx + dy * dy + dz * dz)

    def overlaps(self, other: "AABB") -> bool:
        """True only when interiors overlap in all three axes (touching is not overlap)."""
        return (
            self.xmin < other.xmax
            and other.xmin < self.xmax
            and self.ymin < other.ymax
            and other.ymin < self.ymax
            and self.zmin < other.zmax
            and other.zmin < self.zmax
        )

    def intersection_volume(self, other: "AABB") -> float:
        if not self.overlaps(other):
            return 0.0
        dx = min(self.xmax, other.xmax) - max(self.xmin, other.xmin)
        dy = min(self.ymax, other.ymax) - max(self.ymin, other.ymin)
        dz = min(self.zmax, other.zmax) - max(self.zmin, other.zmin)
        return max(dx, 0.0) * max(dy, 0.0) * max(dz, 0.0)

    def to_dict(self) -> list[float]:
        return list(self._values)


@dataclass
class Component:
    id: str
    label: str
    aabb: AABB
    mass_kg: float = 0.0
    cog_mm: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("component id must not be empty")
        if self.mass_kg < 0:
            raise ValueError("mass_kg must be >= 0")
        if self.cog_mm is None:
            self.cog_mm = self.aabb.center
        else:
            if len(self.cog_mm) != 3:
                raise ValueError("cog_mm needs 3 values")
            if not all(math.isfinite(float(v)) for v in self.cog_mm):
                raise ValueError("cog_mm must be finite")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "aabb": self.aabb.to_dict(),
            "mass_kg": self.mass_kg,
            "cog_mm": list(self.cog_mm) if self.cog_mm else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Component":
        return cls(
            id=str(data["id"]),
            label=str(data.get("label", data["id"])),
            aabb=AABB.from_min_max(data["aabb"]),
            mass_kg=float(data.get("mass_kg", 0.0)),
            cog_mm=tuple(float(v) for v in data["cog_mm"]) if data.get("cog_mm") else None,
        )


@dataclass
class CheckResult:
    a: str
    b: str
    min_clearance: float
    distance: float
    overlap: bool
    status: Literal["pass", "fail"]
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "a": self.a,
            "b": self.b,
            "min_clearance": self.min_clearance,
            "distance": self.distance,
            "overlap": self.overlap,
            "status": self.status,
            "message": self.message,
        }


@dataclass
class VehicleLayout:
    vehicle_id: str = "concept"
    market: list[str] = field(default_factory=lambda: ["CN", "EU"])
    units: str = "mm,kg"
    parameters: dict[str, Any] = field(default_factory=dict)
    components: dict[str, Component] = field(default_factory=dict)

    def add(self, component: Component, overwrite: bool = False) -> None:
        if component.id in self.components and not overwrite:
            raise ValueError(f"component already exists: {component.id}")
        self.components[component.id] = component

    def get(self, component_id: str) -> Component:
        try:
            return self.components[component_id]
        except KeyError as exc:
            raise KeyError(f"unknown component: {component_id}") from exc

    def check_pair(
        self,
        a: str,
        b: str,
        min_clearance: float = 0.0,
        *,
        require_no_overlap: bool = True,
    ) -> CheckResult:
        if min_clearance < 0:
            raise ValueError("min_clearance must be >= 0")
        ca = self.get(a)
        cb = self.get(b)
        distance = ca.aabb.distance(cb.aabb)
        overlap = ca.aabb.overlaps(cb.aabb)
        ok = distance >= min_clearance
        if require_no_overlap and overlap:
            ok = False
        if ok:
            msg = f"OK: distance {distance:.3f} mm >= min {min_clearance:.3f} mm"
        elif overlap:
            msg = f"FAIL: overlap (intersection volume {ca.aabb.intersection_volume(cb.aabb):.3f} mm3)"
        else:
            msg = f"FAIL: distance {distance:.3f} mm < min {min_clearance:.3f} mm"
        return CheckResult(a, b, min_clearance, distance, overlap, "pass" if ok else "fail", msg)

    def check_all(
        self,
        min_clearance: float = 0.0,
        *,
        ignore: Iterable[tuple[str, str]] = (),
        require_no_overlap: bool = True,
    ) -> list[CheckResult]:
        ignored = {tuple(sorted(pair)) for pair in ignore}
        results: list[CheckResult] = []
        ids = list(self.components)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if tuple(sorted((a, b))) in ignored:
                    continue
                results.append(
                    self.check_pair(
                        a, b, min_clearance, require_no_overlap=require_no_overlap
                    )
                )
        return results

    def mass_properties(self) -> dict[str, Any]:
        total_mass = sum(c.mass_kg for c in self.components.values())
        if total_mass <= 0:
            return {"total_mass_kg": 0.0, "cog_mm": None}
        cx = sum(c.mass_kg * c.cog_mm[0] for c in self.components.values()) / total_mass
        cy = sum(c.mass_kg * c.cog_mm[1] for c in self.components.values()) / total_mass
        cz = sum(c.mass_kg * c.cog_mm[2] for c in self.components.values()) / total_mass
        return {"total_mass_kg": total_mass, "cog_mm": [cx, cy, cz]}

    def to_dict(self) -> dict[str, Any]:
        return {
            "vehicle_id": self.vehicle_id,
            "market": self.market,
            "units": self.units,
            "parameters": self.parameters,
            "components": [c.to_dict() for c in self.components.values()],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VehicleLayout":
        layout = cls(
            vehicle_id=str(data.get("vehicle_id", "concept")),
            market=list(data.get("market", ["CN", "EU"])),
            units=str(data.get("units", "mm,kg")),
            parameters=dict(data.get("parameters", {})),
        )
        for item in data.get("components", []):
            layout.add(Component.from_dict(item), overwrite=True)
        return layout

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, allow_nan=False)

    @classmethod
    def from_json(cls, text: str) -> "VehicleLayout":
        return cls.from_dict(json.loads(text))


def _scenario_valid() -> VehicleLayout:
    layout = VehicleLayout(
        vehicle_id="demo-valid",
        parameters={"wheelbase_mm": 2800, "track_front_mm": 1550, "mass_kg": 1800},
    )
    # x = longitudinal; y = lateral; z = vertical. mm.
    layout.add(Component(
        "front_bumper", "Front bumper",
        AABB.from_min_max([-900, -950, -50, -700, 950, 400]),
        mass_kg=25.0,
    ))
    layout.add(Component(
        "radiator", "Radiator",
        AABB.from_min_max([-650, -700, 250, -500, 700, 550]),
        mass_kg=12.0,
    ))
    return layout


def _scenario_collision() -> VehicleLayout:
    layout = VehicleLayout(
        vehicle_id="demo-collision",
        parameters={"wheelbase_mm": 2800, "track_front_mm": 1550, "mass_kg": 1800},
    )
    layout.add(Component(
        "front_bumper", "Front bumper",
        AABB.from_min_max([-900, -950, -50, -700, 950, 400]),
        mass_kg=25.0,
    ))
    layout.add(Component(
        "radiator", "Radiator",
        AABB.from_min_max([-760, -700, 250, -500, 700, 550]),  # overlaps bumper
        mass_kg=12.0,
    ))
    return layout


def _print_result(result: CheckResult) -> None:
    print(f"[{result.status.upper()}] {result.a} <-> {result.b}: {result.message}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vehicle layout / AABB clearance prototype")
    parser.add_argument("--demo", action="store_true", help="run valid and collision demos")
    parser.add_argument("--layout", type=Path, help="JSON layout file")
    parser.add_argument("--check", choices=["all", "pair"], default="all")
    parser.add_argument("--a", help="first component id for --check pair")
    parser.add_argument("--b", help="second component id for --check pair")
    parser.add_argument("--min-clearance", type=float, default=0.0)
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args(argv)

    if args.demo:
        valid = _scenario_valid()
        collision = _scenario_collision()
        payload = {
            "valid": {
                "results": [r.to_dict() for r in valid.check_all(min_clearance=20.0)],
                "mass": valid.mass_properties(),
            },
            "collision": {
                "results": [r.to_dict() for r in collision.check_all(min_clearance=20.0)],
                "mass": collision.mass_properties(),
            },
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("VALID DEMO")
            for r in valid.check_all(min_clearance=20.0):
                _print_result(r)
            print("COLLISION DEMO")
            for r in collision.check_all(min_clearance=20.0):
                _print_result(r)
            print("MASS:", valid.mass_properties())
        return 0

    if not args.layout:
        parser.error("--demo or --layout is required")

    layout = VehicleLayout.from_json(args.layout.read_text(encoding="utf-8"))
    if args.check == "pair":
        if not args.a or not args.b:
            parser.error("--check pair needs --a and --b")
        results = [layout.check_pair(args.a, args.b, args.min_clearance)]
    else:
        results = layout.check_all(args.min_clearance)

    if args.json:
        print(json.dumps({
            "vehicle_id": layout.vehicle_id,
            "results": [r.to_dict() for r in results],
            "mass": layout.mass_properties(),
        }, ensure_ascii=False, indent=2))
    else:
        for r in results:
            _print_result(r)
        print("MASS:", layout.mass_properties())
    return 0 if all(r.status == "pass" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

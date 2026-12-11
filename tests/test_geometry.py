from unittest import TestCase

from wandermark.geometry import MAX_LATITUDE, point, route_points


class GeometryTests(TestCase):
    def test_finite_numeric_points_in_the_map_bounds(self):
        self.assertEqual(point({"lat": MAX_LATITUDE, "lng": 180}), {"lat": MAX_LATITUDE, "lng": 180})
        for value in ("1", True, -86, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                point({"lat": value, "lng": 120})
        for value in (-181, 181):
            with self.subTest(value=value), self.assertRaises(ValueError):
                point({"lat": 30, "lng": value})

    def test_route_preserves_order_and_can_return_to_start(self):
        start, stop = {"lat": 30, "lng": 120}, {"lat": 31, "lng": 121}
        self.assertEqual(route_points([start, stop, start]), [start, stop, start])
        for points in ([], [start], [start, start], [{"lat": 30, "lng": -180}, {"lat": 30, "lng": 180}]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                route_points(points)

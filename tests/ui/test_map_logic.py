import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from xerm_ui import map_logic as ml

NODES = [{"id": "/p/a.py", "label": "app/a.py", "project": "p", "x": 0.2, "y": 0.2, "degree": 4},
         {"id": "/p/b.py", "label": "app/b.py", "project": "p", "x": 0.8, "y": 0.8, "degree": 0},
         {"id": "/q/c.md", "label": "docs/c.md", "project": "q", "x": 0.5, "y": 0.5, "degree": 1}]


class M(unittest.TestCase):
    def test_transform_round_trip_and_centre(self):
        t = ml.Transform(800, 600)
        self.assertEqual(t.to_screen(0.5, 0.5), (400.0, 300.0))
        x, y = t.to_screen(0.2, 0.7)
        wx, wy = t.to_world(x, y)
        self.assertAlmostEqual(wx, 0.2)
        self.assertAlmostEqual(wy, 0.7)

    def test_zoom_keeps_the_point_under_the_pointer_fixed(self):
        t = ml.Transform(800, 600)
        wx, wy = t.to_world(250, 180)
        z = t.zoom_at(250, 180, 2.0)
        sx, sy = z.to_screen(wx, wy)
        self.assertAlmostEqual(sx, 250, places=6)
        self.assertAlmostEqual(sy, 180, places=6)
        self.assertEqual(z.zoom, 2.0)
        self.assertEqual(ml.Transform(800, 600).zoom_at(0, 0, 1000).zoom, 12.0)   # clamped
        self.assertEqual(ml.Transform(800, 600).zoom_at(0, 0, 0.0001).zoom, 0.3)

    def test_hit_node_picks_the_closest_within_its_radius(self):
        t = ml.Transform(800, 600)
        sx, sy = t.to_screen(0.2, 0.2)
        self.assertEqual(ml.hit_node(NODES, t, sx + 2, sy + 1), "/p/a.py")
        self.assertIsNone(ml.hit_node(NODES, t, sx + 80, sy))
        cx, cy = t.to_screen(0.5, 0.5)
        self.assertEqual(ml.hit_node(NODES, t, cx, cy), "/q/c.md")

    def test_radius_grows_with_degree_but_is_capped(self):
        self.assertLess(ml.radius(0), ml.radius(9))
        self.assertEqual(ml.radius(10000), ml.radius(100000))

    def test_filter_by_text_and_project(self):
        ids, active = ml.visible_nodes(NODES, "docs")
        self.assertEqual((ids, active), ({"/q/c.md"}, True))
        ids, active = ml.visible_nodes(NODES, "", {"p"})
        self.assertEqual(ids, {"/p/a.py", "/p/b.py"})
        ids, active = ml.visible_nodes(NODES)
        self.assertEqual((len(ids), active), (3, False))

    def test_edge_kinds_and_neighbours(self):
        edges = [{"from": "a", "to": "b", "kind": "import"}, {"from": "c", "to": "a", "kind": "uses"}, {"from": "a", "to": "d", "kind": "edited"}]
        self.assertTrue(ml.edge_visible(edges[0], {"import"}))
        self.assertFalse(ml.edge_visible(edges[2], {"import", "uses"}))
        self.assertEqual(ml.neighbors_of(edges, "a"), ({"b", "d"}, {"c"}))

    def test_colors_cycle_and_subl_arg(self):
        self.assertEqual(ml.color_for(0), ml.color_for(len(ml.PALETTE)))
        self.assertEqual(ml.subl_arg("/p/a.py", 12), "/p/a.py:12")
        self.assertEqual(ml.subl_arg("/p/a.py"), "/p/a.py")


if __name__ == "__main__":
    unittest.main()

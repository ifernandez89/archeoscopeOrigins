import unittest
from tf_002_strict import classify


class StrictTests(unittest.TestCase):
    def setUp(self):
        self.seasons = dict(enumerate(["summer"]*2+["winter"]*3))
        self.night = {k:[2,2,.4,20] for k in self.seasons}
        self.day = [[3,3,.5,20]]*3
        self.vv = [[-4,-4,.5,20]]*4

    def reasons(self):
        return classify(self.night,self.seasons,self.day,self.vv)

    def test_strong(self):
        self.assertEqual(self.reasons(), [])

    def test_cold(self):
        self.night = dict.fromkeys(self.seasons,[-1,-2,.4,20])
        self.assertEqual(self.reasons(), ["night_not_exceptional"])

    def test_missing(self):
        self.night[0] = self.night[1] = None
        self.assertEqual(self.reasons(), ["night_insufficient"])

    def test_opposite_orbit(self):
        self.vv[-1] = [4,4,.5,20]
        self.assertEqual(self.reasons(), ["radar_not_exceptional"])


if __name__ == "__main__":
    unittest.main()

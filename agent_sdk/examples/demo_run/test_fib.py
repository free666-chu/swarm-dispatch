import unittest

from fib import fib, is_even


class TestFib(unittest.TestCase):
    def test_base_cases(self):
        self.assertEqual(fib(0), 0)
        self.assertEqual(fib(1), 1)

    def test_sequence(self):
        expected = [0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55]
        self.assertEqual([fib(i) for i in range(len(expected))], expected)

    def test_large(self):
        self.assertEqual(fib(50), 12586269025)

    def test_negative_raises(self):
        with self.assertRaises(ValueError):
            fib(-1)

    def test_non_int_raises(self):
        with self.assertRaises(TypeError):
            fib(3.5)


class TestIsEven(unittest.TestCase):
    def test_even_and_odd(self):
        self.assertTrue(is_even(0))
        self.assertTrue(is_even(2))
        self.assertTrue(is_even(-4))
        self.assertFalse(is_even(3))
        self.assertFalse(is_even(-5))

    def test_bool_is_int(self):
        self.assertTrue(is_even(True) is False)

    def test_non_int_raises(self):
        with self.assertRaises(TypeError):
            is_even("2")


if __name__ == "__main__":
    unittest.main()

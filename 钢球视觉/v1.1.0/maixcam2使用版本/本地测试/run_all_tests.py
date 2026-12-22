"""Load all local unittest modules."""

import importlib.util
import pathlib
import sys
import unittest


def build_suite():
    test_directory = pathlib.Path(__file__).resolve().parent
    suite = unittest.TestSuite()
    pattern = "test_*.py"
    for index, path in enumerate(sorted(test_directory.glob(pattern))):
        module_name = "local_test_{}".format(index)
        spec = importlib.util.spec_from_file_location(module_name, str(path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
    return suite


def main():
    result = unittest.TextTestRunner(verbosity=2).run(build_suite())
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()

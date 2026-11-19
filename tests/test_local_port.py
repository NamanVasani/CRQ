from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock, patch


class LocalPortTest(unittest.TestCase):
    def test_environment_cannot_change_local_port(self):
        uvicorn = Mock()
        with patch.dict("sys.modules", uvicorn=uvicorn), patch.dict(
            "os.environ", PORT="9999", UVICORN_PORT="9999"
        ):
            runpy.run_path(str(Path(__file__).resolve().parent.parent / "run.py"), run_name="__main__")
        uvicorn.run.assert_called_once_with(
            "main:app", host="127.0.0.1", port=8002, reload=True
        )


if __name__ == "__main__":
    unittest.main()

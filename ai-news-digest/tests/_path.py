"""테스트가 플러그인의 lib/ 폴더를 import할 수 있게 경로를 넣는다."""
import os
import sys

PLUGIN_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LIB = os.path.join(PLUGIN_ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

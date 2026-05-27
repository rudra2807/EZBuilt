import sys
import os

# Allow tests in this directory to import from the backend root (src.*)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

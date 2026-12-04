"""pipe_compare - compare as-built pipes (EdgeWise point-cloud exports) against a design model.

The package is written for IronPython 2.7 (pyRevit / Dynamo "Python Script") and
CPython 3 (pyRevit CPython engine / Dynamo "Python 3 Script") at the same time:
no f-strings, no type hints, no Python-3-only syntax.

Module layout
-------------
config    : all tolerances and group settings (edit this file to tune)
vectors   : tiny pure-python 3D vector maths (no Revit imports)
model      : plain data objects (no Revit imports)
matching  : the geometric matching engine (no Revit imports)
units     : Revit internal-unit conversion, version safe
collect   : reads pipes out of a Revit document (needs Revit)
report    : builds rows / summary / CSV files (no Revit imports)
"""

__version__ = "1.0.0"

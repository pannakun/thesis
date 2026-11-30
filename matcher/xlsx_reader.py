"""Minimal stdlib-only .xlsx reader (no openpyxl needed).

Reads a worksheet into a list of dict rows keyed by the header row.
Only depends on the Python standard library.
"""
import zipfile
import re
import xml.etree.ElementTree as ET

_NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}


def _col_to_idx(ref):
    letters = re.match(r"([A-Z]+)", ref).group(1)
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


class Workbook:
    def __init__(self, path):
        self._z = zipfile.ZipFile(path)
        self._shared = self._read_shared_strings()
        self._sheet_targets = self._read_sheet_index()

    def _read_shared_strings(self):
        shared = []
        if "xl/sharedStrings.xml" in self._z.namelist():
            root = ET.fromstring(self._z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % _NS["m"])))
        return shared

    def _read_sheet_index(self):
        wb = ET.fromstring(self._z.read("xl/workbook.xml"))
        order = []
        for s in wb.find("m:sheets", _NS).findall("m:sheet", _NS):
            order.append((s.get("name"), s.get("{%s}id" % _NS["r"])))
        rels = ET.fromstring(self._z.read("xl/_rels/workbook.xml.rels"))
        relmap = {rel.get("Id"): rel.get("Target") for rel in rels}
        targets = {}
        for name, rid in order:
            target = relmap[rid]
            if not target.startswith("xl/"):
                target = "xl/" + target
            targets[name] = target
        return targets

    def sheet_names(self):
        return list(self._sheet_targets.keys())

    def _raw_rows(self, name):
        root = ET.fromstring(self._z.read(self._sheet_targets[name]))
        data = root.find("m:sheetData", _NS)
        for row in data.findall("m:row", _NS):
            cells = {}
            maxc = -1
            for c in row.findall("m:c", _NS):
                cidx = _col_to_idx(c.get("r"))
                maxc = max(maxc, cidx)
                t = c.get("t")
                v = c.find("m:v", _NS)
                val = ""
                if t == "s" and v is not None:
                    val = self._shared[int(v.text)]
                elif t == "inlineStr":
                    isn = c.find("m:is", _NS)
                    if isn is not None:
                        val = "".join(x.text or "" for x in isn.iter("{%s}t" % _NS["m"]))
                elif v is not None:
                    val = v.text or ""
                cells[cidx] = val
            yield [cells.get(i, "") for i in range(maxc + 1)]

    def rows_as_dicts(self, name):
        """Yield each data row as an OrderedDict keyed by the first non-empty header row."""
        header = None
        for vals in self._raw_rows(name):
            if header is None:
                if any(str(x).strip() for x in vals):
                    header = [str(x).strip() for x in vals]
                continue
            if not any(str(x).strip() for x in vals):
                continue
            row = {}
            for i, key in enumerate(header):
                row[key] = vals[i].strip() if i < len(vals) and isinstance(vals[i], str) else (vals[i] if i < len(vals) else "")
            yield row

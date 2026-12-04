# -*- coding: utf-8 -*-
"""Read pipes out of a Revit document (host model and, optionally, links).

This is the only module that talks to the Revit API. Everything it produces is
a plain PipeRecord in internal units (feet), already transformed into host
coordinates, so the rest of the package stays Revit-free.
"""

import clr  # noqa: F401  (needed by IronPython to see the .NET namespaces)

from Autodesk.Revit.DB import (
    FilteredElementCollector,
    BuiltInCategory,
    BuiltInParameter,
    RevitLinkInstance,
    Transform,
)

from .model import PipeRecord
from . import vectors as v


# ---------------------------------------------------------------------------
# Small API helpers that paper over Revit version differences
# ---------------------------------------------------------------------------
def element_id_int(element_id):
    """ElementId -> int. `Value` is 2024+, `IntegerValue` is the older name."""
    try:
        return int(element_id.Value)
    except Exception:
        try:
            return int(element_id.IntegerValue)
        except Exception:
            return -1


def _param_string(element, built_in):
    """AsString, falling back to AsValueString; "" when absent."""
    try:
        p = element.get_Parameter(built_in)
    except Exception:
        p = None
    if p is None:
        return ""
    try:
        value = p.AsString()
        if value:
            return value
    except Exception:
        pass
    try:
        value = p.AsValueString()
        if value:
            return value
    except Exception:
        pass
    return ""


def _param_double(element, built_in, default=0.0):
    try:
        p = element.get_Parameter(built_in)
        if p is not None:
            return p.AsDouble()
    except Exception:
        pass
    return default


def _lookup_string(element, name):
    """Instance parameter by name, then the type parameter of the same name."""
    try:
        p = element.LookupParameter(name)
        if p is not None:
            value = p.AsString() or p.AsValueString()
            if value:
                return value
    except Exception:
        pass
    return ""


def _xyz_to_tuple(xyz):
    return (xyz.X, xyz.Y, xyz.Z)


def _workset_name(doc, element):
    try:
        if not doc.IsWorkshared:
            return ""
        table = doc.GetWorksetTable()
        return table.GetWorkset(element.WorksetId).Name
    except Exception:
        return ""


def _type_names(doc, element):
    """(type name, family name) of the element's symbol."""
    try:
        type_element = doc.GetElement(element.GetTypeId())
        if type_element is None:
            return ("", "")
        type_name = ""
        family_name = ""
        try:
            type_name = type_element.Name
        except Exception:
            pass
        try:
            family_name = type_element.FamilyName
        except Exception:
            pass
        return (type_name or "", family_name or "")
    except Exception:
        return ("", "")


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------
def _pipe_collector(doc, include_flex):
    categories = [BuiltInCategory.OST_PipeCurves]
    if include_flex:
        categories.append(BuiltInCategory.OST_FlexPipeCurves)
    elements = []
    for category in categories:
        collector = FilteredElementCollector(doc) \
            .OfCategory(category) \
            .WhereElementIsNotElementType()
        for element in collector:
            elements.append(element)
    return elements


def _build_record(doc, element, cfg, transform, doc_key, doc_title,
                  is_link, link_name, extra_sources):
    """PipeRecord for one pipe element, or None if it has no usable geometry."""
    try:
        location = element.Location
        curve = location.Curve if location is not None else None
    except Exception:
        curve = None
    if curve is None:
        return None

    try:
        start = curve.GetEndPoint(0)
        end = curve.GetEndPoint(1)
    except Exception:
        return None

    if transform is not None:
        start = transform.OfPoint(start)
        end = transform.OfPoint(end)

    p0 = _xyz_to_tuple(start)
    p1 = _xyz_to_tuple(end)

    try:
        true_length = curve.Length
    except Exception:
        true_length = v.distance(p0, p1)
    chord = v.distance(p0, p1)
    if chord <= 0.0:
        return None
    if true_length < cfg["min_pipe_length_ft"]:
        return None

    eid = element_id_int(element.Id)
    record = PipeRecord(
        uid="{0}:{1}".format(doc_key, eid),
        element_id=eid,
        p0=p0, p1=p1,
        length=true_length,
        diameter=_param_double(element, BuiltInParameter.RBS_PIPE_DIAMETER_PARAM),
    )
    record.native_id = element.Id
    record.doc_title = doc_title
    record.is_link = is_link
    record.link_name = link_name
    # A curved (flex) pipe is reduced to its chord for matching, so flag it:
    # its reported length is the true curve length, which is legitimately
    # longer than the straight line used for the geometry test.
    record.is_approx = (true_length - chord) > 1.0e-6

    record.system_type = _param_string(
        element, BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM)
    record.system_name = _param_string(
        element, BuiltInParameter.RBS_SYSTEM_NAME_PARAM)
    record.level = _param_string(element, BuiltInParameter.RBS_START_LEVEL_PARAM)
    record.comments = _param_string(
        element, BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    record.mark = _param_string(element, BuiltInParameter.ALL_MODEL_MARK)
    record.workset = _workset_name(doc, element)
    type_name, family_name = _type_names(doc, element)
    record.type_name = type_name
    record.family_name = family_name

    classification = _param_string(
        element, BuiltInParameter.RBS_SYSTEM_CLASSIFICATION_PARAM)
    phase = _param_string(element, BuiltInParameter.PHASE_CREATED)
    design_option = ""
    try:
        option = element.DesignOption
        if option is not None:
            design_option = option.Name
    except Exception:
        pass

    record.source_values = {
        "workset": record.workset,
        "system_type": record.system_type,
        "system_name": record.system_name,
        "system_classification": classification,
        "design_option": design_option,
        "link_name": link_name,
        "phase_created": phase,
        "comments": record.comments,
        "mark": record.mark,
        "type_name": type_name,
        "family_name": family_name,
        "level": record.level,
        "doc_title": doc_title,
    }
    # Any "param:Some Parameter" entries from the config.
    for source in extra_sources:
        record.source_values[source] = _lookup_string(element, source[6:])

    return record


def collect_pipes(doc, cfg):
    """All pipes of the host document plus, if enabled, of every loaded link.

    Returns (records, log_lines).
    """
    log = []
    extra_sources = [s for s in cfg["group_source_candidates"]
                     if s.startswith("param:")]
    if cfg.get("group_source", "auto").startswith("param:"):
        if cfg["group_source"] not in extra_sources:
            extra_sources.append(cfg["group_source"])

    records = []
    host_elements = _pipe_collector(doc, cfg["include_flex_pipes"])
    host_title = doc.Title
    for element in host_elements:
        record = _build_record(doc, element, cfg, None, "host", host_title,
                               False, "", extra_sources)
        if record is not None:
            records.append(record)
    log.append("Host model '{0}': {1} pipes".format(host_title, len(records)))

    if cfg["include_links"]:
        link_instances = FilteredElementCollector(doc) \
            .OfClass(RevitLinkInstance) \
            .WhereElementIsNotElementType() \
            .ToElements()
        for link in link_instances:
            link_doc = None
            try:
                link_doc = link.GetLinkDocument()
            except Exception:
                link_doc = None
            if link_doc is None:
                log.append("Link skipped (not loaded): {0}".format(
                    _safe_name(link)))
                continue

            try:
                transform = link.GetTotalTransform()
            except Exception:
                transform = Transform.Identity

            link_name = _safe_name(link)
            link_title = link_doc.Title
            link_key = "link{0}".format(element_id_int(link.Id))
            before = len(records)
            for element in _pipe_collector(link_doc, cfg["include_flex_pipes"]):
                record = _build_record(link_doc, element, cfg, transform,
                                       link_key, link_title, True,
                                       link_name or link_title, extra_sources)
                if record is not None:
                    records.append(record)
            log.append("Link '{0}' ({1}): {2} pipes".format(
                link_name, link_title, len(records) - before))

    log.append("Total pipes collected: {0}".format(len(records)))
    return records, log


def _safe_name(element):
    try:
        name = element.Name
        if name:
            return name
    except Exception:
        pass
    try:
        link_type = element.Document.GetElement(element.GetTypeId())
        if link_type is not None:
            return link_type.Name
    except Exception:
        pass
    return ""

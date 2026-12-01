"""Boundary command shim for Rhino sessions that registered a pre-live-update RHP."""
import Rhino
from System import AppDomain

pick = AppDomain.CurrentDomain.GetData("OutpatientRhino.Live.Pick")
if pick is not None:
    pick.Invoke(Rhino.RhinoDoc.ActiveDoc)

# -*- coding: utf-8 -*-
"""Read panel state across the field-based host and the DesignSession host."""
from System.Reflection import BindingFlags

_flags = BindingFlags.Instance | BindingFlags.NonPublic

def field_info(owner, name):
    member = owner.GetType().GetField(name, _flags)
    if member is not None:
        return owner, member
    session = owner.GetType().GetField("session", _flags).GetValue(owner)
    return session, session.GetType().GetField(name[0].upper() + name[1:], _flags)

def read_field(owner, name):
    instance, member = field_info(owner, name)
    return member.GetValue(instance)

def write_field(owner, name, value):
    instance, member = field_info(owner, name)
    member.SetValue(instance, value)


def generate_example(panel):
    from System import Array, Object
    panel.GetType().GetMethod("LoadExample", _flags).Invoke(panel, Array[Object]([True]))
    return panel.GetType().GetMethod("GeneratePlansAsync", _flags).Invoke(panel, Array[Object]([False, True, False]))

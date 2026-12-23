"""Shared classification for fictional profiles; retain original records."""
KNOWN_PROJECTS=frozenset({'feverse','owis','refund-sisters'})

def is_virtual(group,person=None):
    return (person or {}).get('isVirtual') is True or group.get('isVirtual') is True or group.get('id') in KNOWN_PROJECTS

def fictional_profile(record):
    return {k:record[k] for k in ('birthDate','birthDatePrecision','legalNames','legalName','birthName') if k in record}

"""Shared candidate name normalization and public legal name extraction."""
import re
import unicodedata
LEGAL = ('legalName','legalNames','birthName','legalNameHistory','formerLegalNames')
def norm(s):
    if not isinstance(s,str): return ''
    s=unicodedata.normalize('NFKC',s).casefold()
    # Katakana to Hiragana; keep CJK rather than stripping it.
    s=''.join(chr(ord(c)-96) if '\u30a1'<=c<='\u30f6' else c for c in s)
    return ''.join(c for c in s if c.isalnum())

def latin_key(s):
    if not isinstance(s,str): return ''
    s=''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c))
    return ''.join(c for c in s if c.isalnum()) if s and all(ord(c)<128 for c in s) else ''

def variants(s):
    out={norm(s)}
    if latin_key(s): out.add(latin_key(s))
    if isinstance(s,str) and latin_key(s):
        tokens=re.findall('[a-z]+', ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)))
        if len(tokens)>1: out.add('latin-order:'+''.join(sorted(tokens)))
    return out-{''}

def legal_strings(m):
    if m.get('legalNameStatus') in ('private','not_applicable'): return []
    out=[]
    for field in LEGAL:
        raw=m.get(field,[])
        if isinstance(raw,dict): raw=list(raw.values())
        if isinstance(raw,str): raw=[raw]
        for x in raw or []:
            if isinstance(x,dict): x=x.get('value') or x.get('text') or x.get('name')
            if isinstance(x,str) and x.strip() and x not in ('불명','미상','비공개','unknown','-'): out.append(x)
    return sorted(set(out))


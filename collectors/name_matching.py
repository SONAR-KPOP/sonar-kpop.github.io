"""Shared name boundaries; offsets always refer to the unchanged source title."""
import re
from functools import lru_cache

NAME_CONTINUATIONS = {
 '먼데이': r'[\s·_-]*키즈',
 'monday': r'[\s·_-]*(?:kiz|kids)',
}

PARTICLES=('에게','에서','이랑','까지','의','은','는','이','가','을','를','와','과','도','님','랑','만')
@lru_cache(maxsize=8192)
def alias_pattern(alias):
 continuation=NAME_CONTINUATIONS.get(alias.casefold())
 boundary=r'(?!'+continuation+r')' if continuation else ''
 if alias.isascii():return re.compile(r'(?<![^\Wㅣ])'+re.escape(alias)+boundary+r'(?![^\Wㅣ])',re.I)
 suffix=r'(?:'+ '|'.join(PARTICLES)+')'
 return re.compile(r'(?<![^\W_ㅣ])'+re.escape(alias)+boundary+r'(?:'+suffix+r'(?![^\W_ㅣ])|(?![^\W_ㅣ]))',re.I)
def mentions(text,alias):return bool(alias_pattern(alias).search(text))
def mention_spans(text,alias):
 return [{'start':m.start(),'end':m.start()+len(alias),'text':text[m.start():m.start()+len(alias)],'source':'title'} for m in alias_pattern(alias).finditer(text)]

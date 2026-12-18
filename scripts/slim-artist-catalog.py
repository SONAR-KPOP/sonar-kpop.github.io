#!/usr/bin/env python3
import json, sys
from pathlib import Path

source=Path(sys.argv[1]); target=Path(sys.argv[2])
data=json.loads(source.read_text(encoding='utf-8'))
group_fields=('id','name','aliases','nameKo','nameEn','debutDate','debutYear','groupStatus','memberRoster','artistType','relatedMemberIds','relatedGroupIds','previousGroupIds')
member_fields=('id','groupId','name','aliases','membershipHistory','birthDate','birthDatePrecision','nationalities')
def pick(row,fields): return {key:row[key] for key in fields if key in row and row[key] is not None}
result={'schemaVersion':1,'updatedAt':data.get('updatedAt'),'groups':[pick(row,group_fields) for row in data.get('groups',[])],'members':[pick(row,member_fields) for row in data.get('members',[])]}
if len(result['groups'])<600 or len(result['members'])<1500: raise SystemExit('catalog count guard failed')
target.parent.mkdir(parents=True,exist_ok=True)
target.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
print(json.dumps({'groups':len(result['groups']),'members':len(result['members']),'bytes':target.stat().st_size}))

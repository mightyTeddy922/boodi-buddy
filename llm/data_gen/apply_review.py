import csv, json, argparse
p=argparse.ArgumentParser(); p.add_argument("source");p.add_argument("csv");p.add_argument("out");a=p.parse_args()
r=[json.loads(l) for l in open(a.source,encoding="utf-8") if l.strip()]
rows=list(csv.DictReader(open(a.csv,encoding="utf-8-sig"))); m={x["id"]:x for x in rows}
assert len(r)==len(rows)==len(m) and {x["id"] for x in r}==set(m)
for x in r:
 y=m[x["id"]]; q=json.loads(x["messages"][1]["content"]); pet=q["pet"]; env=q["env"]; v=q["vision"]; w=q.get("walk"); tc=x["messages"][2].get("tool_calls") or []; fn=tc[0]["function"] if tc else None
 expected={"규칙":x["rule"],"카테고리":x["category"],"캐릭터":pet["name"],"자는 중":"예" if pet["sleeping"] else "","포만":str(pet["satiety"]),"행복":str(pet["happiness"]),"체력":str(pet["energy"]),"온도":str(env["temp"]),"습도":str(env["humidity"]),"이벤트":q["event"],"사용자 말":q["user"] or "","인식(음식/신뢰도)":f"{v['food']}/{v['conf']}" if q["event"]=="food_seen" else "","산책(분/지점/회복)":f"{w['campus_minutes']}분/{','.join(w['places'])}/+{w['hp_gain']}" if w else "","정답 함수":fn["name"] if fn else "(호출 없음)"}
 assert all(y[k]==val for k,val in expected.items()), x["id"]
 assert (json.loads(y["인자"]) if y["인자"] else {}) == (fn["arguments"] if fn else {})
 x["messages"][2]["content"]=y["대사"]
with open(a.out,"w",encoding="utf-8") as f:
 for x in r:f.write(json.dumps(x,ensure_ascii=False)+"\n")

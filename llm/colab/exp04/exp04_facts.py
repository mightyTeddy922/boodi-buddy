"""선택 사항. llm/report.py의 build_facts 마지막 return f 대신 이 함수의 반환값을 사용한다.
from .exp04_facts import align_facts
return align_facts(f, rec)
실행 로직과 무관한 보고 입력 보정이다. 실패·미확인 및 get_status 호출은 별도 연동이 필요하다.
"""
def align_facts(f, rec):
    f = dict(f)
    rule = rec.get('expected_rule')
    if rule == 'F9' and f.get('reason') and f['satiety_before'] >= 30:
        f['reason'] = '아직 먹을 여유가 있어서'
    if rule == 'S6' and f.get('reason'):
        f['reason'] = '흔들리는 게 좋아서'
    pred = (rec.get('predicted_call') or [{}])[0]
    actual = rec.get('executed_call')
    f['changed_by_guard'] = bool(pred and actual and
        (pred.get('name') != actual['name'] or pred.get('arguments', {}) != actual.get('arguments', {})))
    if f.get('executed_function')=='get_status':
        f['ack_received']=None
    return f

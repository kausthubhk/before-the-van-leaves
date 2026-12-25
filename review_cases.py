"""Offline adversarial examples. No speech model, live accounts, or real jobs.
Run with python review_cases.py. Each input is a hypothetical structured observation.
"""
from dataclasses import dataclass, replace
import csv
from pathlib import Path

@dataclass(frozen=True)
class Job:
    job_match: bool = True
    current: bool = True
    part: str = 'matches'
    installed: str = 'yes'
    return_rule: str = 'required'
    custody: str = 'received'
    bill: str = 'covered'
    evidence: str = 'valid'

def review(j):
    if not j.job_match or not j.current:
        return {'refresh'}
    if j.installed == 'unclear':
        return {'clarify'}
    tasks = set()
    if j.part == 'unmapped':
        tasks.add('catalogue')
    if j.bill in ('unapproved charge','duplicate','uncertain scope'):
        tasks.add('billing review')
    if j.installed == 'no':
        if j.custody != 'unused returned':
            tasks.add('locate unused')
        if j.bill == 'replacement billed':
            tasks.add('billing review')
        return tasks or {'review ready'}
    if j.return_rule == 'unknown':
        tasks.add('policy review')
    elif j.return_rule == 'required':
        if j.custody == 'unknown':
            tasks.add('ask custody')
        elif j.custody == 'with tech':
            tasks.add('return pending')
        elif j.custody == 'courier':
            tasks.add('receipt pending')
        elif j.custody != 'received' or j.evidence != 'valid':
            tasks.add('check evidence')
    return tasks or {'review ready'}

# A deliberately weak form completeness baseline. All sample forms are populated.
# The strong checklist sees exactly the same structured facts as the voice path.
cases = []
def add(label, expected, **kwargs):
    cases.append((label,replace(Job(),**kwargs),set(expected.split('|'))))
add('complete exchange','review ready')
add('wrong job selected','refresh',job_match=False)
add('newer edit while speaking','refresh',current=False)
add('negation or postponed repair','clarify',installed='unclear')
add('approved equivalent','review ready',part='approved alternative')
add('unverified substitute','catalogue',part='unmapped')
add('no return required','review ready',return_rule='waived',custody='unknown')
add('policy missing','policy review',return_rule='unknown')
add('old board in bag','return pending',custody='with tech')
add('custody unclear','ask custody',custody='unknown')
add('courier has part','receipt pending',custody='courier')
add('warehouse scan belongs to another job','check evidence',evidence='wrong job')
add('unreadable receipt','check evidence',evidence='unreadable')
add('customer kept old part despite requirement','check evidence',custody='customer')
add('unapproved charge on covered part','billing review',bill='unapproved charge')
add('separately approved labour','review ready',bill='approved labour')
add('duplicate line','billing review',bill='duplicate')
add('no install spare returned','review ready',installed='no',custody='unused returned')
add('unused spare in van','locate unused',installed='no',custody='with tech')
add('no install but invoice says replaced','locate unused|billing review',installed='no',custody='unknown',bill='replacement billed')
add('independent issues','receipt pending|billing review',custody='courier',bill='uncertain scope')
add('unverified substitute and return','catalogue|return pending',part='unmapped',custody='with tech')
if __name__ == '__main__':
    results=[]
    for label,job,expected in cases:
        got=review(job)
        assert got==expected,(label,got,expected)
        results.append([label,' + '.join(sorted(expected)),' + '.join(sorted(got)),*vars(job).values()])
    with Path(__file__).with_name('review-results.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f)
        w.writerow(['case','expected','actual',*vars(Job())])
        w.writerows(results)
    print(len(results),'matched. Ready for human review:',sum(r[2]=='review ready' for r in results))
    # Controlled counterexample. Omitting a real event yields false readiness.
    assert review(Job(custody='with tech')) != review(Job(custody='received'))
    print('Incorrect input can hide a pending return. Independent receipt verification required.')

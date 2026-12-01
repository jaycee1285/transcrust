"""Compare raw native ASR reports; private text/differences stay outside repo.

The reference is another ASR output, not a human transcript. Word difference
rates describe agreement with that output and do not establish accuracy.
"""
import argparse
import json
from pathlib import Path
import re


def words(text):
    return re.findall(r"\w+(?:['’]\w+)*",text.casefold())


def edits(reference, candidate):
    n,m = len(reference),len(candidate)
    table = [list(range(m+1))]+[[i]+[0]*m for i in range(1,n+1)]
    for i in range(1,n+1):
        for j in range(1,m+1):
            table[i][j] = min(table[i-1][j]+1,table[i][j-1]+1,
                              table[i-1][j-1]+(reference[i-1]!=candidate[j-1]))
    changes = []
    i,j = n,m
    while i or j:
        if i and j and table[i][j]==table[i-1][j-1]+(reference[i-1]!=candidate[j-1]):
            if reference[i-1]!=candidate[j-1]:
                changes.append({'kind':'substitution','reference':reference[i-1],'candidate':candidate[j-1]})
            i,j = i-1,j-1
        elif i and table[i][j]==table[i-1][j]+1:
            changes.append({'kind':'deletion','reference':reference[i-1]})
            i -= 1
        else:
            changes.append({'kind':'insertion','candidate':candidate[j-1]})
            j -= 1
    return list(reversed(changes))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reference',type=Path)
    p.add_argument('candidate',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--first-only',action='store_true',help='compare first complete take when repeat counts differ')
    a = p.parse_args()
    if a.output.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error('private comparison output must stay outside repository')
    a.output.mkdir(parents=True,exist_ok=True)
    reports = [json.loads(path.read_text()) for path in [a.reference,a.candidate]]
    runs = [[r for c in report['cycles'] for r in c['runs']] for report in reports]
    stable = [all(r['text']==rr[0]['text'] for r in rr) if len(rr)>=2 else None for rr in runs]
    if a.first_only:
        runs = [rr[:1] for rr in runs]
    if not runs[0] or len(runs[0])!=len(runs[1]):
        p.error('reports need equal positive numbers of completed decodes')
    result = {'reference_report':str(a.reference),'candidate_report':str(a.candidate),
        'scope':'agreement with original ASR output, not human ground truth',
        'reference_repeats_identical':stable[0],
        'candidate_repeats_identical':stable[1],'first_only':a.first_only,'pairs':[]}
    for ref,got in zip(runs[0],runs[1],strict=True):
        rw,cw = words(ref['text']),words(got['text'])
        changed = edits(rw,cw)
        counts = {kind:sum(c['kind']==kind for c in changed) for kind in ['substitution','deletion','insertion']}
        result['pairs'].append({'exact_text_match':ref['text']==got['text'],
            'reference_word_count':len(rw),'candidate_word_count':len(cw),**counts,
            'word_difference_rate':len(changed)/max(len(rw),1),'changes':changed})
    (a.output/'comparison.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    markdown = '# Original and candidate raw ASR comparison\n\n'+result['scope']+'.\n\n'
    markdown += '## Original\n\n'+runs[0][0]['text']+'\n\n## Candidate\n\n'+runs[1][0]['text']+'\n\n## Word differences\n\n'
    markdown += '```json\n'+json.dumps(result['pairs'][0],indent=2,ensure_ascii=False)+'\n```\n'
    (a.output/'comparison.md').write_text(markdown)
    print(json.dumps({**{k:v for k,v in result.items() if k not in ['pairs','reference_report','candidate_report']},
                      'pairs':[{k:v for k,v in pair.items() if k!='changes'} for pair in result['pairs']]},indent=2))


if __name__=='__main__':
    main()

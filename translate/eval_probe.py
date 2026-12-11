"""Probe only: translates the eval set with the running model server and writes the answers (not merged to main)."""
import json, sys, time
from translate import headlines as H

def run(name, glossary, out):
    items = json.load(open('translate/eval_set.json', encoding='utf-8'))
    if not glossary:
        H.GLOSSARY = []
    res, t0 = [], time.time()
    for i in range(0, len(items), H.BATCH):
        chunk = items[i:i + H.BATCH]
        b0 = time.time()
        try:
            ja = H.translate_batch('http://127.0.0.1:8080', [H.plain(x['t']) for x in chunk])
        except Exception as e:
            print(f'batch failed {e}', file=sys.stderr); ja = None
        dt = time.time() - b0
        for k, x in enumerate(chunk):
            raw = ja[k] if ja else None
            t = H.labelled(x['t'], H.tidy(raw)) if isinstance(raw, str) else raw
            res.append({'t': x['t'], 'raw': raw, 'ja': t, 'valid': bool(t) and H.valid(x['t'], t), 'sec': round(dt / len(chunk), 1)})
    json.dump({'model': name, 'glossary': glossary, 'seconds': round(time.time() - t0), 'items': res},
              open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'::notice title=eval::{name} glossary={glossary} {round(time.time()-t0)} s')

if __name__ == '__main__':
    run(sys.argv[1], sys.argv[2] == '1', sys.argv[3])

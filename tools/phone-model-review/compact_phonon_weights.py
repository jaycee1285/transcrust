#!/usr/bin/env python3
"""Losslessly recode legacy Phonon C five-value weights into bounded KC256 panels."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import numpy as np

FORMAT = 'phonon-2-c-compact-v1'
BLOCK = 256
COLS = 16
ELEMENTS = BLOCK * COLS
TRIT_BYTES = (ELEMENTS + 4) // 5


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write_metadata(src, dst):
    """Bind provenance to existing compact bytes; also usable after an old conversion."""
    legacy = json.loads((src / 'weights.json').read_text())
    manifest = json.loads((dst / 'weights.json').read_text())
    proof = json.loads((dst / 'COMPACT-WEIGHTS.json').read_text())
    if legacy['_meta']['format'] != 'phonon-2-c-weights-v1' or manifest['_meta']['format'] != FORMAT:
        raise ValueError('metadata requires a legacy source and compact destination')
    source_hash, output_hash = sha(src / 'weights.bin'), sha(dst / 'weights.bin')
    if (proof['format'] != FORMAT or proof['source_sha256'] != source_hash
            or proof['output_sha256'] != output_hash
            or proof['output_bytes'] != (dst / 'weights.bin').stat().st_size
            or proof['source_bytes'] != (src / 'weights.bin').stat().st_size):
        raise ValueError('existing compact proof does not match source/output payloads')
    compact = {name: entry for name, entry in manifest.items()
               if entry.get('dtype') == 'five_value_compact'}
    tensors = proof['tensors']
    if len(compact) != proof['matrix_count'] or {t['name'] for t in tensors} != set(compact):
        raise ValueError('compact manifest/proof tensor identities differ')
    for tensor in tensors:
        entry = compact[tensor['name']]
        if (entry['shape'] != tensor['shape'] or entry['compact_bytes'] != tensor['compact_bytes']
                or not tensor['all_signs_and_nonzero_flags_equal']):
            raise ValueError('compact manifest disagrees with conversion proof')

    original_source = src / 'SOURCE.json'
    original = json.loads(original_source.read_text()) if original_source.exists() else {}
    if original.get('weights_sha256', source_hash) != source_hash:
        raise ValueError('legacy SOURCE.json does not identify its actual weights')
    if original.get('weights_bytes', proof['source_bytes']) != proof['source_bytes']:
        raise ValueError('legacy SOURCE.json weight size mismatch')
    if original_source.exists():
        shutil.copyfile(original_source, dst / 'SOURCE-LEGACY.json')
    recipe = Path(__file__).resolve()
    shutil.copyfile(recipe, dst / recipe.name)
    files = {path.name: {'bytes': path.stat().st_size, 'sha256': sha(path)}
             for path in sorted(dst.iterdir())
             if path.is_file() and path.name not in ('SOURCE.json', 'SHA256SUMS')}
    metadata = {key: original[key] for key in ('model', 'revision', 'license', 'native_engine_revision')
                if key in original}
    metadata.update(schema='transcrust-phonon-compact-source-v1', format=FORMAT,
                    weights_bytes=proof['output_bytes'], weights_sha256=output_hash,
                    recipe={'file': recipe.name, 'sha256': files[recipe.name]['sha256'],
                            'block_k': BLOCK, 'panel_n': COLS,
                            'signs': 'Five base-three trits per byte; low digit first',
                            'flags': 'High-magnitude bits only for nonzero signs; LSB first'},
                    source_legacy={'format': legacy['_meta']['format'],
                                   'weights_bytes': proof['source_bytes'],
                                   'weights_sha256': source_hash,
                                   'weights_manifest_sha256': sha(src / 'weights.json'),
                                   'provenance_file': 'SOURCE-LEGACY.json' if original else None},
                    files=files)
    (dst / 'SOURCE.json').write_text(json.dumps(metadata, indent=2) + '\n')
    # SOURCE itself is included here; the checksum file cannot hash itself.
    checksums = {name: details['sha256'] for name, details in files.items()}
    checksums['SOURCE.json'] = sha(dst / 'SOURCE.json')
    (dst / 'SHA256SUMS').write_text(''.join(f'{checksums[name]}  {name}\n' for name in sorted(checksums)))
    return metadata


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--src', type=Path, required=True)
    p.add_argument('--dst', type=Path, required=True)
    p.add_argument('--metadata-only', action='store_true',
                   help='Verify existing compact payload/proof and regenerate provenance/checksums')
    a = p.parse_args()
    if a.dst.resolve().is_relative_to(Path(__file__).resolve().parents[2]):
        p.error('model payloads must stay outside the repository')
    if a.metadata_only:
        metadata = write_metadata(a.src, a.dst)
        print(json.dumps({'format': metadata['format'], 'weights_bytes': metadata['weights_bytes'],
                          'weights_sha256': metadata['weights_sha256'], 'metadata_regenerated': True}, indent=2))
        return
    a.dst.mkdir(parents=True, exist_ok=False)
    entries = json.loads((a.src / 'weights.json').read_text())
    if entries['_meta']['format'] != 'phonon-2-c-weights-v1':
        p.error('source must be the legacy C format')
    data = np.memmap(a.src / 'weights.bin', dtype=np.uint8, mode='r')
    result = copy.deepcopy(entries)
    offsets = sorted({v for e in entries.values() for k, v in e.items()
                      if (k == 'offset' or k.endswith('_offset')) and isinstance(v, int)})
    ends = dict(zip(offsets, offsets[1:] + [data.size]))
    retained = sorted({v for e in entries.values() for k, v in e.items()
                       if (k == 'offset' or k.endswith('_offset')) and isinstance(v, int)
                       and k not in ('signs_offset', 'flags_offset')})
    report = {'source': str(a.src.resolve()), 'format': FORMAT,
              'block': [BLOCK, COLS], 'source_sha256': sha(a.src / 'weights.bin'),
              'tensors': []}
    with (a.dst / 'weights.bin').open('wb') as out:
        def align():
            out.write(b'\0' * ((-out.tell()) % 64))
        def write(raw):
            align()
            start = out.tell()
            out.write(raw)
            return start
        relocated = {off: write(data[off:ends[off]].tobytes()) for off in retained}
        for e in result.values():
            for key in list(e):
                if (key == 'offset' or key.endswith('_offset')) and key not in ('signs_offset', 'flags_offset'):
                    e[key] = relocated[e[key]]
        for name, old in entries.items():
            if old.get('dtype') != 'five_value':
                continue
            k, n = old['shape']
            if k % BLOCK or n % COLS:
                raise ValueError(f'unsupported compact tensor shape: {name} {k,n}')
            raw = data[old['signs_offset']:old['signs_offset'] + k*n//4]
            signs = ((raw[:, None] >> np.arange(0, 8, 2, dtype=np.uint8)) & 3).reshape(k, n)
            if signs.max() > 2:
                raise ValueError(f'invalid legacy sign code: {name}')
            raw = data[old['flags_offset']:old['flags_offset'] + k*n//8]
            flags = np.unpackbits(raw, bitorder='little').reshape(k, n)
            signs = signs.reshape(k//BLOCK, BLOCK, n//COLS, COLS).transpose(2,0,1,3).reshape(-1,ELEMENTS)
            flags = flags.reshape(k//BLOCK, BLOCK, n//COLS, COLS).transpose(2,0,1,3).reshape(-1,ELEMENTS)
            padded = np.pad(signs, ((0,0),(0,(-ELEMENTS)%5)))
            trits = (padded.reshape(signs.shape[0],-1,5).astype(np.uint16)
                     * np.array([1,3,9,27,81],dtype=np.uint16)).sum(axis=2).astype(np.uint8)
            # Exhaustively prove every represented sign and nonzero magnitude flag.
            restored = ((trits[:,:,None] // np.array([1,3,9,27,81],dtype=np.uint16)) % 3).reshape(signs.shape[0],-1)[:,:ELEMENTS]
            if not np.array_equal(restored, signs):
                raise AssertionError(f'trit round-trip failed: {name}')
            align(); start = out.tell(); index = [0]; nonzero = 0
            for i in range(signs.shape[0]):
                high = flags[i][signs[i] != 1]
                packed = np.packbits(high, bitorder='little')
                if not np.array_equal(np.unpackbits(packed, bitorder='little')[:high.size], high):
                    raise AssertionError(f'flag round-trip failed: {name}')
                out.write(trits[i].tobytes()); out.write(packed.tobytes())
                index.append(out.tell()-start); nonzero += high.size
            if index[-1] >= 2**32:
                raise ValueError('per-tensor compact offsets exceed uint32')
            idx = write(np.asarray(index,dtype='<u4').tobytes())
            e = result[name]
            del e['signs_offset']; del e['flags_offset']
            e.update(dtype='five_value_compact', compact_offset=start,
                     compact_bytes=index[-1], compact_index_offset=idx)
            report['tensors'].append({'name':name,'shape':[k,n], 'blocks':len(index)-1,
                                      'nonzero':nonzero, 'compact_bytes':index[-1],
                                      'index_bytes':4*len(index), 'all_signs_and_nonzero_flags_equal':True})
            print(f'{len(report["tensors"]):3d}: {name}: {k*n*3//8} -> {index[-1]+4*len(index)}',flush=True)
    result['_meta'].update(format=FORMAT, converter='compact_phonon_weights.py',
                           compact_block_k=BLOCK,compact_panel_n=COLS)
    (a.dst/'weights.json').write_text(json.dumps(result,indent=1)+'\n')
    for path in a.src.iterdir():
        if path.is_file() and path.name not in ('weights.bin', 'weights.json', 'SOURCE.json',
                                               'SHA256SUMS', 'SOURCE-LEGACY.json',
                                               'COMPACT-WEIGHTS.json', Path(__file__).name):
            shutil.copyfile(path,a.dst/path.name)
    report.update(source_bytes=data.size, output_bytes=(a.dst/'weights.bin').stat().st_size,
                  output_sha256=sha(a.dst/'weights.bin'), matrix_count=len(report['tensors']),
                  logical_weights=sum(np.prod(t['shape']).item() for t in report['tensors']))
    (a.dst/'COMPACT-WEIGHTS.json').write_text(json.dumps(report,indent=2)+'\n')
    write_metadata(a.src, a.dst)
    print(json.dumps({k:v for k,v in report.items() if k!='tensors'},indent=2))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Generate an isolated custom tackle catalog; never modify the input catalog."""
import argparse
import copy
import hashlib
import json
import lzma
from pathlib import Path
import sqlite3
import struct
import subprocess
import tempfile

LOAD = 'kngaaefkpka'
DRAG = 'omghfmdfjpc'
MOTOR_POWER = 'afmboidbbaj'
MOTOR_SLOT = 'dfjpnambjcj'
LEADER_LENGTH = 'hkgndoipdlc'
BAIT_MAX_HOOK_SIZE = 'acclagajcdn'
NEREIS = 'fb_nereis'
MAX_HOOK_SIZE = 33
SHORT_LEADER_SUBTYPES = {4, 5}  # Marine and shock leaders.
SHORT_LEADER_CM = 10
BITS = struct.unpack('<I', struct.pack('<f', 1000.0))[0]
CATEGORIES = {3, 6, 11, 12, 13, 57}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def decode_blob(raw):
    props = raw[0]
    filters = [dict(id=lzma.FILTER_LZMA1, dict_size=int.from_bytes(raw[1:5], 'little'),
                    lc=props % 9, lp=props // 9 % 5, pb=props // 45)]
    return lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filters).decompress(raw[13:]), raw[:13], filters


def select_templates(db, available=None):
    prices = {}
    for table in ('item_price', 'shop_item'):
        for item, silver, gold in db.execute(f'SELECT item_id,silver,gold FROM {table}'):
            old = prices.get(item, (0, 0))
            prices[item] = (max(old[0], silver), max(old[1], gold))
    choices = {}
    for row in db.execute('SELECT d.*, c.name,c.name_zh,c.kind AS catalog_kind FROM item_def d JOIN item_catalog c USING(item_id) ORDER BY d.item_id'):
        if (available is not None and row['item_id'] not in available) or row['category'] not in CATEGORIES or row['item_id'].endswith('_custom_1000kg'):
            continue
        silver, gold = prices.get(row['item_id'], (0, 0))
        if silver <= 0 and gold <= 0:
            continue
        attrs = json.loads(row['attrs_json'])
        group = (row['category'], attrs.get('fopbhlmkcpe', 0) if row['category'] != 57 else 0)
        candidate = dict(row, silver=silver, gold=gold, group=list(group))
        # Gold is the common listed price for dual-currency/premium goods.
        # Categories without gold prices rank by silver; no invented exchange rate.
        rank = (gold, silver, row['item_id'])
        if group not in choices or rank > choices[group][0]:
            choices[group] = (rank, candidate)
    return [choices[g][1] for g in sorted(choices)]


def generate(root, output, codec):
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError('output must be a new directory')
    db = sqlite3.connect((root / 'server_data/static.sqlite3').as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    if db.execute("SELECT 1 FROM item_def WHERE item_id LIKE '%_custom_1000kg' LIMIT 1").fetchone():
        raise ValueError('input already contains custom parts; use --base-ref v0.1.10')
    templates = None
    spec = read_json(root / 'internal/wiregen/testdata/wire_spec.json')['classes']
    def fields(v):
        return {f['name']: v['Fields'][f['idx']] for f in spec[v['Class']]['fields']}
    def val(v, key):
        f = fields(v).get(key)
        if f is None:
            return None
        return f['Str'] if f['Op'] in ('STR','U16STR','U32N') else f['Num']
    wire = root / 'internal/gameserver/assets/config_wire'
    with tempfile.TemporaryDirectory(prefix='rf4-custom-') as temp:
        temp = Path(temp)
        docs, formats = {}, {}
        for typ in (1, 2):
            data, header, filt = decode_blob((wire / f'type_{typ}.bin').read_bytes())
            (temp / f'{typ}.raw').write_bytes(data)
            subprocess.run([str(codec), 'decode', str(temp / f'{typ}.raw'), str(temp / f'{typ}.json')], check=True)
            docs[typ] = read_json(temp / f'{typ}.json')
            formats[typ] = header, filt
        definitions = docs[1]['Root']['Items']
        originals = {val(v, 'nhjofmmmngl'): v for v in definitions}
        offers = {v['Fields'][0]['Str']: v for v in docs[2]['Root']['Items']}
        # Sea ragworm starts at the original minimum sea-hook size, but also
        # accepts the largest hook sizes in the catalog.
        fields(originals[NEREIS])[BAIT_MAX_HOOK_SIZE]['Num'] = MAX_HOOK_SIZE
        templates = select_templates(db, originals.keys() & offers.keys())
        if any(t['item_id'] not in originals or t['item_id'] not in offers for t in templates):
            raise ValueError('selected template missing from client catalog')
        original_count = len(definitions)
        next_id = max(val(v, 'iofbjlaadfg') or 0 for v in definitions) + 1
        custom_names = {t['item_id']: (t['name_zh'] or t['name'] or t['item_id']) + ' \u5b9a\u5236' for t in templates}
        if len(set(custom_names.values())) != len(custom_names) or any(n in originals for n in custom_names.values()):
            raise ValueError('custom names collide')
        clones, rows = {}, []
        def has_strength(node):
            if not node or node['Kind'] != 'obj':
                return False
            nf = fields(node)
            return (LOAD in nf or DRAG in nf or
                    any(has_strength(field.get('Val')) for field in node['Fields']))

        def clone(source, motor_power=None):
            nonlocal next_id
            if source in clones:
                return copy.deepcopy(clones[source])
            row = db.execute('SELECT * FROM item_def WHERE item_id=?', (source,)).fetchone()
            if row is None or source not in originals:
                raise ValueError('missing component definition: ' + source)
            # Oil, handles, bearings, spools, etc. keep their existing identities.
            # Only independent strength-bearing parts need a custom definition.
            # Cloning oil would add redundant entries to every workshop's oil list.
            if motor_power is None and source not in custom_names and not has_strength(originals[source]):
                return copy.deepcopy(originals[source])
            v = copy.deepcopy(originals[source])
            f = fields(v)
            new_id = custom_names.get(source, source + '_custom_1000kg')
            numeric = next_id
            next_id += 1
            f['nhjofmmmngl']['Str'] = new_id
            f['iofbjlaadfg']['Num'] = numeric
            # The shipped rodflyonehand_test refers to spin_10157_M82M through
            # icjbboidfga; boxed goods use it for their original resource too.
            # Keep both reference slots pointed at existing client resources.
            # This preserves the catalog's alias pattern, but still requires
            # in-game validation for new rod/reel IDs (see the change spec).
            for alias in ('icjbboidfga', 'chfafilgifj'):
                if alias in f:
                    f[alias]['Str'] = val(originals[source], alias) or source
            clones[source] = v
            def mutate(node):
                if not node or node['Kind'] != 'obj':
                    return
                nf = fields(node)
                for key in (LOAD, DRAG):
                    if key in nf:
                        nf[key]['Num'] = BITS
                for item in node['Fields']:
                    child = item.get('Val')
                    if child and child['Kind'] == 'obj':
                        identity = val(child, 'nhjofmmmngl')
                        if identity in originals and (identity in custom_names or has_strength(originals[identity])):
                            item['Val'] = clone(identity)
                        else:
                            mutate(child)
            mutate(v)
            if source in custom_names and row['category'] == 13 and val(v, 'fopbhlmkcpe') in SHORT_LEADER_SUBTYPES:
                f[LEADER_LENGTH]['Num'] = struct.unpack('<I', struct.pack('<f', SHORT_LEADER_CM))[0]
            if motor_power is not None:
                f[MOTOR_POWER]['Num'] = struct.unpack('<I', struct.pack('<f', motor_power))[0]
            # SQL attrs mirror the full typed definition, including nested parts.
            def attrs(node):
                result = {}
                for key, field in fields(node).items():
                    if field['Val']:
                        child = field['Val']
                        if child['Kind']=='obj': result[key]=attrs(child)
                        elif child['Kind']=='null': result[key]=None
                        elif child['Kind']=='u32arr': result[key]=[x['Num'] for x in child['Items']]
                        else:
                            # Retain complex fields from the original JSON below.
                            continue
                    elif field['Op'] in ('STR','U16STR','U32N'): result[key]=field['Str']
                    else: result[key]=field['Num']
                return result
            data = json.loads(row['attrs_json'])
            data.update(attrs(v))
            rows.append((numeric,new_id,row['category'],row['kind'],row['brand'],json.dumps(data,ensure_ascii=False)))
            definitions.append(v)
            return copy.deepcopy(v)
        manifest=[]
        for t in templates:
            v=clone(t['item_id'])
            item=val(v,'nhjofmmmngl')
            offer=copy.deepcopy(offers[t['item_id']]);offer['Fields'][0]['Str']=item
            docs[2]['Root']['Items'].append(offer)
            manifest.append(dict(source=t['item_id'],item_id=item,numeric_id=val(v,'iofbjlaadfg'),
                                 category=t['category'],subtype=t['group'][1],name=(t['name_zh'] or t['name'] or t['item_id'])+' \u5b9a\u5236',
                                 silver=t['silver'],gold=t['gold'],strength_kg=4000 if t['category']==6 else 1000))
            manifest[-1]['wear_protected'] = True
            if t['category'] == 13 and t['group'][1] in SHORT_LEADER_SUBTYPES:
                manifest[-1]['length_m'] = SHORT_LEADER_CM / 100
                manifest[-1]['name'] = item.replace(' 2m ', ' 0.1m ')
            if t['category']==6:
                manifest[-1]['friction_drag_kg']=1000
        # Append the motor after all previously released IDs have been allocated.
        # Existing player saves keep their item and component definition IDs.
        for product in manifest:
            if product['category'] != 6:
                continue
            reel = clones[product['source']]
            slot = fields(reel).get(MOTOR_SLOT)
            if not slot or not slot['Val'] or slot['Val']['Kind'] != 'obj':
                continue
            motor_source = val(slot['Val'], 'nhjofmmmngl')
            motor = clone(motor_source, motor_power=500)
            slot['Val'] = motor
            motor_id = val(motor, 'iofbjlaadfg')
            motor_attrs = next(json.loads(row[5]) for row in rows if row[0] == motor_id)
            index = next(i for i, row in enumerate(rows) if row[0] == product['numeric_id'])
            *meta, original_attrs = rows[index]
            reel_attrs = json.loads(original_attrs)
            reel_attrs[MOTOR_SLOT] = motor_attrs
            rows[index] = (*meta, json.dumps(reel_attrs, ensure_ascii=False))
            product['motor_power_kg'] = 500
        # Numeric IDs are array indices in the client catalog.
        definitions[original_count:] = sorted(definitions[original_count:], key=lambda v: val(v,'iofbjlaadfg'))
        ids = [val(v,'iofbjlaadfg') for v in definitions if val(v,'iofbjlaadfg') is not None]
        if len(set(ids)) != len(ids):
            raise ValueError('duplicate numeric IDs')
        output.mkdir(parents=True)
        target=sqlite3.connect(output/'static.sqlite3')
        db.backup(target)
        with target:
            target.execute(
                'UPDATE item_def SET attrs_json=json_set(attrs_json, ?, ?) WHERE item_id=?',
                (f'$.{BAIT_MAX_HOOK_SIZE}', MAX_HOOK_SIZE, NEREIS),
            )
            # fishstore_010 originally inherits the unbranded fishing-store
            # witness. Adding only custom rows would make it an explicit shelf
            # and hide original categories (bait, floats, feeders, etc.).
            # Materialize that exact original shelf before adding the new rows.
            if not db.execute("SELECT 1 FROM shop_item WHERE store_id='fishstore_010' LIMIT 1").fetchone():
                catalog = read_json(root / 'internal/store/assets/shop_kind_defs.json')
                store_def = catalog['stores']['fishstore_010']
                witness = catalog['sources'].get(str(store_def['kind']))
                if store_def['brands'] or store_def.get('shelf') or not witness:
                    raise ValueError('fishstore baseline changed; inspect its shelf resolution first')
                copied = target.execute('INSERT INTO shop_item SELECT ?,item_id,silver,gold,stock FROM shop_item WHERE store_id=?',
                                        ('fishstore_010', witness)).rowcount
                if not copied:
                    raise ValueError('fishstore witness has no recorded shelf')
            target.executemany('INSERT INTO item_def VALUES(?,?,?,?,?,?)',rows)
            for source, v in clones.items():
                item, numeric = val(v, 'nhjofmmmngl'), val(v, 'iofbjlaadfg')
                target.execute('INSERT INTO item_catalog SELECT ?,name,name_zh,kind,? FROM item_catalog WHERE item_id=?', (item,numeric,source))
                target.execute('INSERT INTO item_price SELECT ?,silver,gold,stock FROM item_price WHERE item_id=?',(item,source))
            for t,m in zip(templates,manifest):
                target.execute('INSERT OR REPLACE INTO item_catalog VALUES(?,?,?,?,?)',(m['item_id'],m['name'],m['name'],t['catalog_kind'],m['numeric_id']))
                target.execute('INSERT OR REPLACE INTO item_price VALUES(?,?,?,?)',(m['item_id'],m['silver'],m['gold'],1000))
                target.execute('INSERT INTO shop_item VALUES(?,?,?,?,?)',('fishstore_010',m['item_id'],m['silver'],m['gold'],1000))
        target.close();db.close()
        (output/'config_wire').mkdir()
        index=read_json(wire/'index.json')
        for typ in (1,2):
            write_json(temp/f'{typ}.json',docs[typ])
            subprocess.run([str(codec),'encode',str(temp/f'{typ}.json'),str(temp/f'{typ}.out')],check=True)
            header,filt=formats[typ]
            data=(temp/f'{typ}.out').read_bytes()
            # The uncompressed size in an LZMA-alone header must match the new payload.
            header=header[:5]+len(data).to_bytes(8,'little')
            blob=header+lzma.compress(data,format=lzma.FORMAT_RAW,filters=filt)
            if decode_blob(blob)[0]!=data: raise ValueError('compression roundtrip failed')
            (output/'config_wire'/f'type_{typ}.bin').write_bytes(blob)
            digest=hashlib.sha1(blob).hexdigest()
            index['types'][str(typ)]={'sha1':digest,'bytes':len(blob)}
            index['versions'][typ-1]=digest
        write_json(output/'config_wire/index.json',index)
        reels=read_json(root/'internal/gameserver/assets/reel_strength.json')
        for m in manifest:
            if m['category']==6:
                reels['reels'][m['item_id']]={'model':m['name'],'root_spec':4000,'base_drag':1000,'tier':'custom','lock_at_root_spec':True}
        write_json(output/'reel_strength.json',reels)
        write_json(output/'custom_tackle.json',manifest)
        return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--base-ref', help='read pristine source assets from this local Git ref')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--codec',type=Path,required=True)
    args=parser.parse_args()
    if args.base_ref:
        with tempfile.TemporaryDirectory(prefix='rf4-base-') as base:
            paths=['server_data/static.sqlite3','internal/wiregen/testdata/wire_spec.json','internal/gameserver/assets/reel_strength.json','internal/gameserver/assets/config_wire/index.json','internal/store/assets/shop_kind_defs.json']
            paths += [f'internal/gameserver/assets/config_wire/type_{i}.bin' for i in (1,2)]
            for path in paths:
                content=subprocess.run(['git','-C',str(args.root),'show',args.base_ref+':'+path],check=True,capture_output=True).stdout
                dest=Path(base)/path; dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content)
            result=generate(base,args.output,args.codec.resolve())
    else:
        result=generate(args.root,args.output,args.codec.resolve())
    print(f'Generated {len(result)} custom products in {args.output}')

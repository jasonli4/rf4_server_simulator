#!/usr/bin/env python3
"""Generate an isolated custom tackle catalog; never modify the input catalog."""
import argparse
import copy
import hashlib
import json
import lzma
from pathlib import Path
import re
import sqlite3
import struct
import subprocess
import tempfile

LOAD = 'kngaaefkpka'
DRAG = 'omghfmdfjpc'
MOTOR_POWER = 'afmboidbbaj'
MOTOR_SLOT = 'dfjpnambjcj'
SPOOL_SLOT = 'dlfjnokncfl'
SPOOL_SIZE = 'gkfbafmbpam'
HOOK_SIZE = 'gkfbafmbpam'
LEADER_LENGTH = 'hkgndoipdlc'
BAIT_MAX_HOOK_SIZE = 'acclagajcdn'
NEREIS = 'fb_nereis'
MAX_HOOK_SIZE = 33
SHORT_LEADER_CM = 10
CUSTOM_MOTOR_KG = 900
CUSTOM_REEL_ROOT_KG = 4000
BITS = struct.unpack('<I', struct.pack('<f', 1000.0))[0]
CATEGORIES = {3, 6, 11, 12, 13, 14, 15, 57}
ROD_STIFFNESS = 'ndpfblpkagj'
LEADER_MATERIAL = 'ocmbfkebgpp'
LINE_LENGTH = 'ljnnpokapig'
LINE_DIAMETER = 'ciichedlnjh'
CUSTOM_BRAID_SOURCE = 'braid_15118'
CUSTOM_BRAID_LENGTH_M = 3000
CUSTOM_BRAID_DIAMETER_MM = 0.14
ROD_POWER = {1: 'UL', 2: 'L', 3: 'ML', 4: 'M', 5: 'MH', 6: 'H', 7: 'XH'}
LEADER_LABELS = {0: '路亚引线', 1: '飞德引线', 2: '铰链引线', 4: '海子线', 5: '震子线'}


def float_bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def decode_blob(raw):
    props = raw[0]
    filters = [dict(id=lzma.FILTER_LZMA1, dict_size=int.from_bytes(raw[1:5], 'little'),
                    lc=props % 9, lp=props // 9 % 5, pb=props // 45)]
    return lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=filters).decompress(raw[13:]), raw[:13], filters


def select_templates(db, available=None, offers=None, previous_products=()):
    prices = {}
    for table in ('item_price', 'shop_item'):
        for item, silver, gold in db.execute(f'SELECT item_id,silver,gold FROM {table}'):
            old = prices.get(item, (0, 0))
            prices[item] = (max(old[0], silver), max(old[1], gold))
    choices, candidates = {}, {}
    for row in db.execute('SELECT d.*, c.name,c.name_zh,c.kind AS catalog_kind FROM item_def d JOIN item_catalog c USING(item_id) ORDER BY d.item_id'):
        if (available is not None and row['item_id'] not in available) or row['category'] not in CATEGORIES or row['item_id'].endswith('_custom_1000kg'):
            continue
        silver, gold = prices.get(row['item_id'], (0, 0))
        if silver <= 0 and gold <= 0:
            continue
        attrs = json.loads(row['attrs_json'])
        category = row['category']
        subtype = attrs.get('fopbhlmkcpe', 0)
        variant = 0
        spool_size = 0
        if category == 3:
            variant = attrs.get(ROD_STIFFNESS, 0)
        elif category == 6:
            variant = int(bool(attrs.get(MOTOR_SLOT)))
            spool_size = (attrs.get(SPOOL_SLOT) or {}).get(SPOOL_SIZE, 0)
            if spool_size <= 0 or spool_size != attrs.get(SPOOL_SIZE):
                raise ValueError('invalid stock spool size: ' + row['item_id'])
        elif category == 12:
            variant = attrs[HOOK_SIZE]
        elif category == 15:
            subtype = attrs.get(LEADER_MATERIAL, 0)
        elif category == 11 and row['item_id'] == CUSTOM_BRAID_SOURCE:
            variant = 1
        group = (category, subtype, variant, spool_size)
        candidate = dict(row, silver=silver, gold=gold, group=list(group))
        candidates[row['item_id']] = candidate
        # Gold is the common listed price for dual-currency/premium goods.
        # Categories without gold prices rank by silver; no invented exchange rate.
        rank = (offers is None or row['item_id'] in offers, gold, silver, row['item_id'])
        if group not in choices or rank > choices[group][0]:
            choices[group] = (rank, candidate)
    for product in previous_products:
        source = product['source']
        if source not in candidates:
            raise ValueError('published item no longer has a purchasable base definition: ' + source)
        candidate = candidates[source]
        group = tuple(candidate['group'])
        choices[group] = (None, candidate)
    return [choices[g][1] for g in sorted(choices)]


def previous_catalog(root):
    if root is None:
        return [], {}
    products = read_json(root / 'internal/gameserver/assets/custom_tackle.json')
    root_ids = {product['item_id'] for product in products}
    uri = (root / 'server_data/static.sqlite3').resolve().as_uri() + '?mode=ro'
    db = sqlite3.connect(uri, uri=True)
    ids = {item: numeric for item, numeric in db.execute('SELECT item_id,numeric_id FROM item_def')
           if item in root_ids or item.endswith('_custom_1000kg')}
    db.close()
    if not root_ids <= ids.keys():
        raise ValueError('published custom definitions are missing from the static catalog')
    return products, ids


def product_name(template):
    category, subtype, variant, spool_size = template['group']
    if template['item_id'] == CUSTOM_BRAID_SOURCE:
        return f'编织线 {CUSTOM_BRAID_LENGTH_M}米 {CUSTOM_BRAID_DIAMETER_MM}毫米 定制'
    name = template['name_zh'] or template['name'] or template['item_id']
    if category in (13, 57):
        name = re.sub(r'\s+\d+(?:\.\d+)?\s*(?:cm|m)$', '', name, flags=re.IGNORECASE)
        label = '铅芯线' if category == 57 else LEADER_LABELS.get(subtype, '引线')
        return f'{name}（{label} 10厘米） 定制'
    if category == 3 and variant in (1, 2):
        label = '超轻' if variant == 1 else '轻型'
        return f'{name}（{label}） 定制'
    if category == 6:
        return f'{name}（线杯规格 {spool_size}） 定制'
    return name + ' 定制'


def generate(root, output, codec, previous=None):
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError('output must be a new directory')
    db = sqlite3.connect((root / 'server_data/static.sqlite3').as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    if db.execute("SELECT 1 FROM item_def WHERE item_id LIKE '%_custom_1000kg' LIMIT 1").fetchone():
        raise ValueError('input already contains custom parts; use a pristine --base-ref')
    published, published_ids = previous_catalog(previous)
    previous_names = {p['source']: p['item_id'] for p in published}
    reels = read_json(root / 'internal/gameserver/assets/reel_strength.json')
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
        templates = select_templates(db, originals.keys(), offers, published)
        if not any(t['item_id'] == CUSTOM_BRAID_SOURCE for t in templates):
            raise ValueError('missing 3000 m braid template: ' + CUSTOM_BRAID_SOURCE)
        # Some shop SKUs (such as pole rods) have a Type 1 definition but no
        # Type 2 offer. Reuse the standard non-special shop entry for them.
        standard_offer = next(offer for offer in offers.values()
                              if offer['Fields'][1]['Num'] == offer['Fields'][2]['Num'] == 0
                              and all(field['Val']['Kind'] == 'null' for field in offer['Fields'][4:]))
        original_count = len(definitions)
        original_ids = {val(v, 'iofbjlaadfg') for v in definitions}
        if original_ids.intersection(published_ids.values()):
            raise ValueError('published custom IDs overlap the baseline catalog')
        next_id = max(max(n for n in original_ids if n is not None), max(published_ids.values(), default=0)) + 1
        custom_names = {}
        for template in templates:
            source = template['item_id']
            prior_component = source + '_custom_1000kg'
            custom_names[source] = previous_names.get(source) or (
                prior_component if prior_component in published_ids else product_name(template)
            )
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
            numeric = published_ids.get(new_id)
            if numeric is None:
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
            if source in custom_names and row['category'] == 13:
                f[LEADER_LENGTH]['Num'] = float_bits(SHORT_LEADER_CM)
            if source in custom_names and source == CUSTOM_BRAID_SOURCE:
                f[LINE_LENGTH]['Num'] = CUSTOM_BRAID_LENGTH_M
                f[LINE_DIAMETER]['Num'] = float_bits(CUSTOM_BRAID_DIAMETER_MM)
            if motor_power is not None:
                f[MOTOR_POWER]['Num'] = float_bits(motor_power)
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
            if source in custom_names and row['category'] == 57:
                # Type 12022 carries color and strength. Length is a server
                # catalog attribute in meters, as it is for the stock leadcore.
                data[LINE_LENGTH] = SHORT_LEADER_CM / 100
            rows.append((numeric,new_id,row['category'],row['kind'],row['brand'],json.dumps(data,ensure_ascii=False)))
            definitions.append(v)
            return copy.deepcopy(v)
        manifest=[]
        for t in templates:
            v=clone(t['item_id'])
            item=val(v,'nhjofmmmngl')
            offer = copy.deepcopy(offers.get(t['item_id'], standard_offer))
            offer['Fields'][0]['Str'] = item
            if t['item_id'] not in offers:
                offer['Fields'][3]['Num'] = t['gold']
            docs[2]['Root']['Items'].append(offer)
            category, subtype, variant, spool_size = t['group']
            product = dict(source=t['item_id'], item_id=item, numeric_id=val(v,'iofbjlaadfg'),
                           category=category, subtype=subtype, name=product_name(t),
                           silver=t['silver'], gold=t['gold'], wear_protected=True)
            if category != 6:
                product['strength_kg'] = 1000
            if category == 3:
                product['rod_stiffness'] = variant
                if variant in ROD_POWER:
                    product['rod_power'] = ROD_POWER[variant]
            if category == 12:
                if val(v, HOOK_SIZE) != variant:
                    raise ValueError('client hook size differs from the static catalog: ' + t['item_id'])
                product['hook_size'] = variant
            if category in (13, 57):
                product['length_m'] = SHORT_LEADER_CM / 100
            if t['item_id'] == CUSTOM_BRAID_SOURCE:
                product['length_m'] = CUSTOM_BRAID_LENGTH_M
                product['diameter_mm'] = CUSTOM_BRAID_DIAMETER_MM
            if category == 6:
                if val(v, SPOOL_SIZE) != spool_size or val(fields(v)[SPOOL_SLOT]['Val'], SPOOL_SIZE) != spool_size:
                    raise ValueError('client spool size differs from the static catalog: ' + t['item_id'])
                product['spool_size'] = spool_size
                product['friction_drag_kg'] = 1000
                source_root = reels['reels'].get(t['item_id'], {}).get('root_spec', 0)
                product['lock_rule'] = 'electric_multiplier' if variant else ('root' if source_root > 0 else 'friction_multiplier')
                if source_root > 0:
                    product['strength_kg'] = CUSTOM_REEL_ROOT_KG
                    reels['reels'][item] = dict(model=product['name'], root_spec=CUSTOM_REEL_ROOT_KG,
                                                base_drag=1000, tier='custom', lock_at_root_spec=not variant)
            manifest.append(product)
        for product in manifest:
            if product['category'] != 6:
                continue
            reel = clones[product['source']]
            slot = fields(reel).get(MOTOR_SLOT)
            if not slot or not slot['Val'] or slot['Val']['Kind'] != 'obj':
                continue
            motor_source = val(slot['Val'], 'nhjofmmmngl')
            motor = clone(motor_source, motor_power=CUSTOM_MOTOR_KG)
            slot['Val'] = motor
            motor_id = val(motor, 'iofbjlaadfg')
            motor_attrs = next(json.loads(row[5]) for row in rows if row[0] == motor_id)
            index = next(i for i, row in enumerate(rows) if row[0] == product['numeric_id'])
            *meta, original_attrs = rows[index]
            reel_attrs = json.loads(original_attrs)
            reel_attrs[MOTOR_SLOT] = motor_attrs
            rows[index] = (*meta, json.dumps(reel_attrs, ensure_ascii=False))
            product['motor_power_kg'] = CUSTOM_MOTOR_KG
        missing_published = published_ids.keys() - {row[1] for row in rows}
        if missing_published:
            raise ValueError(f'published custom definitions would be removed: {sorted(missing_published)}')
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
        write_json(output/'reel_strength.json',reels)
        write_json(output/'custom_tackle.json',manifest)
        return manifest

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--base-ref', help='read pristine source assets from this local Git ref')
    previous_source = parser.add_mutually_exclusive_group()
    previous_source.add_argument('--previous-ref', help='preserve published item and component IDs from this Git ref')
    previous_source.add_argument('--previous-dir', type=Path, help='preserve IDs from a previous release directory')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--codec',type=Path,required=True)
    args=parser.parse_args()
    def copy_git_assets(ref, target, paths):
        for path in paths:
            content = subprocess.run(['git', '-C', str(args.root), 'show', ref + ':' + path],
                                     check=True, capture_output=True).stdout
            dest = target / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)

    with tempfile.TemporaryDirectory(prefix='rf4-base-') as directory:
        base = args.root
        previous = args.previous_dir
        if args.base_ref:
            base = Path(directory) / 'base'
            paths=['server_data/static.sqlite3','internal/wiregen/testdata/wire_spec.json','internal/gameserver/assets/reel_strength.json','internal/gameserver/assets/config_wire/index.json','internal/store/assets/shop_kind_defs.json']
            paths += [f'internal/gameserver/assets/config_wire/type_{i}.bin' for i in (1,2)]
            copy_git_assets(args.base_ref, base, paths)
        if args.previous_ref:
            previous = Path(directory) / 'previous'
            copy_git_assets(args.previous_ref, previous, ['server_data/static.sqlite3', 'internal/gameserver/assets/custom_tackle.json'])
        result = generate(base, args.output, args.codec.resolve(), previous)
    print(f'Generated {len(result)} custom products in {args.output}')

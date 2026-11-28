"""Run: python -m unittest discover -s tools -p test_generate_custom_tackle.py.

Set RF4_CATALOG_CODEC to a built tools/catalogcodec executable to also run the
full, reproducible catalog generation and published ID preservation check.
"""
import collections
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import tempfile
import unittest

from generate_custom_tackle import (
    BAIT_MAX_HOOK_SIZE, BITS, CUSTOM_BRAID_SOURCE, HOOK_SIZE, LEADER_LENGTH, LINE_DIAMETER, LINE_LENGTH, MAX_HOOK_SIZE, MOTOR_POWER, MOTOR_SLOT, NEREIS,
    ROD_STIFFNESS, SPOOL_SIZE, SPOOL_SLOT, decode_blob, generate, previous_catalog, read_json, select_templates,
)


class TemplateSelectionTest(unittest.TestCase):
    def test_price_subtype_and_client_availability(self):
        with sqlite3.connect(':memory:') as db:
            db.row_factory = sqlite3.Row
            db.executescript('''
                CREATE TABLE item_def(numeric_id, item_id, category, kind, brand, attrs_json);
                CREATE TABLE item_catalog(item_id, name, name_zh, kind, numeric_id);
                CREATE TABLE item_price(item_id, silver, gold, stock);
                CREATE TABLE shop_item(store_id, item_id, silver, gold, stock);
            ''')
            entries = [
                ('cheap', 3, 1, 100, 1), ('expensive', 3, 1, 500, 5),
                ('premium', 3, 1, 0, 10), ('unavailable', 3, 1, 9999, 99),
                ('other_rod', 3, 2, 900, 0), ('leadcore_a', 57, 0, 50, 0),
                ('leadcore_b', 57, 0, 100, 0), ('not_tackle', 26, 1, 9999, 99),
                ('light', 3, 1, 30, 0), ('ultralight', 3, 1, 25, 0),
            ]
            for numeric, (item, category, subtype, silver, gold) in enumerate(entries):
                stiffness = {'light': 2, 'ultralight': 1}.get(item, 0)
                db.execute('INSERT INTO item_def VALUES(?,?,?,?,?,?)',
                           (numeric, item, category, '', '', json.dumps({'fopbhlmkcpe': subtype, ROD_STIFFNESS: stiffness})))
                db.execute('INSERT INTO item_catalog VALUES(?,?,?,?,?)', (item, item, '', '', numeric))
                db.execute('INSERT INTO item_price VALUES(?,?,?,?)', (item, silver, gold, 10))
            available = {e[0] for e in entries} - {'unavailable'}
            selected = select_templates(db, available)
            self.assertEqual([t['item_id'] for t in selected], ['premium', 'ultralight', 'light', 'other_rod', 'leadcore_b'])
            # An actual shelf price takes precedence over the global price.
            db.execute('INSERT INTO shop_item VALUES(?,?,?,?,?)', ('fishstore', 'cheap', 1200, 12, 10))
            self.assertEqual(select_templates(db, available)[0]['item_id'], 'cheap')


@unittest.skipUnless(os.getenv('RF4_CATALOG_CODEC'), 'set RF4_CATALOG_CODEC for full catalog verification')
class GeneratedCatalogTest(unittest.TestCase):
    def test_reproducibility_original_data_and_wire_references(self):
        repo = Path(__file__).resolve().parents[1]
        codec = Path(os.environ['RF4_CATALOG_CODEC']).resolve()
        with tempfile.TemporaryDirectory(prefix='rf4-catalog-test-') as directory:
            directory = Path(directory)
            base = directory / 'base'
            previous = directory / 'previous'
            paths = ['server_data/static.sqlite3', 'internal/wiregen/testdata/wire_spec.json',
                     'internal/store/assets/shop_kind_defs.json',
                     'internal/gameserver/assets/reel_strength.json',
                     'internal/gameserver/assets/config_wire/index.json']
            paths += [f'internal/gameserver/assets/config_wire/type_{i}.bin' for i in (1, 2)]
            for source, ref, assets in (
                (base, 'ec58447', paths),
                (previous, '5e3c9c1', ['server_data/static.sqlite3', 'internal/gameserver/assets/custom_tackle.json']),
            ):
                for path in assets:
                    content = subprocess.run(['git', '-C', str(repo), 'show', ref + ':' + path],
                                             check=True, capture_output=True).stdout
                    dest = source / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(content)
            if release := os.getenv('RF4_PREVIOUS_CUSTOM_RELEASE'):
                previous = Path(release)
            before = {p: hashlib.sha256((base / p).read_bytes()).digest() for p in paths}
            first, second = directory / 'first', directory / 'second'
            products = generate(base, first, codec, previous)
            self.assertEqual(len(products), 217)
            self.assertEqual(collections.Counter(p['category'] for p in products),
                             {3: 55, 6: 22, 11: 4, 12: 125, 13: 5, 14: 1, 15: 4, 57: 1})
            braid = next(p for p in products if p['source'] == CUSTOM_BRAID_SOURCE)
            self.assertEqual((braid['category'], braid['subtype'], braid['length_m'], braid['diameter_mm'], braid['strength_kg']),
                             (11, 3, 3000, 0.14, 1000))
            rod_variants = {(p['subtype'], p['rod_stiffness']) for p in products if p['category'] == 3}
            self.assertTrue({(1, 1), (1, 2), (2, 1), (2, 2), (6, 4)} <= rod_variants)
            self.assertEqual(len(rod_variants), 55)
            reel_variants = {(p['subtype'], 'motor_power_kg' in p, p['spool_size'])
                             for p in products if p['category'] == 6}
            for subtype, electric, sizes in (
                (1, False, (1, 2, 3, 4, 5, 6, 7, 23, 24)),
                (2, False, (8,)),
                (3, False, (9, 10, 11, 12, 13, 21)),
                (4, False, (15, 16, 17, 18)),
                (4, True, (16, 18)),
            ):
                self.assertEqual({n for t, e, n in reel_variants if t == subtype and e == electric}, set(sizes))
            self.assertEqual(len(reel_variants), 22)
            generate(base, second, codec, previous)
            reels = read_json(first / 'reel_strength.json')['reels']
            for product in products:
                if product['category'] == 6:
                    self.assertEqual(product['strength_kg'], 4000)
                    self.assertEqual(product['friction_drag_kg'], 1000)
                    self.assertEqual(reels[product['item_id']]['root_spec'], 4000)
                    self.assertEqual(reels[product['item_id']]['base_drag'], 1000)
                    electric = product['lock_rule'] == 'electric_multiplier'
                    self.assertEqual(reels[product['item_id']]['lock_at_root_spec'], not electric)
                    self.assertEqual(product.get('motor_power_kg'), 900 if electric else None)
                else:
                    self.assertEqual(product['strength_kg'], 1000)
            for path in first.rglob('*'):
                if path.is_file():
                    relative = path.relative_to(first)
                    self.assertEqual(path.read_bytes(), (second / relative).read_bytes(), str(relative))
            for path, digest in before.items():
                self.assertEqual(hashlib.sha256((base / path).read_bytes()).digest(), digest, path)
            with self.assertRaisesRegex(ValueError, 'new directory'):
                generate(base, first, codec)

            with closing(sqlite3.connect(first / 'static.sqlite3')) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                _, previous_ids = previous_catalog(previous)
                installed = dict(db.execute('SELECT item_id,numeric_id FROM item_def'))
                self.assertEqual({item: installed.get(item) for item in previous_ids}, previous_ids)
                db.execute('ATTACH DATABASE ? AS original', (str(base / 'server_data/static.sqlite3'),))
                hooks = [p for p in products if p['category'] == 12]
                stock_hook_sizes = db.execute('''
                    SELECT DISTINCT json_extract(attrs_json, '$.fopbhlmkcpe'), json_extract(attrs_json, ?)
                    FROM original.item_def WHERE category = 12 AND item_id IN (
                        SELECT item_id FROM original.item_price WHERE silver > 0 OR gold > 0
                        UNION SELECT item_id FROM original.shop_item WHERE silver > 0 OR gold > 0
                    )
                ''', (f'$.{HOOK_SIZE}',)).fetchall()
                self.assertCountEqual([(p['subtype'], p['hook_size']) for p in hooks], stock_hook_sizes)
                tables = db.execute("SELECT name FROM original.sqlite_master WHERE type='table'").fetchall()
                changed = {'item_def', 'item_catalog', 'item_price', 'shop_item'}
                for (table,) in tables:
                    self.assertRegex(table, r'^[A-Za-z0-9_]+$')
                    exceptions = f" WHERE item_id <> '{NEREIS}'" if table == 'item_def' else ''
                    self.assertEqual(db.execute(f'SELECT * FROM original.{table}{exceptions} EXCEPT SELECT * FROM main.{table}').fetchall(), [], table)
                    if table not in changed:
                        self.assertEqual(db.execute(f'SELECT * FROM main.{table} EXCEPT SELECT * FROM original.{table}').fetchall(), [], table)
                for product in products:
                    self.assertTrue(product['name'].endswith('\u5b9a\u5236'))
                    if product['category'] in (13, 57):
                        self.assertEqual(product['length_m'], 0.1)
                        self.assertIn('10厘米', product['name'])
                    if product['category'] == 57:
                        attrs, = db.execute('SELECT attrs_json FROM item_def WHERE item_id=?',
                                            (product['item_id'],)).fetchone()
                        self.assertEqual(json.loads(attrs)[LINE_LENGTH], 0.1)
                    row = db.execute('SELECT silver,gold,stock FROM shop_item WHERE store_id=? AND item_id=?',
                                     ('fishstore_010', product['item_id'])).fetchone()
                    self.assertEqual(row, (product['silver'], product['gold'], 1000))
                inherited = db.execute("SELECT item_id,silver,gold,stock FROM original.shop_item WHERE store_id='fishing_store_01'").fetchall()
                self.assertGreater(len(inherited), 8000)
                for row in inherited:
                    self.assertEqual(db.execute("SELECT item_id,silver,gold,stock FROM shop_item WHERE store_id='fishstore_010' AND item_id=?",
                                                (row[0],)).fetchone(), row)

                spec = read_json(base / 'internal/wiregen/testdata/wire_spec.json')['classes']
                def fields(node):
                    return {f['name']: node['Fields'][f['idx']] for f in spec[node['Class']]['fields']}

                index = read_json(first / 'config_wire/index.json')
                for typ in (1, 2):
                    decoded = []
                    for folder in (base / 'internal/gameserver/assets/config_wire', first / 'config_wire'):
                        blob = (folder / f'type_{typ}.bin').read_bytes()
                        raw, _, _ = decode_blob(blob)
                        raw_path, json_path = directory / 'wire.raw', directory / 'wire.json'
                        raw_path.write_bytes(raw)
                        subprocess.run([str(codec), 'decode', str(raw_path), str(json_path)], check=True)
                        decoded.append(read_json(json_path)['Root']['Items'])
                    original, updated = decoded
                    if typ == 1:
                        numeric, new_attrs = db.execute(
                            'SELECT numeric_id,attrs_json FROM item_def WHERE item_id=?', (NEREIS,),
                        ).fetchone()
                        old_attrs, = db.execute(
                            'SELECT attrs_json FROM original.item_def WHERE item_id=?', (NEREIS,),
                        ).fetchone()
                        expected = json.loads(old_attrs)
                        expected[BAIT_MAX_HOOK_SIZE] = MAX_HOOK_SIZE
                        self.assertEqual(json.loads(new_attrs), expected)
                        self.assertEqual(fields(updated[numeric])[BAIT_MAX_HOOK_SIZE]['Num'], MAX_HOOK_SIZE)
                        fields(original[numeric])[BAIT_MAX_HOOK_SIZE]['Num'] = MAX_HOOK_SIZE
                    self.assertEqual(updated[:len(original)], original, f'type {typ} original entries')
                    digest = hashlib.sha1(blob).hexdigest()
                    self.assertEqual(index['versions'][typ - 1], digest)
                    self.assertEqual(index['types'][str(typ)], {'sha1': digest, 'bytes': len(blob)})
                    if typ == 2:
                        added = {v['Fields'][0]['Str']: v for v in updated[len(original):]}
                        self.assertEqual(set(added), {p['item_id'] for p in products})
                        offered = {v['Fields'][0]['Str'] for v in original}
                        for product in products:
                            if product['source'] not in offered:
                                offer = added[product['item_id']]
                                self.assertEqual(offer['Class'], 'jifndkppcjg')
                                self.assertEqual(offer['Fields'][3]['Num'], product['gold'])
                        continue
                    numbers = [fields(v).get('iofbjlaadfg', {}).get('Num') for v in updated]
                    numbers = [n for n in numbers if n is not None]
                    self.assertEqual(len(numbers), len(set(numbers)))

                    def check(node):
                        if not node or node['Kind'] != 'obj':
                            return
                        f = fields(node)
                        if 'nhjofmmmngl' in f:
                            item = f['nhjofmmmngl']['Str']
                            row = db.execute('SELECT numeric_id FROM item_def WHERE item_id=?', (item,)).fetchone()
                            self.assertIsNotNone(row, item)
                            if f['iofbjlaadfg']['Num']:
                                self.assertEqual(row[0], f['iofbjlaadfg']['Num'], item)
                        for attr in ('kngaaefkpka', 'omghfmdfjpc'):
                            if attr in f:
                                self.assertEqual(f[attr]['Num'], BITS)
                        for field in node['Fields']:
                            check(field.get('Val'))

                    for node in updated[len(original):]:
                        check(node)
                    for hook in hooks:
                        wire = fields(updated[hook['numeric_id']])
                        attrs, = db.execute('SELECT attrs_json FROM item_def WHERE item_id=?',
                                            (hook['item_id'],)).fetchone()
                        attrs = json.loads(attrs)
                        for field, expected in (('fopbhlmkcpe', hook['subtype']), (HOOK_SIZE, hook['hook_size']),
                                                ('kngaaefkpka', BITS)):
                            self.assertEqual(wire[field]['Num'], expected, hook['item_id'])
                            self.assertEqual(attrs[field], expected, hook['item_id'])
                    line = fields(updated[braid['numeric_id']])
                    diameter_bits = struct.unpack('<I', struct.pack('<f', 0.14))[0]
                    self.assertEqual(line[LINE_LENGTH]['Num'], 3000)
                    self.assertEqual(line[LINE_DIAMETER]['Num'], diameter_bits)
                    braid_attrs = json.loads(db.execute('SELECT attrs_json FROM item_def WHERE item_id=?',
                                                       (braid['item_id'],)).fetchone()[0])
                    self.assertEqual(braid_attrs[LINE_LENGTH], 3000)
                    self.assertEqual(braid_attrs[LINE_DIAMETER], diameter_bits)
                    for product in (p for p in products if p['category'] == 13):
                        attrs, = db.execute('SELECT attrs_json FROM item_def WHERE item_id=?',
                                            (product['item_id'],)).fetchone()
                        bits = fields(updated[product['numeric_id']])[LEADER_LENGTH]['Num']
                        self.assertEqual(bits, json.loads(attrs)[LEADER_LENGTH])
                        self.assertEqual(bits, struct.unpack('<I', struct.pack('<f', 10))[0])
                    for product in (p for p in products if 'motor_power_kg' in p):
                        motor = fields(updated[product['numeric_id']])[MOTOR_SLOT]['Val']
                        bits = fields(motor)[MOTOR_POWER]['Num']
                        self.assertEqual(bits, struct.unpack('<I', struct.pack('<f', 900))[0])
                        attrs, = db.execute('SELECT attrs_json FROM item_def WHERE item_id=?',
                                            (product['item_id'],)).fetchone()
                        self.assertEqual(json.loads(attrs)[MOTOR_SLOT][MOTOR_POWER], bits)
                    for product in (p for p in products if p['category'] == 6):
                        reel = fields(updated[product['numeric_id']])
                        self.assertEqual(reel[SPOOL_SIZE]['Num'], product['spool_size'])
                        self.assertEqual(fields(reel[SPOOL_SLOT]['Val'])[SPOOL_SIZE]['Num'], product['spool_size'])


if __name__ == '__main__':
    unittest.main()

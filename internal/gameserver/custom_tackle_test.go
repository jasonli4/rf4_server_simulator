package gameserver

import (
	"context"
	"encoding/json"
	"math"
	"os"
	"strings"
	"testing"

	"rf4server/internal/logging"
	"rf4server/internal/store"
)

func TestCustomTackleCatalogAndPhysicalInstances(t *testing.T) {
	var products []struct {
		Source   string
		ItemID   string `json:"item_id"`
		Category int64
		Subtype  int64
		Name     string
	}
	raw, err := os.ReadFile("assets/custom_tackle.json")
	if err != nil {
		t.Fatal(err)
	}
	if err = json.Unmarshal(raw, &products); err != nil {
		t.Fatal(err)
	}
	if len(products) != 35 {
		t.Fatalf("products=%d want 35", len(products))
	}
	srv, db := newStaticRigTestServer(t)
	ctx := context.Background()
	const uid = int64(1000001)
	if _, err := db.EnsureProfile(ctx, uid); err != nil {
		t.Fatal(err)
	}
	if err := db.UpdateBalance(ctx, uid, 1_000_000_000, 1_000_000_000, 0); err != nil {
		t.Fatal(err)
	}
	for _, p := range products {
		t.Run(p.ItemID, func(t *testing.T) {
			shortLeader := p.Category == gearCatLeader && (p.Subtype == 4 || p.Subtype == 5)
			wantName := p.ItemID
			if shortLeader {
				wantName = strings.Replace(p.ItemID, " 2m ", " 0.1m ", 1)
			}
			if !strings.HasSuffix(p.Name, "\u5b9a\u5236") || p.Name != wantName {
				t.Fatalf("custom display name %q / %q", p.Name, p.ItemID)
			}
			base, e := db.GetItemDefByItemID(ctx, p.Source)
			if e != nil {
				t.Fatal(e)
			}
			def, e := db.GetItemDefByItemID(ctx, p.ItemID)
			if e != nil {
				t.Fatal(e)
			}
			if base.NumericID == def.NumericID {
				t.Fatal("custom product overwrote original")
			}
			if shortLeader && (itemDefF32(def, gearAttrLength) != 10 || itemDefF32(base, gearAttrLength) != 200) {
				t.Fatalf("leader lengths (cm): custom=%g original=%g", itemDefF32(def, gearAttrLength), itemDefF32(base, gearAttrLength))
			}
			offer, e := db.ShopItemGet(ctx, "fishstore_010", p.ItemID)
			if e != nil || offer == nil {
				t.Fatalf("missing shelf: %v", e)
			}
			prepared, bundle, e := srv.prepareStoreGoods(ctx, 1000001, p.ItemID)
			if e != nil || bundle || len(prepared) != 1 {
				t.Fatalf("purchase materialization: %v bundle=%v count=%d", e, bundle, len(prepared))
			}
			before, err := db.EnsureProfile(ctx, uid)
			if err != nil {
				t.Fatal(err)
			}
			gold := offer.Silver <= 0
			row := buyReturnTestItem(t, srv, uid, "fishstore_010", p.ItemID, gold)
			after, err := db.EnsureProfile(ctx, uid)
			if err != nil {
				t.Fatal(err)
			}
			if gold {
				if before.Gold-after.Gold != offer.Gold || before.Silver != after.Silver {
					t.Fatal("incorrect gold purchase debit")
				}
			} else if before.Silver-after.Silver != offer.Silver || before.Gold != after.Gold {
				t.Fatal("incorrect silver purchase debit")
			}
			fields, e := FieldsFromJSON(row.FieldsJSON)
			if e != nil {
				t.Fatal(e)
			}
			if p.Category == 6 {
				if got := reelRootStrengthForTest(t, fields, row.WireClass); math.Abs(got-4000) > 0.01 {
					t.Fatalf("reel root=%g", got)
				}
				if got := reelDragMaxKg(def); math.Abs(got-1000) > 0.01 {
					t.Fatalf("reel drag=%g", got)
				}
				perf, err := srv.syncReelPerformance(ctx, row)
				if err != nil {
					t.Fatal(err)
				}
				if math.Abs(perf.LockedDragKg-4000) > .01 || math.Abs(perf.BaseDragKg-1000) > .01 {
					t.Fatalf("effective locked=%g friction=%g", perf.LockedDragKg, perf.BaseDragKg)
				}
				// Existing purchases may still carry the previous 1000 kg root.
				setWireFloat(fields, row.WireClass, fieldIdxByCS(row.WireClass, csStrength), 1000)
				if !srv.canonicalizeReelStrength(ctx, row, fields) {
					t.Fatal("old purchased reel was not refreshed")
				}
				if got := reelRootStrengthForTest(t, fields, row.WireClass); math.Abs(got-4000) > .01 {
					t.Fatalf("refreshed existing reel strength=%g", got)
				}
				washer, washerDef := snapshotPart(t, srv, fields, reelPartCatWasher)
				if washer == nil || washerDef == nil {
					t.Fatal("missing custom friction washer")
				}
				setWireFloat(washer.Fields, washer.Class, fieldIdxByCS(washer.Class, csDurability), .5)
				if _, present, idx := frictionWasherDrag(washer); present {
					setWireFloat(washer.Fields, washer.Class, idx, 500)
				}
				if err := db.UpdateItemFields(ctx, row.GUID, snapshotJSON(t, fields), row.Qty, row.Durability, row.Workmanship, row.RigGUID); err != nil {
					t.Fatal(err)
				}
				repair := &Ctx{Sess: newProbeSess(srv), Main: 21, Sub: 3,
					Tree: snapshotWorkshopRequestPart(row.GUID, uint32(reelPartCatWasher), washerDef.ItemID, 0), Log: logging.Discard()}
				if body, ok := hWorkshopOrder(repair); !ok || len(body) == 0 {
					t.Fatal("custom washer repair failed")
				}
				fresh := mustItem(t, db, row.GUID)
				freshFields := snapshotFields(t, fresh.FieldsJSON)
				repairedWasher, repairedDef := snapshotPart(t, srv, freshFields, reelPartCatWasher)
				if repairedDef.ItemID != washerDef.ItemID || snapshotFloat(repairedWasher.Fields, repairedWasher.Class, csDurability) != 1 {
					t.Fatal("repair did not preserve custom part and restore durability")
				}
				if drag, present, _ := frictionWasherDrag(repairedWasher); !present || math.Abs(drag-1000) > .01 {
					t.Fatalf("repaired custom washer drag=%g", drag)
				}
				if got := reelRootStrengthForTest(t, freshFields, fresh.WireClass); math.Abs(got-4000) > .01 {
					t.Fatalf("repaired reel strength=%g", got)
				}
				bearing, _, _, ok := srv.selectedReelPart(ctx, freshFields, reelPartCatBearing)
				if !ok || !setReelChildDurability(bearing, .5) {
					t.Fatal("could not wear custom reel bearing")
				}
				if err := db.UpdateItemFields(ctx, fresh.GUID, snapshotJSON(t, freshFields), fresh.Qty, fresh.Durability, fresh.Workmanship, fresh.RigGUID); err != nil {
					t.Fatal(err)
				}
				worn := mustItem(t, db, fresh.GUID)
				if got := srv.reelLockedDragFromRow(ctx, worn); math.Abs(got-2000) > .01 {
					t.Fatalf("half-worn bearing locked strength=%g", got)
				}
				worn.Durability = 0
				if got := srv.reelLockedDragFromRow(ctx, worn); got != 0 {
					t.Fatalf("broken custom reel retained locked strength=%g", got)
				}
			} else {
				got := itemDefF32(def, gearAttrMaxLoad)
				if p.Category == 13 {
					got = leaderStrengthKg(def)
				}
				if math.Abs(got-1000) > 0.01 {
					t.Fatalf("strength=%g", got)
				}
				idx := fieldIdxByCS(row.WireClass, csStrength)
				if idx >= 0 {
					got = reelRootStrengthForTest(t, fields, row.WireClass)
					if math.Abs(got-1000) > 0.01 {
						t.Fatalf("instance strength=%g", got)
					}
				}
			}
		})
	}
}

func TestCustomTacklePreservesFishstoreOriginalShelf(t *testing.T) {
	_, db := newStaticRigTestServer(t)
	ctx := t.Context()
	shelf, err := db.ShopItems(ctx, "fishstore_010")
	if err != nil {
		t.Fatal(err)
	}
	type price struct{ silver, gold, stock int64 }
	actual := make(map[string]price, len(shelf))
	for _, p := range shelf {
		actual[p.ItemID] = price{p.Silver, p.Gold, p.Stock}
	}
	rows, err := db.SQL.QueryContext(ctx, "SELECT item_id,silver,gold,stock FROM shop_item WHERE store_id='fishing_store_01'")
	if err != nil {
		t.Fatal(err)
	}
	defer rows.Close()
	count := 0
	for rows.Next() {
		var item string
		var p price
		if err := rows.Scan(&item, &p.silver, &p.gold, &p.stock); err != nil {
			t.Fatal(err)
		}
		if got, ok := actual[item]; !ok || got != p {
			t.Fatalf("original shelf changed: %s got=%+v want=%+v", item, got, p)
		}
		count++
	}
	if err := rows.Err(); err != nil {
		t.Fatal(err)
	}
	if count < 8000 {
		t.Fatalf("original shelf witness unexpectedly small: %d", count)
	}
}

func TestCustomTackleAssemblyAndReassembly(t *testing.T) {
	srv, db := newStaticRigTestServer(t)
	ctx := t.Context()
	const uid = int64(1000001)
	create := func(id string) *store.Item {
		t.Helper()
		it, err := srv.CreateItem(ctx, uid, id+" \u5b9a\u5236", "backpack", 1)
		if err != nil {
			t.Fatal(err)
		}
		return it
	}
	rod := create("Royal FM130XXH")
	if !srv.rigSetType(ctx, uid, rod.GUID, 12) {
		t.Fatal("custom feeder does not accept bottom rig")
	}
	reel := create("Furia 30000")
	line := create("HiPower Nylon 170LB ORNG Nm 1200m")
	hook := create("Rage Series S4 S3/0")
	leader := create("Carbon Leader 12")
	sess := newProbeSess(srv)
	for _, item := range []*store.Item{reel, line, leader, hook} {
		runRodSet(t, srv, sess, rod.GUID, item.GUID, 0)
	}
	root := mustItem(t, db, rod.GUID)
	if rigStoredGUID(t, root, csLine) == "" || rigStoredGUID(t, root, csReel) != reel.GUID {
		t.Fatal("custom line/reel missing from persisted rod")
	}
	components := rigCompsOf(rigStoredF5(t, root))
	for _, category := range []int64{catLead, catHook} {
		comp, ok := components[category]
		if !ok || comp.GUID == "" {
			t.Fatalf("custom rig component %d missing", category)
		}
		item := mustItem(t, db, comp.GUID)
		if !strings.HasSuffix(item.ItemID, "\u5b9a\u5236") {
			t.Fatalf("custom part replaced with original: %s", item.ItemID)
		}
	}
	runRodRemove(t, srv, sess, rod.GUID, 6, reel.GUID, 0)
	assertBackpackRow(t, db, reel.GUID, rod.GUID)
	runRodSet(t, srv, sess, rod.GUID, reel.GUID, 0)
	fresh := mustItem(t, db, reel.GUID)
	if fresh.ItemID != reel.ItemID || fresh.RigGUID != rod.GUID {
		t.Fatal("custom reel identity or parent lost after reassembly")
	}
	if got := reelRootStrengthForTest(t, snapshotFields(t, fresh.FieldsJSON), fresh.WireClass); math.Abs(got-4000) > .01 {
		t.Fatalf("reassembled reel strength=%g", got)
	}
	// The mixed rig still wears its ordinary components at catch settlement.
	ordinaryRod, err := srv.CreateItem(ctx, uid, "feeder_10125_FD360", "backpack", 1)
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		rod         *store.Item
		wantRodWear bool
	}{{rod, false}, {ordinaryRod, true}} {
		wear, err := srv.prepareCatchWear(ctx, uid, tc.rod.GUID)
		if err != nil {
			t.Fatal(err)
		}
		rodWears := false
		for _, entry := range wear {
			rodWears = rodWears || entry.row.GUID == tc.rod.GUID
			if wearProtectedTackle[entry.row.ItemID] {
				t.Fatalf("catch settlement wears custom item %s", entry.row.ItemID)
			}
		}
		if rodWears != tc.wantRodWear {
			t.Fatalf("unexpected rod wear for %s: %v", tc.rod.ItemID, rodWears)
		}
	}
	w := fightReelWear{rodGUID: rod.GUID, reelGUID: reel.GUID, StressSecs: 100, SlipWear: .2}
	srv.applyFightReelWear(ctx, uid, w, "14/8", true)
	if after := mustItem(t, db, reel.GUID); after.Durability != fresh.Durability || after.FieldsJSON != fresh.FieldsJSON {
		t.Fatal("custom reel changed during fight wear")
	}
}

func TestCustomTackleMotorUpgradeAndWearRestoration(t *testing.T) {
	srv, db := newStaticRigTestServer(t)
	ctx := t.Context()
	const uid = int64(1000001)
	create := func(id string) *store.Item {
		t.Helper()
		row, err := srv.CreateItem(ctx, uid, id, "backpack", 1)
		if err != nil {
			t.Fatal(err)
		}
		return row
	}
	custom := create("Electro Raptor 40 Amethyst \u5b9a\u5236")
	original := create("elcon_6003")
	fields := snapshotFields(t, custom.FieldsJSON)
	stockFields := snapshotFields(t, original.FieldsJSON)
	slot := fieldIdxByCS(custom.WireClass, "dfjpnambjcj")
	checkPower := func(row *store.Item, want float64) {
		t.Helper()
		motor := snapshotFields(t, row.FieldsJSON)[slot].Val
		def := srv.reelPartDef(ctx, motor)
		if motor.Class != "kbpmmclfipg" || motor.TypeID != 1470 || def == nil {
			t.Fatal("invalid motor instance")
		}
		if got, _ := wireFloatAt(motor, "npnlhobgfen"); got != want || itemDefF32(def, electricMotorPowerAttr) != want {
			t.Fatalf("motor power instance=%g definition=%g, want %g", got, itemDefF32(def, electricMotorPowerAttr), want)
		}
	}
	checkPower(custom, 500)
	checkPower(original, 47)
	// Simulate an existing purchase from before the custom motor was added.
	oldMotor := fields[slot].Val
	motorGUID := oldMotor.Fields[fieldIdxByCS(oldMotor.Class, csGUID)].Hex
	newMotor := stockFields[slot].Val
	newMotor.Fields[fieldIdxByCS(newMotor.Class, csGUID)].Hex = motorGUID
	fields[slot].Val = newMotor
	washer, _ := snapshotPart(t, srv, fields, reelPartCatWasher)
	setReelChildDurability(washer, .5)
	_, _, drag := frictionWasherDrag(washer)
	setWireFloat(washer.Fields, washer.Class, drag, 500)
	if err := db.UpdateItemFields(ctx, custom.GUID, snapshotJSON(t, fields), custom.Qty, .7, custom.Workmanship, custom.RigGUID); err != nil {
		t.Fatal(err)
	}
	if err := srv.RepairItemPhysics(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := srv.RepairReelComponents(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := srv.RepairReelEnginePower(ctx); err != nil {
		t.Fatal(err)
	}
	fresh := mustItem(t, db, custom.GUID)
	checkPower(fresh, 500)
	fields = snapshotFields(t, fresh.FieldsJSON)
	if got := fields[slot].Val.Fields[fieldIdxByCS("kbpmmclfipg", csGUID)].Hex; got != motorGUID {
		t.Fatal("upgrade replaced motor instance identity")
	}
	if fresh.Durability != 1 || srv.reelBaseDragFromRow(ctx, fresh) != 1000 || srv.reelLockedDragFromRow(ctx, fresh) != 4000 {
		t.Fatal("startup did not restore custom reel's wear and ratings")
	}
	checkPower(mustItem(t, db, original.GUID), 47)
}

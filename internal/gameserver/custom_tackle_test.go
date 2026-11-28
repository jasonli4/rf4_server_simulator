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
		Source       string
		ItemID       string `json:"item_id"`
		NumericID    int64  `json:"numeric_id"`
		Category     int64
		Subtype      int64
		Name         string
		RodStiffness int64   `json:"rod_stiffness"`
		StrengthKg   float64 `json:"strength_kg"`
		LockRule     string  `json:"lock_rule"`
		SpoolSize    int64   `json:"spool_size"`
		HookSize     *int64  `json:"hook_size"`
	}
	raw, err := os.ReadFile("assets/custom_tackle.json")
	if err != nil {
		t.Fatal(err)
	}
	if err = json.Unmarshal(raw, &products); err != nil {
		t.Fatal(err)
	}
	if len(products) != 217 {
		t.Fatalf("products=%d want 217", len(products))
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
			if !strings.HasSuffix(p.Name, "\u5b9a\u5236") {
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
			if base.NumericID == def.NumericID || def.NumericID != p.NumericID {
				t.Fatal("custom and original definition IDs do not match the catalog")
			}
			switch p.Category {
			case catHook:
				if p.HookSize == nil || itemDefInt(def, gearAttrHookSize) != *p.HookSize ||
					itemDefInt(base, gearAttrHookSize) != *p.HookSize {
					t.Fatalf("custom hook size %d differs from stock size %d", itemDefInt(def, gearAttrHookSize), itemDefInt(base, gearAttrHookSize))
				}
			case gearCatLeader:
				if itemDefF32(def, gearAttrLength) != 10 || !strings.Contains(p.Name, "10厘米") {
					t.Fatalf("incorrect leader length or display name: %g %q", itemDefF32(def, gearAttrLength), p.Name)
				}
			case gearCatLeadcore:
				if itemDefNumericScalar(def, gearAttrLineLen) != .1 || !strings.Contains(p.Name, "铅芯线 10厘米") {
					t.Fatalf("incorrect leadcore length or display name: %g %q", itemDefNumericScalar(def, gearAttrLineLen), p.Name)
				}
				if got, want := rigComponentCastWeight(gearCatLeadcore, def, 1), leaderMassG(def, 0); got != want || got <= 0 {
					t.Fatalf("leadcore cast weight=%g want %g", got, want)
				}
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
			if p.Source == "braid_15118" {
				if p.Category != gearCatLine || p.Subtype != 3 || lineLengthM(def) != 3000 ||
					math.Abs(lineDiameterMM(def)-0.14) > 1e-6 || srv.itemLength(ctx, row) != 3000 {
					t.Fatalf("custom braid definition or purchased length mismatch: length=%d diameter=%g remaining=%d",
						lineLengthM(def), lineDiameterMM(def), srv.itemLength(ctx, row))
				}
				if lineLengthM(base) != 350 {
					t.Fatalf("source braid length changed to %d", lineLengthM(base))
				}
			}
			if p.Category == gearCatRod {
				if got := int64(itemDefInt(def, gearAttrRodStiffness)); got != p.RodStiffness {
					t.Fatalf("rod stiffness=%d want %d", got, p.RodStiffness)
				}
				_, power, maxTest := srv.qualificationRod(ctx, row.GUID)
				event := qualificationEvent{RodPower: power, RodTestMax: maxTest}
				if p.RodStiffness == 1 && (power != "UL" || !qUltralight()(event)) ||
					p.RodStiffness == 2 && (power != "L" || !qLight()(event)) {
					t.Fatalf("rod stiffness %d has qualification power %q", p.RodStiffness, power)
				}
			}
			if p.Category == 6 {
				reelType, spoolSize, _ := srv.castReelSpoolStats(ctx, row, "")
				_, spool, _, mounted := srv.selectedReelPart(ctx, fields, reelPartCatSpool)
				if reelType != p.Subtype || spoolSize != p.SpoolSize || !mounted ||
					itemDefInt(spool, castAttrSpoolSize) != p.SpoolSize {
					t.Fatalf("reel type %d and installed spool %d, want type %d and spool %d",
						reelType, spoolSize, p.Subtype, p.SpoolSize)
				}
				if got := reelRootStrengthForTest(t, fields, row.WireClass); math.Abs(got-p.StrengthKg) > 0.01 {
					t.Fatalf("reel root=%g", got)
				}
				if got := reelDragMaxKg(def); math.Abs(got-1000) > 0.01 {
					t.Fatalf("reel drag=%g", got)
				}
				perf, err := srv.syncReelPerformance(ctx, row)
				if err != nil {
					t.Fatal(err)
				}
				if math.Abs(perf.LockedDragKg-expectedCustomLock(t, srv, row, p.LockRule)) > .01 || math.Abs(perf.BaseDragKg-1000) > .01 {
					t.Fatalf("effective locked=%g friction=%g", perf.LockedDragKg, perf.BaseDragKg)
				}
				// Existing purchases may still carry the previous 1000 kg root.
				setWireFloat(fields, row.WireClass, fieldIdxByCS(row.WireClass, csStrength), 1000)
				if !srv.canonicalizeReelStrength(ctx, row, fields) {
					t.Fatal("old purchased reel was not refreshed")
				}
				if got := reelRootStrengthForTest(t, fields, row.WireClass); math.Abs(got-p.StrengthKg) > .01 {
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
				if got := reelRootStrengthForTest(t, freshFields, fresh.WireClass); math.Abs(got-p.StrengthKg) > .01 {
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
				if got := srv.reelLockedDragFromRow(ctx, worn); math.Abs(got-expectedCustomLock(t, srv, worn, p.LockRule)) > .01 {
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

func expectedCustomLock(t *testing.T, srv *Server, row *store.Item, rule string) float64 {
	t.Helper()
	ctx := t.Context()
	_, bearingQuality, bearingDurability := srv.reelPartStateFromRow(ctx, row, reelPartCatBearing)
	mechanical := 4000 * bearingDurability
	switch rule {
	case "root":
		return mechanical
	case "electric_multiplier":
		_, gearQuality, gearDurability := srv.reelPartStateFromRow(ctx, row, reelPartCatGear)
		motor, _, found := srv.reelMotorCapacityInFields(ctx, row, snapshotFields(t, row.FieldsJSON),
			reelBearingFactor(bearingQuality, bearingDurability), reelGearFactor(gearQuality, gearDurability))
		if !found || motor <= 0 || motor > 900 {
			t.Fatalf("invalid installed motor capacity %g", motor)
		}
		return srv.electricLockedMultiplier() * math.Min(mechanical, motor)
	default:
		t.Fatalf("unexpected lock rule %q for %s", rule, row.ItemID)
		return 0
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
	checkPower(custom, 900)
	checkPower(original, 47)
	previous := create(custom.ItemID)
	previousFields := snapshotFields(t, previous.FieldsJSON)
	previousMotor := previousFields[slot].Val
	setWireFloat(previousMotor.Fields, previousMotor.Class, fieldIdxByCS(previousMotor.Class, "npnlhobgfen"), 500)
	if err := db.UpdateItemFields(ctx, previous.GUID, snapshotJSON(t, previousFields), previous.Qty, previous.Durability, previous.Workmanship, previous.RigGUID); err != nil {
		t.Fatal(err)
	}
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
	checkPower(fresh, 900)
	checkPower(mustItem(t, db, previous.GUID), 900)
	fields = snapshotFields(t, fresh.FieldsJSON)
	if got := fields[slot].Val.Fields[fieldIdxByCS("kbpmmclfipg", csGUID)].Hex; got != motorGUID {
		t.Fatal("upgrade replaced motor instance identity")
	}
	if fresh.Durability != 1 || srv.reelBaseDragFromRow(ctx, fresh) != 1000 ||
		math.Abs(srv.reelLockedDragFromRow(ctx, fresh)-expectedCustomLock(t, srv, fresh, "electric_multiplier")) > .01 {
		t.Fatal("startup did not restore custom reel's wear and ratings")
	}
	checkPower(mustItem(t, db, original.GUID), 47)
}

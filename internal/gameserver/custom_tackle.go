package gameserver

import (
	"context"
	_ "embed"
	"encoding/json"

	"rf4server/internal/proto"
	"rf4server/internal/store"
)

//go:embed assets/custom_tackle.json
var customTackleCatalog []byte

var wearProtectedTackle, customTackleRodPower = func() (map[string]bool, map[string]string) {
	var products []struct {
		ItemID        string `json:"item_id"`
		WearProtected bool   `json:"wear_protected"`
		RodPower      string `json:"rod_power"`
	}
	if err := json.Unmarshal(customTackleCatalog, &products); err != nil {
		panic("invalid generated custom tackle catalog: " + err.Error())
	}
	ids := make(map[string]bool, len(products))
	rodPower := make(map[string]string)
	for _, product := range products {
		if product.WearProtected {
			ids[product.ItemID] = true
		}
		if product.RodPower != "" {
			rodPower[product.ItemID] = product.RodPower
		}
	}
	return ids, rodPower
}()

// restoreCustomTackleWear restores wear accumulated before protection was
// introduced. It runs in the existing startup repair, alongside the saved
// field updates. A broken item still requires repair or replacement.
func (s *Server) restoreCustomTackleWear(ctx context.Context, row *store.Item, fields []proto.Field) bool {
	if !wearProtectedTackle[row.ItemID] || row.Durability <= 0 {
		return false
	}
	changed := row.Durability != 1
	row.Durability = 1
	if row.WireClass != "cnolibojkao" && row.WireClass != "dgjinoebdop" {
		return changed
	}
	for _, field := range fields {
		part := field.Val
		def := s.reelPartDef(ctx, part)
		if def == nil || !fightWearPartCategories[def.Category] {
			continue
		}
		changed = setReelChildDurability(part, 1) || changed
		if def.Category == reelPartCatWasher {
			_, _, idx := frictionWasherDrag(part)
			changed = setWireFloat(part.Fields, part.Class, idx, itemDefF32(def, gearAttrDragMax)*row.Workmanship) || changed
		}
	}
	return changed
}

package admin

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"net/http"
	"sort"
	"strconv"
	"strings"
	"time"

	"rf4server/internal/gameserver"
	"rf4server/internal/store"
)

// baitPrefRow 一条鱼的饵料偏好摘要（管理后台只读展示 + 可编辑覆盖）。
type baitPrefRow struct {
	FishKey      string             `json:"fish_key"`
	NameZh       string             `json:"name_zh"`
	HasRule      bool               `json:"has_rule"`
	Allow        []string           `json:"allow"`       // 规则表"吃"列表
	Deny         []string           `json:"deny"`        // 规则表"不吃"列表
	BottomOh     []string           `json:"bottom_only"` // 底钓只吃
	Cond         string             `json:"condition"`
	Tier3        int                `json:"tier3"`     // tier3 饵数量
	Tier2        int                `json:"tier2"`     // tier2 饵数量
	Total        int                `json:"total"`     // 有证据的饵总数
	Baits        []baitPrefEvidence `json:"baits"`     // 证据最强的若干条
	Locs         []string           `json:"locs"`      // 出现水域（截断）
	InStrict     bool               `json:"in_strict"` // 严格模式下是否还能咬（规则命中或 tier>0）
	SpecificBait *baitPrefItem      `json:"specific_bait,omitempty"`

	// 鱼口画像（fish_ecology，与判鱼 G 层同表同源）：按类食性权重 + 水层 + 档位体重线。
	Diet   map[string]float64 `json:"diet,omitempty"` // worm/fish/boilie/plant/crustacean/lure
	LureOK bool               `json:"lure_ok"`        // lure≥0.30 过 G1 硬门
	Layer  [3]float64         `json:"layer"`          // min/pref/max（0水面~1水底）
	QualG  int64              `json:"qual_g"`         // 合格档体重（钩容量适配计算用）
	TrophG int64              `json:"trophy_g"`

	// 可编辑覆盖与轮换：source=override 表示该鱼已被后台规则覆盖。
	Source     string                   `json:"source"` // default | override
	Enabled    bool                     `json:"enabled"`
	Groups     [][]string               `json:"groups"`
	RotateSec  int64                    `json:"rotate_sec"`
	RotateMode string                   `json:"rotate_mode"`
	Rotation   gameserver.RotationState `json:"rotation"`
}

type baitPrefItem struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

type baitPrefEvidence struct {
	BaitID   string `json:"bait_id"`
	Tier     int    `json:"tier"`
	Evidence int    `json:"evidence"`
}

// handleBaitPrefs 鱼饵偏好总览：每条鱼一行，含规则表条目与饵效证据。
//
// 查询参数：
//
//	q     按 fish_key / 中文名模糊匹配
//	loc   只看某个水域出现过的鱼
//	limit 默认 400，最多 2000
func (s *Server) handleBaitPrefs(w http.ResponseWriter, r *http.Request) {
	q := strings.TrimSpace(r.URL.Query().Get("q"))
	loc := strings.TrimSpace(r.URL.Query().Get("loc"))
	limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	if limit <= 0 || limit > 2000 {
		limit = 400
	}
	like := "%" + q + "%"
	ctx := r.Context()
	value, _, err := s.db.TunableGet(ctx, gameserver.SpeciesSpecificBaitsKey)
	if err != nil && !errors.Is(err, sql.ErrNoRows) {
		httpError(w, 500, err.Error())
		return
	}
	specificEnabled := value == "1"

	// 1) 鱼清单 + 中文名（优先 wiki 名，退回 loc_fish.name_zh）
	rows, err := s.db.SQL.QueryContext(ctx, `
		WITH fish AS (
			SELECT fish_key, MAX(NULLIF(fish_zh,'')) AS name_zh
			FROM loc_wiki_fish WHERE (? = '' OR loc = ?) GROUP BY fish_key
			UNION ALL
			SELECT fish_key, NULL FROM species_weight
			WHERE ? AND ? = '' AND fish_key NOT IN (SELECT fish_key FROM loc_wiki_fish)
		), names AS (
			SELECT fish_key, COALESCE(name_zh, (
				SELECT MAX(NULLIF(l.name_zh,'')) FROM loc_fish l WHERE l.fish_key=fish.fish_key
			), fish_key) AS name_zh FROM fish
		)
		SELECT fish_key, name_zh FROM names
		WHERE (? = '' OR fish_key LIKE ? OR name_zh LIKE ?)
		ORDER BY fish_key LIMIT ?`, loc, loc, specificEnabled, loc, q, like, like, limit)
	if err != nil {
		httpError(w, 500, err.Error())
		return
	}
	type fishEntry struct{ key, name string }
	fish := make([]fishEntry, 0, 256)
	nameByKey := map[string]string{}
	for rows.Next() {
		var k, n string
		if err := rows.Scan(&k, &n); err != nil {
			rows.Close()
			httpError(w, 500, err.Error())
			return
		}
		fish = append(fish, fishEntry{k, n})
		nameByKey[k] = n
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		httpError(w, 500, err.Error())
		return
	}
	var specificBaitNames map[string]string
	if specificEnabled {
		specificBaitNames, err = s.loadSpecificBaitNames(ctx)
		if err != nil {
			httpError(w, 500, err.Error())
			return
		}
	}

	// 2) 饵效证据：一次性取全部，再在内存里按鱼聚合（3 万行，够快且只读）。
	evRows, err := s.db.SQL.QueryContext(r.Context(), `
		SELECT fish_key, bait_id, tier, evidence
		FROM companion_bait_fish
		ORDER BY fish_key, tier DESC, evidence DESC`)
	if err != nil {
		httpError(w, 500, err.Error())
		return
	}
	type agg struct {
		tier3, tier2, total int
		baits               []baitPrefEvidence
	}
	byFish := map[string]*agg{}
	for evRows.Next() {
		var fk, bait string
		var tier, ev int
		if err := evRows.Scan(&fk, &bait, &tier, &ev); err != nil {
			evRows.Close()
			httpError(w, 500, err.Error())
			return
		}
		a := byFish[fk]
		if a == nil {
			a = &agg{}
			byFish[fk] = a
		}
		a.total++
		switch tier {
		case 3:
			a.tier3++
		case 2:
			a.tier2++
		}
		if len(a.baits) < 8 {
			a.baits = append(a.baits, baitPrefEvidence{BaitID: bait, Tier: tier, Evidence: ev})
		}
	}
	evRows.Close()

	// 3) 水域归属（可选，用于筛选后的展示）
	locsByFish := map[string][]string{}
	if locRows, err := s.db.SQL.QueryContext(r.Context(),
		`SELECT fish_key, loc FROM loc_wiki_fish WHERE loc <> '' ORDER BY loc`); err == nil {
		for locRows.Next() {
			var fk, l string
			if locRows.Scan(&fk, &l) == nil {
				if len(locsByFish[fk]) < 6 {
					locsByFish[fk] = append(locsByFish[fk], l)
				}
			}
		}
		locRows.Close()
	}

	// 4) 后台覆盖：有覆盖时以覆盖为准，并把轮换状态一起带出去。
	overrides := map[string]store.FishBaitOverride{}
	if list, oerr := s.db.ListFishBaitOverrides(r.Context()); oerr == nil {
		for _, o := range list {
			overrides[o.FishZh] = o
		}
	}
	// 3.5) 鱼口画像：fish_ecology（判鱼 G 层同源）+ fish_grade_lines（档位体重）
	ecoByFish := map[string][2]any{}
	if ecoRows, eerr := s.db.SQL.QueryContext(r.Context(),
		`SELECT fish_key, diet_json, layer_min, layer_pref, layer_max FROM fish_ecology`); eerr == nil {
		for ecoRows.Next() {
			var fk, dj string
			var lmin, lpref, lmax float64
			if ecoRows.Scan(&fk, &dj, &lmin, &lpref, &lmax) == nil {
				ecoByFish[fk] = [2]any{dj, [3]float64{lmin, lpref, lmax}}
			}
		}
		ecoRows.Close()
	}
	gradeByFish := map[string][2]int64{}
	if gRows, gerr := s.db.SQL.QueryContext(r.Context(),
		`SELECT fish_key, qualified_g, trophy_g FROM fish_grade_lines`); gerr == nil {
		for gRows.Next() {
			var fk string
			var q, t int64
			if gRows.Scan(&fk, &q, &t) == nil {
				gradeByFish[fk] = [2]int64{q, t}
			}
		}
		gRows.Close()
	}

	now := time.Now()
	out := make([]baitPrefRow, 0, len(fish))
	for _, f := range fish {
		row := baitPrefRow{FishKey: f.key, NameZh: f.name, Locs: locsByFish[f.key], Source: "default"}
		if id := gameserver.SpecificBaitForSpecies(f.key); specificEnabled && id != "" {
			name := specificBaitNames[id]
			if name == "" {
				name = id
			}
			row.SpecificBait = &baitPrefItem{ID: id, Name: name}
		}
		if e, ok := ecoByFish[f.key]; ok {
			diet := map[string]float64{}
			_ = json.Unmarshal([]byte(e[0].(string)), &diet)
			row.Diet = diet
			row.Layer = e[1].([3]float64)
			row.LureOK = diet["lure"] >= 0.30
		}
		if g, ok := gradeByFish[f.key]; ok {
			row.QualG, row.TrophG = g[0], g[1]
		}
		if info, ok := gameserver.ExportedBaitRules(f.name); ok {
			row.HasRule = true
			row.Allow = info.Allow
			row.Deny = info.Deny
			row.BottomOh = info.BottomOnly
			row.Cond = info.Condition
		}
		if o, ok := overrides[f.name]; ok {
			row.Source, row.Enabled = "override", o.Enabled
			row.HasRule = true
			row.Allow, row.Deny = o.Allow, o.Deny
			row.BottomOh, row.Cond = o.BottomOnly, o.Condition
			row.Groups, row.RotateSec, row.RotateMode = o.Groups, o.RotateSec, o.RotateMode
			row.Rotation = rotationView(o, now)
		}
		if a := byFish[f.key]; a != nil {
			row.Tier3, row.Tier2, row.Total = a.tier3, a.tier2, a.total
			row.Baits = a.baits
		}
		// 严格模式判定：命中规则（有允许列表）或该鱼在证据表里有 >=1 条记录才会被放行。
		row.InStrict = row.HasRule || row.Total > 0
		out = append(out, row)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].FishKey < out[j].FishKey })

	writeJSON(w, map[string]any{
		"total":         len(out),
		"rule_count":    gameserver.ExportedBaitRuleCount(),
		"rows":          out,
		"fish_key_ok":   len(nameByKey),
		"rules_enabled": s.baitRulesEnabled(r.Context()),
		"now":           now.Unix(),
	})
}

func (s *Server) loadSpecificBaitNames(ctx context.Context) (map[string]string, error) {
	rows, err := s.db.SQL.QueryContext(ctx, `
		SELECT c.item_id, COALESCE(NULLIF(c.name_zh,''), NULLIF(c.name,''), c.item_id)
		FROM item_catalog c JOIN item_def d ON c.item_id=d.item_id WHERE d.category IN (17,27)`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	names := make(map[string]string)
	for rows.Next() {
		var id, name string
		if err := rows.Scan(&id, &name); err != nil {
			return nil, err
		}
		names[id] = name
	}
	return names, rows.Err()
}

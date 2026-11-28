# Solvpilk 1000 姥鲨专属鱼口

Status: in-progress

## Problem Statement

Solvpilk 1000 (`pilkerlures_21165`) 的实钓数据和偏好可让斑点月鱼等鱼种咬钩。用户要求使用这款拟饵时，只有姥鲨 (`cetorhinus_m`) 能自然咬钩。

## Solution

将商品 ID 与允许鱼种写入专属鱼口配置，由自然判鱼和天气等待逻辑共用。使用 Solvpilk 1000 的钩位只从现有姥鲨候选中判鱼；本轮没有合格姥鲨时保持空口。

## User Stories

- 在海图 75 或 80 号区域使用 Solvpilk 1000 可钓姥鲨。
- 装有 Solvpilk 1000 的钩位不会因实钓证据、概率兜底或其他偏好出杂鱼。
- 其他款 Solvpilk 和姥鲨原有的可用饵继续按既有规则判鱼。

## Implementation Decisions

- 商品通过静态 `item_catalog` 的物品 ID 确认，按 ID 精确匹配，不按系列名匹配。
- 在地图、后台鱼种覆盖产生候选后执行专属过滤，并覆盖普通鱼池兜底；前置区域、天气、重量、装备等条件继续参与判定。保留管理员指定鱼的既有语义。
- 内置偏好给姥鲨添加 Solvpilk 1000 并保留海图 75/80 的前置条件。当前本地服已有等效的姥鲨偏好覆盖。

## Testing Decisions

- 使用实际静态名册检验 75/80 号海图可出姥鲨，淡水与未知地点无鱼，偏好开关开关两种情况均无杂鱼，Solvpilk 750 不被限制。
- 执行 `go test ./...`、`go vet ./...`、`go build ./...`。

## Out of Scope

- 修改其他拟饵、鲨鱼重量、出鱼概率或钓具属性。
- 更改存档及已经中钩的鱼。

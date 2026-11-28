# 纸地图瞬移

Status: in-progress

挪威海原船只路径已有实机验证。岸上和内陆船只路径已通过指令测试，待游戏内验收。

## Problem Statement

本地定制客户端只有挪威海船只能从纸地图瞬移。玩家需要在其他水域以及徒步时通过同一个入口移动。

## Solution

在当前水域按 M 打开纸地图，右键有效落点并选择「瞬移」。岸上角色可以到达可站立的地面或栈桥。挪威海船只沿用海面检测，内陆船只使用水体触发层和船底净空检测。

## User Stories

- 徒步时可以从当前水域的纸地图瞬移到可站立的位置。
- 驾驶挪威海或支持的内陆船只时可以瞬移到有效水域，角色随船移动。
- 缩放和拖动纸地图后选中同一个点位，仍到达同一目的地。

## Implementation Decisions

- 以本机的原版 4.0.25034 构建独立客户端。构建器校验源文件哈希、Unity 接口签名和各插入点指令。启动器的游戏路径指向独立客户端的 `rf4_x64.exe`。
- 沿用纸地图悬停的连续坐标和当前场景原点。移动前检查地表坡度、水面和净空。固定物理更新复查落点、场景和玩家或船只身份，再消费一次请求。
- 徒步切换角色根 Transform 的位置时暂停角色碰撞体，设置位置后恢复碰撞并清空原先的竖直速度。船只沿用刚体位置、线速度和角速度更新，推进、最高速度和 G 键熄火由原逻辑处理。
- 现有磨砂菜单可选。组件不可用时使用系统菜单。

## Testing Decisions

- `python -m unittest discover -s tools -p test_patch_norway_map.py -v` 覆盖海船、内陆船和岸上三条路径，以及地面、水深、障碍、换图、取消和菜单回退。
- 构建时校验 4 个插入点的原始字节。实机验收覆盖挪威海船只、挪威海岸上和内陆水域。

## Out of Scope

- 跨地图传送和缺少纸地图的场景。

## Further Notes

在本地独立游戏文件夹准备好 4.0.25034 客户端后，从仓库根目录生成补丁。输出文件必须是新文件。

```powershell
python -m pip install pefile keystone-engine==0.9.2
python tools/patch_norway_map.py "D:/Steam/RussianFishing4/GameAssembly.dll" "./GameAssembly.local.dll"
```

把输出作为独立游戏文件夹的 `GameAssembly.dll`，在控制中心选择该目录中的 `rf4_x64.exe`。该文件夹沿用同版本客户端的运行文件和 `rf4_x64_Data`。若使用磨砂菜单，把从 `tools/norway_map_glass.c` 构建的 `rf4-map-glass.dll` 放在同一目录。

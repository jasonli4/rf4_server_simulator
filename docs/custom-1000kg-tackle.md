# 1000 kg 定制钓具（客户端待验证）

以 v0.1.10 为基础新增 35 款商品，保留原版商品。后台选择白河钓鱼站 `fishstore_010`，搜索“定制”即可定位新品。该店原有的 8,269 条基础货架记录保留。其他店可能通过原项目的品类/品牌补齐规则显示对应定制款。

| 类别 | 数量 |
|---|---:|
| 鱼竿：路亚、枪柄、手竿、博洛尼亚、比赛、轻型底竿、飞德、鲤鱼、抽动、打窝、标记、铁板、船竿 | 13 |
| 卷轴：纺车、低轮廓水滴、鼓式、电动 | 4 |
| 鱼线：尼龙、碳素、编织 | 3 |
| 钓钩：现有销售目录的 9 种子类型 | 9 |
| 引线：普通、鲤鱼、铰链、海子线、震子线 | 5 |
| 铅芯线 | 1 |

仅使用客户端定义和销售目录都存在的原型；销售目录里没有的插节手竿、飞钓竿和飞钓轮未新增。完整原型及新商品清单见 [custom_tackle.json](../internal/gameserver/assets/custom_tackle.json)。

## 原型、命名与属性

每类先比较金币价格，再比较银币价格；相同价格按原 ID 排序。无金币报价的类型按银币选择。价格取静态价格表和店内价格的最大记录，新品沿用此价格，初始库存 1000，后台可自行修改。

例如 `Ultima S-M100HH` → `Ultima S-M100HH 定制`。新品保留原品牌、系列、资源引用及型号属性；原名称里的型号和 LB 标识不改，只追加“定制”。实际额定承力由新定义的 1000 kg 数据决定。

鱼竿、鱼线、钩、铅芯线及引线承力部件设为 1000 kg。4 款定制卷轴的锁轮机构承力为 **4000 kg**，摩擦片最大制动力为 **1000 kg**。Electro Raptor 40 Amethyst 定制版配备 **500 kg** 电机，沿用原电机最高转速。已有定制电轮仍装着原厂 47 kg 电机的，启动时会升级到 500 kg 电机。

1000 kg 定制震子线和定制海子线的长度均为 **0.1 米（10 厘米）**。两款沿用已有物品 ID，后台商店名称显示新长度。

锁轮承力是机构承力上限。手动轮沿用原型号的传动比，收线时仍会受到鱼的拉力、线张力和摩擦档位影响。定制电动轮的实际锁轮值使用机构规格，电机功率影响电动收线。

35 款定制装备免除钓获和搏鱼造成的耐久损耗，包括定制竿、轮及它们装着的内部零件。服务器启动时会恢复尚未损坏的旧定制装备先前掉的耐久。超载断件、主动剪线及耗材用量仍按游戏规则处理。

## 从源码重新生成

需要 Go 1.27.3、Python 3 和本地 Git 提交 `ec58447`。Python 无第三方依赖。以该次合入的上游提交为基线，生成流程会保留上游鱼种数据和钓鱼站货架，再加入定制商品。在仓库根目录运行以下命令。

```powershell
go build -o bin/catalogcodec.exe ./tools/catalogcodec
python tools/generate_custom_tackle.py --base-ref ec58447 --output ../custom-tackle-output --codec bin/catalogcodec.exe
```

输出目录必须不存在。输入从 Git 提交提取，不会覆盖工作区或重复添加商品。生成后将以下配套文件用于同一个构建：

- `static.sqlite3` → `server_data/static.sqlite3`
- `config_wire/*` → `internal/gameserver/assets/config_wire/` 中的同名文件
- `reel_strength.json`、`custom_tackle.json` → `internal/gameserver/assets/`

重新编译 gameserver 才会嵌入新目录；只替换数据库或只换 exe 都不完整。修改原型选择或商品定义后，还应更新 `login_bytes_test.go` 中对应的配置 SHA1 黄金向量。

```powershell
$env:RF4_CATALOG_CODEC = (Resolve-Path bin/catalogcodec.exe).Path
python -m unittest discover -s tools -p test_generate_custom_tackle.py -v
go test ./...
go vet ./...
go build ./...
```

Python 全量检查两次生成结果、原数据保留和客户端目录一致性。Go 检查购买扣款、保存后的强度、卷轴维修、组装拆装和原货架保留。

## 使用独立测试包

本地测试包：`D:\RF4_open\releases\custom-1000kg-v0.1.10`。

1. 退出游戏，关闭正在运行的其他服务端。
2. 在测试包目录双击 `启动服务器.cmd`，进入 `http://127.0.0.1:9500`，进程版本应含 `custom-1000kg`。
3. 后台选择 `fishstore_010`，搜索“定制”，确认商品及价格。
4. 从控制中心启动 `D:\Game\STEAM\steamapps\common\RussianFishing4\rf4_x64.exe`，重新登录后购买定制钓具。

测试包使用原 v0.1.10 玩家库的独立备份副本。测试中的变化只写入测试包的 `data/rf4server.db`。回退时关闭测试包、启动原包，不要将已购买定制物品的测试存档直接覆盖回原包。

## 验证边界

用户已于 2026-11-18 确认定制鱼竿能拿到手上、定制震子线存在。4000 kg 锁轮、500 kg 电机、旧电机升级和免磨损通过服务端测试。500 kg 电机在大鱼搏斗中的收线效果仍待实机验证。

实机需要依次检查：商店名称和图标 → 购买 → 装配适用的轮、线、钩和引线 → 拿到手上 → 抛投 → 重登。若名称未生效、图标空白或无法拿竿，保留该次 `Player.log` 和测试包的 `logs/gameserver.log`，进一步确认客户端资源映射，不能以服务端测试通过来推断这些步骤已成功。

# REOTRIP 产品自动化开发实习生任务 — 提交说明

- **提交人**：郭家荣
- **GitHub 仓库**：https://github.com/NVWA-SVG/reotrip-product-sync-task
- **演示录屏（GitHub Release，免登录访问/下载）**：https://github.com/NVWA-SVG/reotrip-product-sync-task/releases/tag/v1.0
  - 视频直链：https://github.com/NVWA-SVG/reotrip-product-sync-task/releases/download/v1.0/reotrip_demo_video.mp4

## 运行环境与命令

- **环境要求**：Python 3.10+（实测 Python 3.12.4），仅使用标准库（`argparse`、`csv`、`datetime`、`decimal`、`json`、`pathlib`、`re`），**无第三方依赖**。

```powershell
# 1. 运行单元测试（含 sample_20.json 与 example_expected 逐字节对齐检查）
python -B -m unittest test_sync_products.py -v

# 2. day1：从空状态导入 initial_1000.json
python -B sync_products.py --input data/initial_1000.json --out-dir outputs/day1

# 3. day2：基于 day1 状态导入增量 delta_200.json
python -B sync_products.py --input data/delta_200.json --state outputs/day1/state.json --out-dir outputs/day2

# 4. replay：基于 day2 状态重复导入同一份 delta_200.json（验证幂等无重复）
python -B sync_products.py --input data/delta_200.json --state outputs/day2/state.json --out-dir outputs/replay

# 5. 验证 day2 与 replay 状态完全一致，并抽看上架表/异常表
Get-FileHash outputs/day2/state.json, outputs/replay/state.json | Format-List Path, Hash
Get-Content outputs/day2/products.csv -TotalCount 4
Get-Content outputs/day2/errors.csv -TotalCount 4

# 6. 副本改价与更新时间复现（不修改原数据；示例修改第 1 条 P0801 为 price=188.5, updated_at=2026-10-30T09:00:00Z）
Copy-Item data/delta_200.json delta_200_copy.json -Force
# 手动修改 delta_200_copy.json 中 P0801 的 price 与 updated_at 并保存后运行：
python -B sync_products.py --input delta_200_copy.json --state outputs/day2/state.json --out-dir outputs/demo_modified
Select-String -Path outputs/day2/products.csv, outputs/demo_modified/products.csv -Pattern "P0801"
```

---

## 简短说明

- **完成情况与耗时**：已完成全部要求功能（数据校验、顺序版本合并、持久化状态维护、`day1`/`day2`/`replay` 三次运行输出及单元测试），无未完成部分；实际用时约 1 小时 15 分钟。
- **AI 与库的使用**：未引入第三方库，全部基于 Python 标准库实现；使用 AI 辅助梳理规则边界、编写 `sync_products.py` 主逻辑及边界单元测试用例。
- **个人核查与修改**：使用独立空状态试跑 `sample_20.json`，逐文件核对生成的 4 个输出与 `example_expected` 完全一致；核查了 `day1`/`day2`/`replay` 全部统计口径均满足 `input_rows` 六分类求和与 `total_products = active_products + inactive_products`，确认 `replay` 阶段 `inserted=0`、`updated=0` 且 `state.json`/`products.csv` 与 `day2` 完全一致，并在 `delta_200.json` 副本中修改单条价格与更新时间验证增量生效。
- **排错例子**：校验正式数据时发现两个隐蔽边界——一是数据中存在 `"price": true`，在 Python 里 `bool` 是 `int` 的子类，直接判断 `isinstance(v, int)` 会误放行；二是存在 `"2026-02-30T09:00:00Z"`，仅靠正则无法拦截不存在的日历日期。通过对输入字段类型与日期解析做抽样排查定位后，改为先排除 `bool` 并使用 `Decimal` 转整数分校验小数位，同时结合正则与 `datetime.strptime` 双重校验 UTC 时间，问题全部解决。
- **英文 Supplier note 含义**：该说明表明每次增量文件只包含发生变更或新增的记录，并非全量替换，因此未出现在增量文件中的已有产品必须保留原状；同时状态文件必须继续保留 `inactive` 记录而不能删除，否则后续若收到较旧时间戳的 `active` 记录，会因找不到历史下架状态而误将产品重新上架。

---

## 三次运行结果摘要

| 批次 | input_rows | inserted | updated | unchanged | stale | invalid | conflict | total | active | inactive |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| day1 (`initial_1000.json`) | 1000 | 800 | 70 | 20 | 20 | 80 | 10 | 800 | 770 | 30 |
| day2 (`delta_200.json`) | 200 | 50 | 80 | 20 | 20 | 20 | 10 | 850 | 810 | 40 |
| replay (`delta_200.json`) | 200 | 0 | 0 | 150 | 20 | 20 | 10 | 850 | 810 | 40 |

---

> 原始任务题目说明已归档至 [TASK_SPEC.md](TASK_SPEC.md)。

# REOTRIP 产品自动化开发实习生任务

## 任务目标

做一个能重复运行的旅游产品数据处理工具：导入供应商数据，识别异常，维护最新产品状态，并生成可供运营检查的上架文件。

本任务使用虚构数据，不是公司的生产项目。预计投入 1–2 小时；超过 2 小时可以提交已完成部分和问题说明，不必继续堆功能。无需网页、登录、部署、数据库服务器、爬虫或付费 API，使用 Python 或 JavaScript 即可。

可以使用 AI、开源库和文档。我们关注你能否运行、解释、排查和修改自己的结果，不考察是否纯手写，也不因使用 AI 扣分。

## 收到的数据

| 文件 | 数据量 | 用途 |
| --- | ---: | --- |
| data/sample_20.json | 20 条 | 熟悉规则，配有 example_expected 示例结果 |
| data/initial_1000.json | 1,000 条 | 首批正式导入 |
| data/delta_200.json | 200 条 | 次日增量，包含新增、改价、下架和重新上架 |

JSON 顶层为数组，每个对象是一条供应商记录。本题只有一个供应商，产品身份只由 `product_id` 决定。`record_id` 是输入记录编号，用于追溯，不是产品编号。

| 字段 | 含义与要求 |
| --- | --- |
| record_id | 记录编号，由测试文件提供，不参与产品版本比较 |
| product_id | 非空字符串，产品唯一编号，区分大小写 |
| title_en | 非空字符串，英文产品名；可以包含逗号或双引号 |
| city | 非空字符串，城市 |
| price | JSON 数字，大于 0，最多两位小数；字符串、布尔值、空值不合格 |
| currency | 仅限 CNY、USD、THB；保留原币种，不进行汇率换算 |
| status | 仅限 active、inactive |
| updated_at | 合法 UTC 时间，格式为 YYYY-MM-DDTHH:MM:SSZ |

校验前去掉字符串字段两端空白，不修改大小写，不翻译或补造缺失内容。active 和 inactive 都按上面的完整字段要求校验。金额用整数分或十进制方式处理，避免浮点误差。

## 处理规则

**每批按文件中的记录顺序处理。先校验，再比较版本。**

1. 任一字段不合格：记为 `invalid` 并输出原因，不改变已有产品状态。错误的新版本不能覆盖正确的旧版本。
2. 校验合格，产品尚不存在：保存为 `inserted`，包括初次出现的 inactive 产品。
3. 产品已存在，输入时间更新：覆盖为 `updated`。可以改价、下架或重新上架；不在增量文件里的产品保持不变。
4. 输入时间更旧：记为 `stale`，不覆盖。
5. 输入时间相同，产品字段也相同：记为 `unchanged`。比较不包括 record_id；价格 100 与 100.0 视为相同。
6. 输入时间相同，但名称、城市、价格、币种或状态不同：记为 `conflict` 并输出原因，保留先前已保存的版本，不擅自选择某一个价格。

每条输入只能进入上述六类之一。不能先删除旧产品再导入，也不能把下架产品从状态文件里删掉，否则可能被旧数据重新上架。

Supplier note: “This is an incremental feed, not a full replacement. Products absent from an update remain unchanged. Keep inactive records so an older update cannot reactivate them.”

请在提交说明中用一两句中文解释这段英文对程序行为的影响，可以借助工具。

## 输出要求

每次运行生成以下文件；列名、统计键固定，行顺序不作要求：

- `state.json`：JSON 数组，保存全部产品的最新有效状态，包括 inactive。每条包含 product_id、title_en、city、price、currency、status、updated_at，不包含 record_id。下一次运行必须能读取该状态；放在工作目录或输出目录均可。
- `products.csv`：只包含当前全部 active 产品，列与 state.json 的七个字段一致。采用标准 CSV 转义、UTF-8 编码，含逗号或双引号的产品名也要正确输出。
- `errors.csv`：只记录本次 invalid 和 conflict。列为 source_file、row_number、record_id、product_id、error_codes。row_number 从 1 开始；source_file 填输入文件名；error_codes 使用下面的代码，多个代码用 `|` 分隔。
- `summary.json`：包含 input_rows、inserted、updated、unchanged、stale、invalid、conflict、total_products、active_products、inactive_products。前三个文件与统计必须一致；无错误时 errors.csv 仍须有表头。

错误代码：`missing_product_id`、`missing_title_en`、`missing_city`、`invalid_price`、`invalid_currency`、`invalid_status`、`invalid_updated_at`、`same_timestamp_conflict`。一个坏记录有多个问题时，列出全部适用代码；不要因此把 invalid 条数重复计算。

两条核对公式：

```text
input_rows = inserted + updated + unchanged + stale + invalid + conflict
total_products = active_products + inactive_products
```

## 必须演示的三次运行

1. 从空状态导入 initial_1000.json，保留 day1 输出。
2. 使用第一步状态导入 delta_200.json，保留 day2 输出。
3. 再用第二步状态重复导入同一份 delta_200.json，保留 replay 输出。

第三次不应再新增或更新产品，最终产品状态与第二次一致。但本次的 unchanged、stale、invalid、conflict 仍应按实际情况统计，不能直接复制第二次 summary。

sample_20.json 请在独立空状态下试跑，不要提前混入正式数据。example_expected 是这个小样例的参考结果，不提供正式批次答案。后续核验可能使用同样字段和规则的另一份数据，不会增加未告知的业务规则。

## 提交内容

1. 源代码、依赖说明和可复制的运行命令。不要打包 node_modules、虚拟环境、缓存或账号密钥。
2. day1、day2、replay 三组实际输出，及相应 state.json 快照。
3. 一段约 3 分钟的录屏：实际运行；展示重复导入结果；在副本中修改一条价格并使用更新的时间，再运行并说明变化。不要暴露其他页面的个人或客户信息。
4. 一份简短说明：实际耗时、AI/库的使用情况、自己检查或修改的内容、一个遇到的问题及定位方法、未完成部分，以及英文 note 的含义。约 300–500 字即可，不必写长报告。
5. 最新完整简历；已提交过且无更新，可在邮件中注明已提交及日期，不必重复制作。

不要求公开仓库或提供完整 AI 聊天记录。录屏不方便时，可提前说明，用约定的现场演示代替。不要提供原公司源码、真实客户数据或需要购买权限的链接。

## 接收与提交方式

基础沟通后，我们会先确认你是否愿意完成任务、接收邮箱和预计提交时间。任务由 `mike@reotrip.com` 发出，并抄送 Francoise 和 HR。预计投入 1–2 小时是实际工作量，不是要求收到后立即完成；具体提交时间由双方确认，以北京时间为准。

完成后，请由你本人在收到任务的原邮件中点击“回复全部”，保留原主题，确认以下三个地址都在收件人或抄送中；不要另开邮件，也不要只在 BOSS 回复“已完成”：

```text
mike@reotrip.com
francoise@reotrip.com
hr@reotrip.com
```

代码和结果打包为 `姓名_产品自动化任务.zip`；录屏可放附件或无需额外申请权限的链接。有时间安排或附件问题，请在原邮件中回复说明。我们确认收到任务并核验后，再根据情况安排面试。提交不等于自动通过。

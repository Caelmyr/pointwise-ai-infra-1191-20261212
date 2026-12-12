# 接口与数据契约

CLI `python3 -m cyclemark --database local.db action NAME JSON` 和 HTTP `POST /api/NAME` 接受相同 JSON，并走同一 `Workbench` 分发。CLI 的 JSON 可以写为 `-`，此时从标准输入读取。非正常业务状态包含错误或留置理由。

| 操作 | 参数和作用 |
| --- | --- |
| open | `run`、`policy.domain`，如 `{"axis":"2","side":"1"}`，运行的输入域建成后固定 |
| ingest | 一个包或 `{"blocks":[...]}`，上传同一运行的样本 |
| samples | `run`，可选 `source`、`after`、`limit`，按逻辑位置分页 |
| coverage | `run` 和可选 `maximum`，按逻辑流查看缺口及实际覆盖 |
| census | `run`，返回每个逻辑流的有效行数、量权及目标绝对峰值 |
| fit | `run`，可选 `block_size`，从当前样本快照读取双模型训练报告 |
| compile | 同 fit，另加可选 `plan`（`axis` 默认，`joint`），把可执行映像持久化 |
| images | `run` 和可选 `maximum`，显示归档映像、模式、样本快照代次与证书 |
| compare | `first`、`second`，比较两份映像的数值域、快照、周期与参考误差 |
| qualification | `image`、`cycles`、`tolerance`，只读检查映像是否满足拟定限制 |
| image | `image`，读取存储的原始映像 |
| configure | `board`、`capability`，更新时给 `previous` 代；能力值 0–2 |
| board | `board`，当前活动映像和快线、复核周期 |
| install | `board`、`generation`、`image`，原子更新活动映像 |
| prepare | `board`、`ticket`、`request`，绑定进入时的活动映像 |
| complete | `ticket`，办理一次交付并存实际结果或明确留置 |
| receipts | `board` 与可选 `limit`、`after`，查看板端票据与实际消费 |
| ledger | `board` 与可选 `limit`、`after`、`ticket`，读取持久化账目行 |
| read | `ticket`，只读持久化结果 |

## 样本与证据身份

采样包字段为 `run`、`producer`、`source`、`rows`。有可选 `mask`、`offset`、`stride`、`schema`。真实位置由 `offset + stride * slot` 计算。掩码为 false 时不读取所在槽，所有被掩码槽不占量权。已出现的真实位置仅在四个数值都相等时是重送，只计一次；数值不同即整次上传冲突并回滚，不按到达批次改写历史。逻辑位置 `source:index` 是证据身份，采集器 `producer` 不参与去重。schema 1 使用 x、z、y、weight，schema 2 使用 axis、side、target、mass。量权省略时为 1。输入数值用整数或严格十进制字符串，输出精确值可能是分数字符串。

同一组有效样本无论切片、交错重传、乱序或 `block_size` 如何，`fit` 报告与 `snapshot` 摘要都相同。落盘修订号 `epoch` 只说明样本集何时变化，不参与模型数值。

## 双模型报告

`fit` 返回同一批证据上的两个无截距模型：

- `fit`：单轴 `y = slope·x`，字段 `slope`、`training_error`、`square_loss`。
- `joint`：联合 `y = first·x + second·z`，字段 `coefficients`、`training_error`、`square_loss`、`determinant`。
- 两者共享 `moments` 中的有效行数、量权、`xx`、`xz`、`zz`、`xy`、`zy`、`yy`；单轴另给 `xx`、`xy`、`yy`。
- `reference_error`：`axis` 是单轴计划相对本次唯一联合标定结果在公开矩形域上的最大绝对偏差保证，`joint` 恒为 `"0"`。

`reference_error.axis = A·|first-slope| + S·|second|`，其中 A、S 是运行时域 `|x|≤A`、`|z|≤S`。线性函数在矩形上的极值位于角点，因此这是覆盖全部许可坐标的保证，不是已见采样点的最大差。若联合模型的数据退化（两个特征列线性相关，`determinant == 0`，含单点或单列常量），`joint.available` 为 false、`joint.reason` 为 `degenerate-features`，`reference_error` 两项均为 null。

## 映像与计划

映像格式 `cyclemark.v2`，绑定 `run`、样本 `epoch`、样本 `snapshot`（规范样本摘要）、`domain`、`mode`、系数、`cycles`、`reference_error` 与 `reference`（联合标定及其唯一性）。可选两种计划：

- `plan=axis`：一项系数，`cycles=1`，`reference_error` 为上述域保证，并附联合参考。
- `plan=joint`：两项系数，`cycles=2`，`reference_error="0"`。

两种计划可在同一证据上同时归档，互不覆盖。活动位只装一份映像，安装以 `generation` 比较交换。联合数据退化时不能签发联合映像；单轴映像仍可归档以便历史查证，但其 `reference_error` 为 null 且不具备交付资格。

## 请求与交付

查询 `request` 有 `channel`、`x`、`z`、`tolerance`。`channel` 为 `fast` 或 `review`。准备不消耗计算周期，只回报固定映像的 `mode`、`required_cycles`、`reference_error`、`available_cycles`；兼容字段 `reported_cycles` 与 `required_cycles` 同值，表示该固定计划的真实周期需求，而非配额。正式办理时按固定映像的实际周期、当前通道预算和请求是否超出 `reference_error` 决定返回修正值或留置；留置消费 0 周期。成功交付回报实际 `cycles`、`mode`、`reference_error`、`value` 与 `image`。

- `issued`：预算足够且 `tolerance ≥ reference_error`，交付实际消费的周期与值。
- `cycles`：当前通道预算低于映像所需，留置，0 周期。
- `tolerance`：请求许可误差小于映像保证，留置，0 周期。
- `lane-closed`：通道预算为 0，留置，0 周期。
- `image-changed`：活动映像已换，留置，0 周期；不切换到新映像。
- `uncertified`：固定映像是退化联合数据下的无证书单轴归档，留置，0 周期。

不同 ticket 可各自重新受理；同一 ticket 的幂等重试沿用原交付，即使重开进程、降低预算或重送也一样，绝不再次消费。`prepare` 与 `complete` 之间可降低通道预算或重装映像；已完成的票据始终读回原返回值、原映像与实际消费。持久化文件使用 WAL 并在事务内核验代次；票据决策与账目行在同一事务写入，`ledger` 可重读对账。

## 计划取舍

两种路径都可验收，本实现默认编译 `axis`，同时提供 `joint`：

- 快速通道 (`fast`) 常见一周期预算，只能承载 `axis`。它的实质后果是证书偏差为域保证 `5/3`，因此 `tolerance` 必须至少覆盖它，否则留置。
- 复核通道 (`review`) 两周期可承载 `joint`，证书偏差为 0，严格 `tolerance=0` 的请求也能交付，但每次多耗一个周期。

同一活动位不得同时执行两种计划；伪称一周期完成两个乘积会被 `Manifest` 的 `(mode, terms, cycles)` 校验拒绝。
